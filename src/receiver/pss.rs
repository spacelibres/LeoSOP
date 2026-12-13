//! Starlink PSS reference and a real-IQ acquisition probe.
//!
//! The PSS construction is ported from StarlinkBeacon's E014 receiver core:
//! 127-bit LFSR, differential phase segment, 1024-point useful spectrum,
//! 2048-point upsample and the 64-sample negative tail.

use num_complex::Complex;
use rustfft::FftPlanner;

pub const FS_480: f64 = 480_000_000.0;

/// Exact 480 MS/s PSS template (2112 complex samples).
pub fn pss_reference_480() -> Vec<Complex<f64>> {
    let mut register = [0u8, 0, 1, 1, 0, 1, 0];
    let mut bits = Vec::with_capacity(127);
    for _ in 0..127 {
        let bit = register[2] ^ register[6];
        for index in (1..7).rev() {
            register[index] = register[index - 1];
        }
        register[0] = bit;
        bits.push(bit);
    }

    let mut sequence = Vec::with_capacity(128);
    sequence.push(0u8);
    sequence.extend(bits.iter().rev().copied());
    let mut cumulative = 0i32;
    let mut segment = Vec::with_capacity(128);
    for bit in sequence {
        cumulative += 2 * bit as i32 - 1;
        let phase = -0.25 * std::f64::consts::PI - 0.5 * std::f64::consts::PI * cumulative as f64;
        segment.push(Complex::from_polar(1.0, phase));
    }

    let mut useful = Vec::with_capacity(1024);
    useful.extend(segment.iter().map(|value| -*value));
    for _ in 0..7 {
        useful.extend_from_slice(&segment);
    }

    let mut planner = FftPlanner::<f64>::new();
    let fft = planner.plan_fft_forward(1024);
    let ifft = planner.plan_fft_inverse(2048);
    let mut spectrum = useful;
    fft.process(&mut spectrum);
    spectrum.rotate_left(512);
    let mut padded = vec![Complex::new(0.0, 0.0); 2048];
    padded[512..1536].copy_from_slice(&spectrum);
    padded.rotate_left(1024);
    ifft.process(&mut padded);
    for value in padded.iter_mut() {
        *value *= 2.0;
    }

    let mut template = Vec::with_capacity(2112);
    template.extend_from_slice(&padded[1984..2048]);
    template.extend_from_slice(&padded);
    template
}

fn sinc(value: f64) -> f64 {
    if value.abs() < 1e-12 {
        1.0
    } else {
        let x = std::f64::consts::PI * value;
        x.sin() / x
    }
}

/// 16-tap windowed-sinc sample at a fractional index.
pub fn sample_at(iq: &[Complex<f64>], point: f64) -> Option<Complex<f64>> {
    let base = point.floor() as isize;
    let mut sum = Complex::new(0.0, 0.0);
    let mut weight_sum = 0.0;
    for offset in -7..=8 {
        let index = base + offset;
        if index < 0 || index as usize >= iq.len() {
            continue;
        }
        let delta = point - index as f64;
        let mut weight = sinc(delta) * sinc(delta / 8.0);
        if delta.abs() >= 8.0 {
            weight = 0.0;
        }
        sum += iq[index as usize] * weight;
        weight_sum += weight;
    }
    if weight_sum.abs() < 1e-12 {
        None
    } else {
        Some(sum / weight_sum)
    }
}

/// Correlate a 250 MS/s CI16 capture against the PSS template on the 480 MS/s
/// grid. epoch is in 480 MS/s samples; cfo_hz is applied before correlation.
pub fn acquire_pss_250(
    iq_250: &[Complex<f64>],
    epoch_start: f64,
    epoch_stop: f64,
    step: f64,
    cfo_hz: f64,
) -> Option<(f64, f64)> {
    acquire_pss_ratio(iq_250, epoch_start, epoch_stop, step, cfo_hz, 250.0 / 480.0)
}

pub fn acquire_pss_480(
    iq: &[Complex<f64>],
    epoch_start: f64,
    epoch_stop: f64,
    step: f64,
    cfo_hz: f64,
) -> Option<(f64, f64)> {
    acquire_pss_ratio(iq, epoch_start, epoch_stop, step, cfo_hz, 1.0)
}

pub fn acquire_pss_ratio(
    iq: &[Complex<f64>],
    epoch_start: f64,
    epoch_stop: f64,
    step: f64,
    cfo_hz: f64,
    source_ratio: f64,
) -> Option<(f64, f64)> {
    let template = pss_reference_480();
    let template_energy: f64 = template.iter().map(|value| value.norm_sqr()).sum();
    let mut best: Option<(f64, f64)> = None;
    let mut sample = vec![Complex::new(0.0, 0.0); template.len()];
    let mut epoch = epoch_start;
    while epoch <= epoch_stop {
        let mut energy = 0.0;
        let mut valid = true;
        for (index, slot) in sample.iter_mut().enumerate() {
            let position = epoch + index as f64;
            let point = position * source_ratio;
            let Some(value) = sample_at(iq, point) else {
                valid = false;
                break;
            };
            let phase = -2.0 * std::f64::consts::PI * cfo_hz * position / FS_480;
            *slot = value * Complex::from_polar(1.0, phase);
            energy += slot.norm_sqr();
        }
        if valid {
            let mut correlation = Complex::new(0.0, 0.0);
            for (a, b) in sample.iter().zip(template.iter()) {
                correlation += a.conj() * b;
            }
            let denominator = (energy * template_energy).sqrt();
            if denominator > 0.0 {
                let score = correlation.norm() / denominator;
                if best.map_or(true, |(_, previous)| score > previous) {
                    best = Some((epoch, score));
                }
            }
        }
        epoch += step;
    }
    best
}

/// Read a little-endian interleaved int16 file.
pub fn read_ci16(path: &std::path::Path, max_samples: usize) -> std::io::Result<Vec<Complex<f64>>> {
    use std::io::Read;
    let mut file = std::fs::File::open(path)?;
    let mut bytes = Vec::new();
    file.read_to_end(&mut bytes)?;
    let count = (bytes.len() / 4).min(max_samples);
    let mut out = Vec::with_capacity(count);
    for index in 0..count {
        let i = i16::from_le_bytes([bytes[4 * index], bytes[4 * index + 1]]) as f64;
        let q = i16::from_le_bytes([bytes[4 * index + 2], bytes[4 * index + 3]]) as f64;
        out.push(Complex::new(i, q));
    }
    Ok(out)
}
/// Estimate CFO from the PSS correlation split into two halves.
pub fn estimate_pss_cfo_250(iq_250: &[Complex<f64>], epoch_480: f64) -> Option<f64> {
    estimate_pss_cfo_ratio(iq_250, epoch_480, 250.0 / 480.0)
}

pub fn estimate_pss_cfo_480(iq: &[Complex<f64>], epoch_480: f64) -> Option<f64> {
    estimate_pss_cfo_ratio(iq, epoch_480, 1.0)
}

pub fn estimate_pss_cfo_ratio(
    iq: &[Complex<f64>],
    epoch_480: f64,
    source_ratio: f64,
) -> Option<f64> {
    let template = pss_reference_480();
    let mut first = Complex::new(0.0, 0.0);
    let mut second = Complex::new(0.0, 0.0);
    for (index, reference) in template.iter().enumerate() {
        let position = epoch_480 + index as f64;
        let point = position * source_ratio;
        let value = sample_at(iq, point)?;
        if index < 1056 {
            first += value * reference.conj();
        } else {
            second += value * reference.conj();
        }
    }
    let phase = (second * first.conj()).arg();
    Some(phase * FS_480 / (2.0 * std::f64::consts::PI * 1056.0))
}
