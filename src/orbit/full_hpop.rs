//! Full-force numerical HPOP using SatKit (native only).
//!
//! Force model: EGM2008 spherical harmonics (degree/order 70), Sun and Moon
//! third-body gravity from the JPL DE440 ephemeris, solid Earth tides,
//! Schwarzschild relativity, NRLMSISE-00 drag driven by observed/forecast
//! space weather, and cannonball solar radiation pressure.
//!
//! The initial GCRF state is the TLE/SGP4 osculating state rotated from TEME.
//! This is the standard TLE-to-HPOP initialization used here; the TLE mean
//! elements are not re-fitted to the numerical force model.

use anyhow::{anyhow, Result};
use satkit::frametransform::rotation;
use satkit::mathtypes::Vector6;
use satkit::orbitprop::{propagate, PropSettings, SatPropertiesSimple};
use satkit::sgp4::sgp4;
use satkit::{Duration, Frame, Vector3, TLE};

pub struct FullHpopTrack {
    pub points: Vec<[f64; 3]>,
    pub cd_a_over_m: f64,
    pub cr_a_over_m: f64,
    pub accepted_steps: usize,
    pub function_evals: usize,
    pub initial_step_secs: f64,
}

/// Propagate one TLE with the full force model and return GCRF positions.
pub fn full_track(
    line1: &str,
    line2: &str,
    period_s: f64,
    samples: usize,
    start: chrono::DateTime<chrono::Utc>,
) -> Result<FullHpopTrack> {
    let line1 = line1.to_string();
    let line2 = line2.to_string();
    let samples = samples.max(32);
    std::thread::Builder::new()
        .stack_size(256 * 1024 * 1024)
        .spawn(move || full_track_inner(&line1, &line2, period_s, samples, start))
        .map_err(|error| anyhow!("HPOP thread: {error}"))?
        .join()
        .map_err(|_| anyhow!("HPOP thread panicked"))?
        .map_err(|error| anyhow!("HPOP: {error}"))
}

fn full_track_inner(
    line1: &str,
    line2: &str,
    period_s: f64,
    samples: usize,
    start: chrono::DateTime<chrono::Utc>,
) -> std::result::Result<FullHpopTrack, String> {
    let bstar = parse_bstar(line1).unwrap_or(0.0);
    let cd_a_over_m = (2.0 * bstar / 0.156_966_15).clamp(0.002, 0.5);
    let cr_a_over_m = (0.6 * cd_a_over_m).clamp(0.001, 0.3);

    let mut tle = TLE::load_2line(line1, line2).map_err(|error| error.to_string())?;
    let t0 = satkit::Instant::from_unixtime_microseconds(start.timestamp_micros());
    let states = sgp4(&mut tle, &[t0]).map_err(|error| error.to_string())?;
    let p_teme = Vector3::from_slice(states.pos.col_slice(0));
    let v_teme = Vector3::from_slice(states.vel.col_slice(0));
    let rot = rotation(Frame::TEME, Frame::GCRF, &t0).map_err(|error| error.to_string())?;
    let mut pv = Vector6::zeros();
    pv.set_block(0, 0, &(rot * p_teme));
    pv.set_block(3, 0, &(rot * v_teme));

    let mut settings = PropSettings::default();
    settings
        .set_gravity(70, 70)
        .map_err(|error| error.to_string())?;
    settings.abs_error = 1e-10;
    settings.rel_error = 1e-10;
    settings.use_spaceweather = true;
    settings.use_sun_gravity = true;
    settings.use_moon_gravity = true;
    settings.use_relativistic_correction = true;
    settings.require_eop_coverage = true;

    let props = SatPropertiesSimple::new(cd_a_over_m, cr_a_over_m);
    let times: Vec<satkit::Instant> = (0..=samples)
        .map(|index| t0 + Duration::from_seconds(period_s * index as f64 / samples as f64))
        .collect();
    let result = propagate(&pv, &t0, times.last().unwrap(), &settings, Some(&props))
        .map_err(|error| error.to_string())?;
    let states = result
        .interp_batch(&times)
        .map_err(|error| error.to_string())?;
    let points = states
        .iter()
        .map(|state| {
            let position = state.block::<3, 1>(0, 0);
            [position.x(), position.y(), position.z()]
        })
        .collect();

    Ok(FullHpopTrack {
        points,
        cd_a_over_m,
        cr_a_over_m,
        accepted_steps: result.accepted_steps as usize,
        function_evals: result.num_eval as usize,
        initial_step_secs: result.next_step_secs,
    })
}

/// Parse the TLE B* field (columns 54-61) into its numeric value.
fn parse_bstar(line1: &str) -> Option<f64> {
    let field = line1.get(53..61)?.trim();
    if field.is_empty() {
        return None;
    }
    let exponent_index = field
        .char_indices()
        .skip(1)
        .find(|(_, ch)| *ch == '+' || *ch == '-')
        .map(|(index, _)| index)?;
    let mantissa_text = &field[..exponent_index];
    let exponent_text = &field[exponent_index..];
    let mantissa = mantissa_text.parse::<f64>().ok()? / 1.0e5;
    let exponent = exponent_text.parse::<i32>().ok()?;
    Some(mantissa * 10f64.powi(exponent))
}

#[cfg(test)]
mod tests {
    use super::parse_bstar;

    #[test]
    fn parses_tle_bstar() {
        assert!(
            (parse_bstar("1 44714U 19074B   26346.84311021  .00257957  00000+0  17794-2 0  9996")
                .unwrap()
                - 0.0017794)
                .abs()
                < 1e-12
        );
        assert_eq!(
            parse_bstar("1 44714U 19074B   26346.84311021  .00257957  00000+0  00000+0 0  9996")
                .unwrap(),
            0.0
        );
    }
}

/// Rotate a TEME position into GCRF at the given UTC instant.
pub fn teme_to_gcrf(
    position: &nalgebra::Vector3<f64>,
    time: chrono::DateTime<chrono::Utc>,
) -> Result<[f64; 3]> {
    let instant = satkit::Instant::from_unixtime_microseconds(time.timestamp_micros());
    let rotation = rotation(Frame::TEME, Frame::GCRF, &instant)
        .map_err(|error| anyhow!("TEME->GCRF: {error}"))?;
    let vector = Vector3::from_slice(&[position.x, position.y, position.z]);
    let rotated = rotation * vector;
    Ok([rotated[0], rotated[1], rotated[2]])
}
