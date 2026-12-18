//! Windowed acquisition and replay of receiver channels. Sample time, the broadcast
//! state tag and any physical transmit time are three different quantities.
use super::{
    decode_with_h1,
    frontend::{decode_h1_with_ratio, refine_anchors},
    pss::*,
};
use crate::code5::Code5Message;
use anyhow::{ensure, Context, Result};
use num_complex::Complex;
use serde::Serialize;
use std::{
    fs::File,
    io::{Read, Seek, SeekFrom},
    path::PathBuf,
};

#[derive(Clone, Copy, clap::ValueEnum, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Profile {
    Legacy,
    Ut,
}

#[derive(clap::Args)]
pub struct Capture {
    path: PathBuf,
    /// Search the whole recording with an overlap-save matched filter.
    #[arg(long, conflicts_with_all=["first_epoch","period","frames"])]
    scan: bool,
    #[arg(long, value_enum)]
    profile: Profile,
    #[arg(long)]
    frames: Option<usize>,
    /// Anchor and stride on the 480 MHz processing grid, even for UT.
    #[arg(long)]
    first_epoch: Option<f64>,
    #[arg(long)]
    period: Option<f64>,
    #[arg(long, allow_hyphen_values = true)]
    cfo: Option<f64>,
    #[arg(long, default_value_t = 90, default_value_if("scan", "true", "4"))]
    search_radius: usize,
}

#[derive(Serialize)]
pub struct Trace {
    profile: Profile,
    sample_rate_hz: f64,
    first_epoch_480: Option<f64>,
    period_480: Option<f64>,
    search_cfo_hz: Vec<f64>,
    search_radius: usize,
    accepted: usize,
    attempts: Vec<Attempt>,
}

#[derive(Serialize)]
struct Attempt {
    index: usize,
    predicted_480: f64,
    coarse_cfo_hz: f64,
    #[serde(flatten)]
    result: Outcome,
}

#[derive(Serialize)]
#[serde(untagged)]
enum Outcome {
    Decoded {
        sample_index: f64,
        receiver_elapsed_s: f64,
        pss_score: f64,
        pss_phase_rad: f64,
        cfo_hz: f64,
        scale: f64,
        state: Code5Message,
    },
    Failure {
        rejected: String,
    },
}

// Restrict the NPY profile to a contiguous 1-D little-endian complex64 array.
fn npy_offset(file: &mut File) -> Result<u64> {
    let mut magic = [0; 8];
    file.read_exact(&mut magic)?;
    ensure!(
        &magic[..6] == b"\x93NUMPY" && (1..=3).contains(&magic[6]),
        "expected NPY v1-v3"
    );
    let mut size = [0; 4];
    file.read_exact(&mut size[..if magic[6] == 1 { 2 } else { 4 }])?;
    let len = u32::from_le_bytes(size) as usize;
    ensure!(len <= 65536, "oversize NPY header");
    let mut header = vec![0; len];
    file.read_exact(&mut header)?;
    let header = std::str::from_utf8(&header)?
        .replace([' ', '\t', '\n', '\r'], "")
        .replace('"', "'");
    ensure!(
        header.contains("'descr':'<c8'"),
        "expected little-endian complex64"
    );
    let count = header
        .split_once("'shape':(")
        .and_then(|(_, s)| s.split_once(",)"))
        .context("missing vector shape")?
        .0
        .parse::<u64>()?;
    let offset = file.stream_position()?;
    ensure!(
        count.checked_mul(8).and_then(|v| offset.checked_add(v)) == Some(file.metadata()?.len()),
        "NPY shape/length mismatch"
    );
    Ok(offset)
}

fn read_window(
    file: &mut File,
    profile: Profile,
    offset: u64,
    width: u64,
    start: u64,
    end: u64,
) -> Result<Vec<Complex<f64>>> {
    file.seek(SeekFrom::Start(offset + start * width))?;
    let mut raw = vec![0; ((end - start) * width) as usize];
    file.read_exact(&mut raw)?;
    let iq: Vec<_> = raw
        .chunks_exact(width as usize)
        .map(|v| match profile {
            Profile::Legacy => Complex::new(
                f32::from_le_bytes(v[..4].try_into().unwrap()) as f64,
                f32::from_le_bytes(v[4..].try_into().unwrap()) as f64,
            ),
            Profile::Ut => Complex::new(
                i16::from_le_bytes([v[0], v[1]]) as f64,
                i16::from_le_bytes([v[2], v[3]]) as f64,
            ),
        })
        .collect();

    ensure!(iq.iter().all(|v| v.is_finite()), "nonfinite IQ input");
    Ok(iq)
}

// Compute only valid correlation lags. Overlap exactly template_len - 1
// samples so a frame crossing a disk block boundary is still found once.
fn scan_pss(
    samples: u64,
    ratio: f64,
    frequencies: &[f64],
    mut read: impl FnMut(u64, u64) -> Result<Vec<Complex<f64>>>,
) -> Result<Vec<(f64, f64)>> {
    const N: usize = 32768;
    let template = pss_reference_480();
    let len = (template.len() as f64 * ratio).round() as usize;
    let mut planner = rustfft::FftPlanner::new();
    let fft = planner.plan_fft_forward(N);
    let ifft = planner.plan_fft_inverse(N);
    let mut filters = Vec::new();
    for &f in frequencies {
        let mut filter = vec![Complex::default(); N];
        for (k, y) in filter[..len].iter_mut().enumerate() {
            let t = k as f64 / ratio;
            *y = sample_at(&template, t).context("template interpolation failed")?
                * Complex::from_polar(1., std::f64::consts::TAU * f * t / FS_480);
        }
        let norm = filter.iter().map(|z| z.norm_sqr()).sum::<f64>().sqrt() * N as f64;
        fft.process(&mut filter);
        for y in &mut filter {
            *y = y.conj() / norm;
        }
        filters.push(filter);
    }
    let mut peaks: Vec<(f64, f64, f64)> = Vec::new();
    let mut buf = vec![Complex::default(); N];
    let mut start = 0;
    while start + len as u64 <= samples {
        let mut x = read(start, (start + N as u64).min(samples))?;
        let valid = x.len() - len + 1;
        let mut energy = Vec::with_capacity(x.len() + 1);
        energy.push(0.);
        for z in &x {
            energy.push(energy.last().unwrap() + z.norm_sqr());
        }
        x.resize(N, Complex::default());
        fft.process(&mut x);
        let mut candidates = vec![(0., 0.); valid];
        for (filter, &freq) in filters.iter().zip(frequencies) {
            for i in 0..N {
                buf[i] = x[i] * filter[i];
            }
            ifft.process(&mut buf);
            for (i, best) in candidates.iter_mut().enumerate() {
                let score = buf[i].norm_sqr();
                if score > best.0 {
                    *best = (score, freq);
                }
            }
        }
        for (i, (power, freq)) in candidates.into_iter().enumerate() {
            let e = energy[i + len] - energy[i];
            if e <= 0. || power < 0.36_f64.powi(2) * e {
                continue;
            }
            let t = (start + i as u64) as f64 / ratio;
            let peak = (t, freq, power / e);
            if let Some(last) = peaks.last_mut() {
                if t - last.0 < 2112. {
                    if peak.2 > last.2 {
                        *last = peak;
                    }
                    continue;
                }
            }
            ensure!(peaks.len() < 100000, "too many peaks, split the capture");
            peaks.push(peak);
        }
        start += valid as u64;
    }
    Ok(peaks.into_iter().map(|(t, f, _)| (t, f)).collect())
}

impl Capture {
    pub fn run(&self) -> Result<Trace> {
        let (rate, first, period, cfo, count, width) = match self.profile {
            Profile::Legacy => (FS_480, 639_992., 640_010., 45_170.388, 17, 8_u64),
            Profile::Ut => (250e6, 240_000., 3_200_008.0, -171_096.296875, 8, 4_u64),
        };
        let (first, period, cfo, count) = (
            self.first_epoch.unwrap_or(first),
            self.period.unwrap_or(period),
            self.cfo.unwrap_or(cfo),
            self.frames.unwrap_or(count),
        );
        ensure!(
            (1..=100000).contains(&count) && (1..=8192).contains(&self.search_radius),
            "invalid frame count or search window"
        );
        ensure!(
            first >= 0.
                && period > 0.
                && first + period * (count as f64) < 1e15
                && cfo.is_finite()
                && cfo.abs() < rate / 2.,
            "invalid receiver anchors"
        );
        let mut file = File::open(&self.path)?;
        let offset = match self.profile {
            Profile::Legacy => npy_offset(&mut file)?,
            Profile::Ut => 0,
        };
        let bytes = file.metadata()?.len() - offset;
        ensure!(bytes % width == 0, "partial complex sample");
        let samples = bytes / width;
        let ratio = rate / FS_480;
        let radius = self.search_radius as f64;
        let frequencies = if self.scan && self.cfo.is_none() {
            vec![
                cfo - 300_000.,
                cfo - 150_000.,
                cfo,
                cfo + 150_000.,
                cfo + 300_000.,
            ]
        } else {
            vec![cfo]
        };
        let candidates = if self.scan {
            scan_pss(samples, ratio, &frequencies, |a, b| {
                read_window(&mut file, self.profile, offset, width, a, b)
            })?
        } else {
            (0..count)
                .map(|k| (first + k as f64 * period, cfo))
                .collect()
        };
        let mut trace = Trace {
            profile: self.profile,
            sample_rate_hz: rate,
            first_epoch_480: (!self.scan).then_some(first),
            period_480: (!self.scan).then_some(period),
            search_cfo_hz: frequencies,
            search_radius: self.search_radius,
            accepted: 0,
            attempts: Vec::with_capacity(count),
        };
        for (index, (predicted, cfo)) in candidates.into_iter().enumerate() {
            let start = ((predicted - radius - 32.) * ratio).floor().max(0.) as u64;
            let end = (((predicted + radius + 640_000.) * ratio).ceil() as u64).min(samples);
            let result = if end <= start || ((predicted - radius + 637_000.) * ratio) > end as f64 {
                Outcome::Failure {
                    rejected: "frame outside recording".into(),
                }
            } else {
                let iq = read_window(&mut file, self.profile, offset, width, start, end)?;
                match self.decode(&iq, start, predicted - start as f64 / ratio, ratio, cfo) {
                    Ok(value) => {
                        trace.accepted += 1;
                        value
                    }
                    Err(e) => Outcome::Failure {
                        rejected: e.to_string(),
                    },
                }
            };
            trace.attempts.push(Attempt {
                index,
                predicted_480: predicted,
                coarse_cfo_hz: cfo,
                result,
            });
        }
        Ok(trace)
    }

    fn decode(
        &self,
        iq: &[Complex<f64>],
        start: u64,
        center: f64,
        ratio: f64,
        cfo: f64,
    ) -> Result<Outcome> {
        let radius = self.search_radius as f64;
        let (peak, score) = acquire_pss_ratio(iq, center - radius, center + radius, 1., cfo, ratio)
            .context("no coarse PSS peak")?;
        ensure!(score >= 0.34, "weak PSS peak {score:.4}");
        let (epoch, _) = acquire_pss_ratio(iq, peak - 1., peak + 1., 0.0625, cfo, ratio)
            .context("no fine PSS peak")?;
        ensure!(epoch * ratio >= 8., "incomplete PSS");
        let estimated = estimate_pss_cfo_ratio(iq, epoch, ratio).context("missing CFO")?;
        let alias = FS_480 / 1056.;
        let estimated = estimated + ((cfo - estimated) / alias).round() * alias;
        let (epoch, score) =
            acquire_pss_ratio(iq, epoch - 0.25, epoch + 0.25, 0.0625, estimated, ratio)
                .context("no PSS")?;
        ensure!(score >= 0.55, "weak refined PSS {score:.4}");
        let (scale, freq) = match self.profile {
            Profile::Legacy => (1., estimated),
            Profile::Ut => {
                let (scale, freq, _) = refine_anchors(iq, epoch, 1., estimated)?;
                (scale, freq)
            }
        };
        ensure!(
            (0.999..=1.001).contains(&scale) && freq.is_finite(),
            "invalid pilot fit"
        );
        let h1 = decode_h1_with_ratio(iq, epoch, scale, freq, ratio)?;
        ensure!(h1.slots == 301, "partial frame");
        let state = decode_with_h1(h1)?.message;
        ensure!(state.gps_nano < 1_000_000_000, "invalid broadcast time");
        let phase = wrapped_phase(iq, epoch, ratio, scale, freq)?;
        let sample_index = start as f64 + epoch * ratio;
        Ok(Outcome::Decoded {
            sample_index,
            receiver_elapsed_s: sample_index / (FS_480 * ratio),
            pss_score: score,
            pss_phase_rad: phase,
            cfo_hz: freq,
            scale,
            state,
        })
    }
}

// Derotate relative to the peak, so the reported angle is invariant to the
// arbitrary offset of the disk window. It still includes channel/LO phase.
fn wrapped_phase(iq: &[Complex<f64>], epoch: f64, ratio: f64, scale: f64, cfo: f64) -> Result<f64> {
    let mut sum = Complex::new(0., 0.);
    for (i, r) in pss_reference_480().iter().enumerate() {
        let k = i as f64 * scale;
        let y = sample_at(iq, (epoch + k) * ratio).context("incomplete PSS")?;
        sum += y * r.conj() * Complex::from_polar(1., -std::f64::consts::TAU * cfo * k / FS_480);
    }
    ensure!(
        sum.norm().is_finite() && sum.norm() > 0.,
        "invalid PSS phase"
    );
    Ok(sum.arg())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn matched_filter_finds_cross_block_peaks_and_rejects_silence() {
        let mut iq = vec![Complex::default(); 65536];
        for pos in [31321, 62400] {
            for (i, r) in pss_reference_480().iter().enumerate() {
                iq[pos + i] = r * Complex::from_polar(
                    1.,
                    std::f64::consts::TAU * 150000. * i as f64 / FS_480,
                );
            }
        }
        let peaks = scan_pss(iq.len() as u64, 1., &[0., 150000.], |a, b| {
            Ok(iq[a as usize..b as usize].to_vec())
        })
        .unwrap();
        assert_eq!(peaks, vec![(31321., 150000.), (62400., 150000.)]);
    }
    #[test]
    fn carrier_angle_is_local_to_the_pss_epoch() {
        for start in [32, 713] {
            let mut iq = vec![Complex::new(0., 0.); start + 2128];
            for (i, t) in pss_reference_480().iter().enumerate() {
                iq[start + i] = t * Complex::from_polar(
                    1.,
                    -1.3 + std::f64::consts::TAU * 45100. * i as f64 / FS_480,
                );
            }
            let angle = wrapped_phase(&iq, start as f64, 1., 1., 45100.).unwrap();
            assert!((angle + 1.3).abs() < 1e-9);
        }
    }
}
