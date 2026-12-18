//! Bounded adapter for the equalized frequency-domain exemplar frames.
use super::{decode_with_h1, frontend::qin_header, Code5Message};
use anyhow::{ensure, Result};
use num_complex::Complex;
use serde::Serialize;
use std::io::Read;

const BINS: usize = 20 * 1024;
const FRAMES: usize = 1009;

#[derive(Serialize)]
pub struct Trace {
    attempts: Vec<Attempt>,
}

#[derive(Serialize)]
struct Attempt {
    index: usize,
    state: Option<Code5Message>,
    rejected: Option<String>,
}

fn decode(bytes: &[u8]) -> Result<Code5Message> {
    let bins: Vec<_> = bytes
        .chunks_exact(16)
        .map(|b| {
            Complex::new(
                f64::from_le_bytes(b[..8].try_into().unwrap()),
                f64::from_le_bytes(b[8..].try_into().unwrap()),
            )
        })
        .collect();
    let h1 = qin_header(&bins)?;
    ensure!(
        h1.words[0] >> 16 == 0x3048 && h1.header.quantity > 0,
        "invalid H1 layout"
    );
    let mut state = decode_with_h1(h1)?.message;
    // The shared leading fields do not establish the optional ground
    // record's layout. It cannot serve as independent receiver truth.
    state.ground_ecef_m = None;
    let radius = nalgebra::Vector3::from(state.ecef_m).norm();
    let speed = nalgebra::Vector3::from(state.velocity_mps).norm();
    ensure!(
        state.gps_nano < 1_000_000_000
            && (6.37e6..1.0e7).contains(&radius)
            && (1000.0..15000.0).contains(&speed),
        "invalid broadcast state"
    );
    Ok(state)
}

/// Fixed layout: magic, then 1009 blocks of 20 x 1024 little-endian complex doubles.
pub fn replay(mut input: impl Read) -> Result<Trace> {
    let mut magic = [0; 8];
    input.read_exact(&mut magic)?;
    ensure!(&magic == b"LEOQIN01", "invalid Qin stream");
    let mut buf = vec![0; BINS * 16];
    let mut attempts = Vec::with_capacity(FRAMES);
    for index in 0..FRAMES {
        input.read_exact(&mut buf)?;
        let (state, rejected) = match decode(&buf) {
            Ok(s) => (Some(s), None),
            Err(e) => (None, Some(e.to_string())),
        };
        attempts.push(Attempt {
            index,
            state,
            rejected,
        });
    }
    ensure!(input.read(&mut [0])? == 0, "trailing frames");
    Ok(Trace { attempts })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_truncated_unknown_and_corrupt_data() {
        assert!(replay(&b"LEOQIN01"[..]).is_err());
        assert!(replay(&b"NOTAQIN1"[..]).is_err());
        let mut bytes = vec![0; BINS * 16];
        assert!(decode(&bytes).is_err());
        bytes[512 * 16..513 * 16].copy_from_slice(&[255; 16]);
        assert!(decode(&bytes)
            .err()
            .unwrap()
            .to_string()
            .contains("nonfinite"));
    }
}
