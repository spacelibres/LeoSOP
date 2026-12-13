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
