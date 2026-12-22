//! Interpolate an LSGP v1 TEME scene for historical display. No receiver fit.
use super::display_catalog::{DISPLAY_MAGIC, DISPLAY_VERSION};
use crate::core::coordinates::{enu_rotation, geodetic_to_ecef, valid_station};
use anyhow::{ensure, Result};
use nalgebra::Vector3;

pub const DURATION_S: usize = 4800;
pub const STEP_S: usize = 20;
const SIDEREAL_RATE: f64 = 7.2921158553e-5;

pub struct Replay {
    pub epoch_ms: i64,
    pub gmst: f64,
    pub samples: usize,
    periods: Vec<f32>,
    tracks: Vec<f32>,
}

impl Replay {
    pub fn decode(bytes: &[u8]) -> Result<Self> {
        ensure!(
            bytes.len() >= 28
                && &bytes[..4] == DISPLAY_MAGIC
                && u16::from_le_bytes(bytes[4..6].try_into()?) == DISPLAY_VERSION,
            "Invalid LSGP header"
        );
        let samples = u16::from_le_bytes(bytes[6..8].try_into()?) as usize;
        let count = u32::from_le_bytes(bytes[8..12].try_into()?) as usize;
        let gmst = f64::from_le_bytes(bytes[12..20].try_into()?);
        let epoch_ms = i64::from_le_bytes(bytes[20..28].try_into()?);
        ensure!(
            count.checked_mul(4 + 12 * samples) == Some(bytes.len() - 28),
            "Invalid LSGP size"
        );
        let floats = |data: &[u8]| {
            data.chunks_exact(4)
                .map(|v| f32::from_le_bytes([v[0], v[1], v[2], v[3]]))
                .collect()
        };
        let (periods, tracks) = bytes[28..].split_at(count * 4);
        Self::new(epoch_ms, gmst, samples, floats(periods), floats(tracks))
    }

    pub fn new(
        epoch_ms: i64,
        gmst: f64,
        samples: usize,
        periods: Vec<f32>,
        tracks: Vec<f32>,
    ) -> Result<Self> {
        ensure!(
            gmst.is_finite()
                && samples >= 4
                && !periods.is_empty()
                && samples
                    .checked_mul(3)
                    .and_then(|s| s.checked_mul(periods.len()))
                    == Some(tracks.len()),
            "Invalid scene dimensions"
        );
        ensure!(
            periods
                .iter()
                .all(|p| p.is_finite() && *p > DURATION_S as f32)
                && tracks.iter().all(|x| x.is_finite()),
            "Invalid track"
        );
        Ok(Self {
            epoch_ms,
            gmst,
            samples,
            periods,
            tracks,
        })
    }

    pub fn count(&self) -> usize {
        self.periods.len()
    }

    pub fn track(&self, i: usize) -> Result<(f64, &[f32])> {
        ensure!(i < self.count(), "Unknown satellite index");
        let stride = self.samples * 3;
        Ok((
            self.periods[i] as f64,
            &self.tracks[i * stride..(i + 1) * stride],
        ))
    }

    // Four consecutive samples, one-sided at the endpoints. Rotate the
    // interpolated point at the requested time and express ECEF in km.
    fn position(&self, i: usize, t: f64, (sin, cos): (f64, f64)) -> Vector3<f64> {
        let f = t * (self.samples - 1) as f64 / self.periods[i] as f64;
        let j = (f as usize).saturating_sub(1).min(self.samples - 4);
        let u = f - j as f64;
        let a = &self.tracks[(i * self.samples + j) * 3..];
        let w0 = -(u - 1.) * (u - 2.) * (u - 3.) / 6000.;
        let w1 = u * (u - 2.) * (u - 3.) / 2000.;
        let w2 = -u * (u - 1.) * (u - 3.) / 2000.;
        let w3 = u * (u - 1.) * (u - 2.) / 6000.;
        let axis = |k: usize| {
            f64::from(a[k]) * w0
                + f64::from(a[k + 3]) * w1
                + f64::from(a[k + 6]) * w2
                + f64::from(a[k + 9]) * w3
        };
        let (x, y) = (axis(0), axis(1));
        Vector3::new(x * cos + y * sin, y * cos - x * sin, axis(2))
    }

    pub fn trajectory(&self, i: usize) -> Result<Vec<f64>> {
        ensure!(i < self.count(), "Unknown satellite index");
        let mut path = Vec::with_capacity(3 * (DURATION_S / STEP_S + 1));
        for t in (0..=DURATION_S).step_by(STEP_S) {
            let angle = self.gmst + SIDEREAL_RATE * t as f64;
            path.extend_from_slice(self.position(i, t as f64, angle.sin_cos()).as_slice());
        }
        Ok(path)
    }

    /// Fill reusable display buffers and return [visible count, highest index].
    /// Without a station the frame is global and local quantities are NaN.
    pub fn update(
        &self,
        t: f64,
        site: Option<[f64; 3]>,
        xyz: &mut [f64],
        ranges: &mut [f64],
        elevations: &mut [f64],
    ) -> Result<[usize; 2]> {
        ensure!(
            (0.0..=DURATION_S as f64).contains(&t),
            "Invalid replay time"
        );
        ensure!(
            xyz.len() == self.count() * 3
                && ranges.len() == self.count()
                && elevations.len() == self.count(),
            "Invalid display buffer"
        );
        let observer = if let Some([lat, lon, alt]) = site {
            ensure!(valid_station(lat, lon, alt), "Invalid station");
            Some((
                geodetic_to_ecef(lat, lon, alt) / 1000.,
                enu_rotation(lat, lon).row(2).transpose(),
            ))
        } else {
            None
        };
        let rotation = (self.gmst + SIDEREAL_RATE * t).sin_cos();
        let (mut visible, mut highest) = (0, 0);
        for i in 0..self.count() {
            let pos = self.position(i, t, rotation);
            xyz[3 * i..3 * i + 3].copy_from_slice(pos.as_slice());
            if let Some((station, up)) = &observer {
                let delta = pos - station;
                ranges[i] = delta.norm();
                let el = (delta.dot(up) / ranges[i])
                    .clamp(-1., 1.)
                    .asin()
                    .to_degrees();
                elevations[i] = el;
                visible += usize::from(el >= 10.);
                if el > elevations[highest] {
                    highest = i;
                }
            } else {
                ranges[i] = f64::NAN;
                elevations[i] = f64::NAN;
            }
        }
        Ok([visible, highest])
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn exact_cubic_track_in_kilometres() -> Result<()> {
        let f = |u: f64| 7_000_000. + 125. * u - 4. * u * u + u.powi(3);
        let tracks = (0..4).flat_map(|j| [f(j as f64) as f32, 0., 0.]).collect();
        let r = Replay::new(0, 0., 4, vec![6000.], tracks)?;
        for u in [0., 0.5, 1.25, 2.375, 3.] {
            let p = r.position(0, 2000. * u, (0., 1.));
            assert!((p.x - f(u) / 1000.).abs() < 1e-10);
        }
        Ok(())
    }

    #[test]
    fn replay_bounds_and_global_view() -> Result<()> {
        assert!(Replay::decode(b"LSGP").is_err());
        let r = Replay::new(0, 0., 4, vec![6000.], vec![7000000., 0., 0.].repeat(4))?;
        let (mut xyz, mut ranges, mut el) = ([0.; 3], [0.], [0.]);
        assert_eq!(
            r.update(0., Some([0.; 3]), &mut xyz, &mut ranges, &mut el)?,
            [1, 0]
        );
        assert!((ranges[0] - 621.863).abs() < 1e-8);
        r.update(4800., None, &mut xyz, &mut ranges, &mut el)?;
        assert!(el[0].is_nan() && ranges[0].is_nan());
        assert_eq!(&r.trajectory(0)?[720..], xyz);
        assert!(r
            .update(4801., None, &mut xyz, &mut ranges, &mut el)
            .is_err());
        assert!(r.trajectory(1).is_err());
        Ok(())
    }
}
