//! Minimal little-endian complex64 NPY reader for the legacy 480 MS/s capture.

use anyhow::{bail, Result};
use num_complex::Complex;

pub fn read_npy_complex64(path: &std::path::Path, max_samples: usize) -> Result<Vec<Complex<f64>>> {
    let bytes = std::fs::read(path)?;
    if bytes.len() < 10 || &bytes[..6] != b"\x93NUMPY" {
        bail!("not a NPY file");
    }
    let major = bytes[6];
    let (header_len, data_start) = if major == 1 {
        let length = u16::from_le_bytes([bytes[8], bytes[9]]) as usize;
        (length, 10 + length)
    } else if major >= 2 {
        if bytes.len() < 12 {
            bail!("truncated NPY v2 header");
        }
        let length = u32::from_le_bytes([bytes[8], bytes[9], bytes[10], bytes[11]]) as usize;
        (length, 12 + length)
    } else {
        bail!("unsupported NPY version {major}");
    };
    if data_start > bytes.len() {
        bail!("NPY header outside file");
    }
    let header = String::from_utf8_lossy(&bytes[data_start - header_len..data_start]);
    if !header.contains("<c8") {
        bail!("expected little-endian complex64, header {header}");
    }
    let data = &bytes[data_start..];
    let count = (data.len() / 8).min(max_samples);
    let mut out = Vec::with_capacity(count);
    for index in 0..count {
        let offset = index * 8;
        let re = f32::from_le_bytes([
            data[offset],
            data[offset + 1],
            data[offset + 2],
            data[offset + 3],
        ]) as f64;
        let im = f32::from_le_bytes([
            data[offset + 4],
            data[offset + 5],
            data[offset + 6],
            data[offset + 7],
        ]) as f64;
        out.push(Complex::new(re, im));
    }
    Ok(out)
}

use crate::receiver::{receive_iq_480, ReceivedIq};

/// Decode consecutive 480 MS/s frames at a fixed frame period.
pub fn track_legacy_frames(
    iq_480: &[Complex<f64>],
    first_epoch_480: f64,
    period_480: f64,
    count: usize,
    cfo_hz: f64,
) -> anyhow::Result<Vec<ReceivedIq>> {
    let mut frames = Vec::with_capacity(count);
    for frame in 0..count {
        let epoch = first_epoch_480 + frame as f64 * period_480;
        frames.push(receive_iq_480(iq_480, epoch, 1.0, cfo_hz)?);
    }
    Ok(frames)
}

use crate::receiver::pss::{acquire_pss_480, estimate_pss_cfo_480};

#[derive(Debug, Clone)]
pub struct TrackedFrame {
    pub frame: usize,
    pub epoch_480: f64,
    pub pss_score: f64,
    pub cfo_hz: f64,
    pub state: ReceivedIq,
}

#[derive(Debug, Clone)]
pub struct TrackingReport {
    pub frames: Vec<TrackedFrame>,
    pub period_480: f64,
    pub failures: Vec<String>,
}

/// Adaptive frame tracker: predict with the measured period, re-acquire PSS
/// within a small window, update CFO, decode, and reject any frame whose PSS
/// or CRC gate fails. No failed frame is replaced by a synthetic value.
pub fn track_legacy_adaptive(
    iq_480: &[Complex<f64>],
    first_epoch_480: f64,
    initial_cfo_hz: f64,
    count: usize,
) -> anyhow::Result<TrackingReport> {
    let mut frames = Vec::with_capacity(count);
    let mut failures = Vec::new();
    let mut period = 640_010.0f64;
    let mut previous_epoch = first_epoch_480;
    let mut previous_cfo = initial_cfo_hz;

    for frame in 0..count {
        let predicted = if frame == 0 {
            first_epoch_480
        } else {
            previous_epoch + period
        };
        let mut accepted = None;
        for (window, cfo_candidates) in [
            (
                80.0,
                vec![previous_cfo, previous_cfo + 5_000.0, previous_cfo - 5_000.0],
            ),
            (
                600.0,
                vec![
                    previous_cfo,
                    previous_cfo + 20_000.0,
                    previous_cfo - 20_000.0,
                    0.0,
                ],
            ),
        ] {
            for cfo in cfo_candidates {
                let Some((epoch, score)) =
                    acquire_pss_480(iq_480, predicted - window, predicted + window, 0.5, cfo)
                else {
                    continue;
                };
                if score < 0.55 {
                    continue;
                }
                let updated_cfo = estimate_pss_cfo_480(iq_480, epoch).unwrap_or(cfo);
                let Some((fine_epoch, fine_score)) =
                    acquire_pss_480(iq_480, epoch - 4.0, epoch + 4.0, 0.25, updated_cfo)
                else {
                    continue;
                };
                match crate::receiver::receive_iq_480(iq_480, fine_epoch, 1.0, updated_cfo) {
                    Ok(state) => {
                        accepted = Some((fine_epoch, fine_score, updated_cfo, state));
                        break;
                    }
                    Err(_) => continue,
                }
            }
            if accepted.is_some() {
                break;
            }
        }
        let Some((epoch, score, cfo, state)) = accepted else {
            failures.push(format!(
                "frame {frame} rejected at predicted {predicted:.2}"
            ));
            break;
        };
        if frame > 0 {
            let measured = epoch - previous_epoch;
            period = 0.7 * period + 0.3 * measured;
        }
        previous_epoch = epoch;
        previous_cfo = cfo;
        frames.push(TrackedFrame {
            frame,
            epoch_480: epoch,
            pss_score: score,
            cfo_hz: cfo,
            state,
        });
    }

    Ok(TrackingReport {
        frames,
        period_480: period,
        failures,
    })
}
