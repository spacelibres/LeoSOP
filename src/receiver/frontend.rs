//! 480 MS/s OFDM grid, SSS channel, pilot equalization and H1 soft decode.

use anyhow::{bail, Result};
use num_complex::Complex;
use rustfft::FftPlanner;

use crate::code5::header::{parse_header, HeaderFields};
use crate::code5::viterbi::{decode as viterbi_decode, encode as viterbi_encode};
use crate::receiver::pss::sample_at;
use crate::receiver::sss::sss_reference;

pub const FS_480: f64 = 480_000_000.0;
pub const FFT_SIZE: usize = 2048;
pub const CP: usize = 64;
pub const SYMBOL: usize = 2112;

pub fn loaded_carriers() -> Vec<i32> {
    (-512..-2).chain(2..512).collect()
}

pub fn pilot_carriers() -> Vec<i32> {
    (-496..=-489).chain(488..=495).collect()
}

const TRAIN_PILOTS: [usize; 8] = [0, 2, 4, 6, 8, 10, 12, 14];

#[derive(Debug, Clone)]
pub struct Grid {
    pub spectra: Vec<Vec<Complex<f64>>>,
    pub slots: Vec<usize>,
}

fn gaussian_smooth(values: &[Complex<f64>], sigma: f64) -> Vec<Complex<f64>> {
    let radius = (4.0 * sigma).ceil() as isize;
    let mut kernel = Vec::with_capacity((2 * radius + 1) as usize);
    for offset in -radius..=radius {
        kernel.push((-0.5 * (offset as f64 / sigma).powi(2)).exp());
    }
    let total: f64 = kernel.iter().sum();
    let mut out = Vec::with_capacity(values.len());
    for index in 0..values.len() {
        let mut sum = Complex::new(0.0, 0.0);
        for (kernel_index, weight) in kernel.iter().enumerate() {
            let offset = kernel_index as isize - radius;
            let source = (index as isize + offset).clamp(0, values.len() as isize - 1) as usize;
            sum += values[source] * (weight / total);
        }
        out.push(sum);
    }
    out
}

fn sss_channel(observed: &[Complex<f64>], reference: &[Complex<f64>]) -> Vec<Complex<f64>> {
    let mut raw = Vec::with_capacity(observed.len());
    for (value, reference) in observed.iter().zip(reference.iter()) {
        raw.push(if reference.norm_sqr() > 1e-12 {
            value / reference
        } else {
            Complex::new(0.0, 0.0)
        });
    }
    let mut out = gaussian_smooth(&raw[..510], 2.0);
    out.extend(gaussian_smooth(&raw[510..], 2.0));
    out
}

/// Capture slots 1..301 on the 480 MS/s grid, interpolating from 250 MS/s IQ.
pub fn capture_grid(
    iq_250: &[Complex<f64>],
    epoch_480: f64,
    scale: f64,
    frequency_hz: f64,
) -> Result<Grid> {
    capture_grid_with_ratio(iq_250, epoch_480, scale, frequency_hz, 250.0 / 480.0)
}

pub fn capture_grid_with_ratio(
    iq: &[Complex<f64>],
    epoch_480: f64,
    scale: f64,
    frequency_hz: f64,
    source_ratio: f64,
) -> Result<Grid> {
    let loaded = loaded_carriers();
    let mut planner = FftPlanner::<f64>::new();
    let fft = planner.plan_fft_forward(FFT_SIZE);
    let mut spectra = Vec::new();
    let mut slots = Vec::new();
    for slot in 1..=301usize {
        let mut time = vec![Complex::new(0.0, 0.0); FFT_SIZE];
        for (index, value) in time.iter_mut().enumerate() {
            let position = epoch_480 + (slot * SYMBOL + CP + index) as f64 * scale;
            let point = position * source_ratio;
            let Some(sample) = sample_at(iq, point) else {
                return Ok(Grid { spectra, slots });
            };
            let phase = -2.0 * std::f64::consts::PI * frequency_hz * position / FS_480;
            *value = sample * Complex::from_polar(1.0, phase);
        }
        fft.process(&mut time);
        let row = loaded
            .iter()
            .map(|&carrier| time[carrier.rem_euclid(2048) as usize])
            .collect();
        spectra.push(row);
        slots.push(slot);
    }
    Ok(Grid { spectra, slots })
}

#[derive(Debug, Clone)]
pub struct PilotResidual {
    pub frequency_hz: f64,
    pub clock_fraction: f64,
    pub training_slots: usize,
}

fn pilot_ratios(grid: &Grid) -> Result<Vec<Vec<Complex<f64>>>> {
    let loaded = loaded_carriers();
    let pilots = pilot_carriers();
    let reference = sss_reference()?;
    let sss_reference_loaded: Vec<Complex<f64>> = loaded
        .iter()
        .map(|&carrier| reference[carrier.rem_euclid(1024) as usize])
        .collect();
    let channel = sss_channel(&grid.spectra[0], &sss_reference_loaded);
    let pilot_positions: Vec<usize> = pilots
        .iter()
        .map(|pilot| {
            loaded
                .iter()
                .position(|&carrier| carrier == *pilot)
                .unwrap()
        })
        .collect();
    let pn_bits = pn_bits();
    let mut rows = Vec::with_capacity(grid.spectra.len().saturating_sub(1));
    for slot_index in 1..grid.spectra.len() {
        let slot = grid.slots[slot_index];
        let mut row = Vec::with_capacity(TRAIN_PILOTS.len());
        for &pilot_index in &TRAIN_PILOTS {
            let loaded_index = pilot_positions[pilot_index];
            let carrier = loaded[loaded_index];
            let pn = pn_reference(&pn_bits, carrier, slot);
            row.push(grid.spectra[slot_index][loaded_index] / channel[loaded_index] / pn);
        }
        rows.push(row);
    }
    Ok(rows)
}

/// Frequency/clock residual from the pilot phase across training slots.
pub fn pilot_residual(grid: &Grid) -> Result<PilotResidual> {
    let ratios = pilot_ratios(grid)?;
    let slots = &grid.slots[1..];
    let use_slots: Vec<usize> = (0..slots.len())
        .filter(|&index| slots[index] >= 50 && slots[index] <= 289)
        .collect();
    if use_slots.len() < 32 {
        bail!("insufficient pilot training slots");
    }
    let mut slopes = Vec::with_capacity(TRAIN_PILOTS.len());
    for pilot in 0..TRAIN_PILOTS.len() {
        let mut phases: Vec<f64> = use_slots
            .iter()
            .map(|&index| ratios[index][pilot].arg())
            .collect();
        for index in 1..phases.len() {
            let mut delta = phases[index] - phases[index - 1];
            while delta > std::f64::consts::PI {
                delta -= 2.0 * std::f64::consts::PI;
            }
            while delta < -std::f64::consts::PI {
                delta += 2.0 * std::f64::consts::PI;
            }
            phases[index] = phases[index - 1] + delta;
        }
        let times: Vec<f64> = use_slots
            .iter()
            .map(|&index| slots[index] as f64 * 4.4e-6)
            .collect();
        let n = times.len() as f64;
        let sum_t: f64 = times.iter().sum();
        let sum_tt: f64 = times.iter().map(|value| value * value).sum();
        let sum_y: f64 = phases.iter().sum();
        let sum_ty: f64 = times
            .iter()
            .zip(phases.iter())
            .map(|(time, phase)| time * phase)
            .sum();
        let denominator = n * sum_tt - sum_t * sum_t;
        slopes.push((n * sum_ty - sum_t * sum_y) / denominator);
    }
    let pilots = pilot_carriers();
    let k_values: Vec<f64> = TRAIN_PILOTS
        .iter()
        .map(|&index| pilots[index] as f64)
        .collect();
    let n = k_values.len() as f64;
    let sum_k: f64 = k_values.iter().sum();
    let sum_kk: f64 = k_values.iter().map(|value| value * value).sum();
    let sum_y: f64 = slopes.iter().sum();
    let sum_ky: f64 = k_values.iter().zip(slopes.iter()).map(|(k, y)| k * y).sum();
    let denominator = n * sum_kk - sum_k * sum_k;
    let intercept = (sum_y - (n * sum_ky - sum_k * sum_y) / denominator * sum_k) / n;
    let slope = (n * sum_ky - sum_k * sum_y) / denominator;
    Ok(PilotResidual {
        frequency_hz: intercept / (2.0 * std::f64::consts::PI),
        clock_fraction: -slope / (2.0 * std::f64::consts::PI * 234_375.0),
        training_slots: use_slots.len(),
    })
}

/// Iteratively refine CFO and sampling scale from the pilot phase.
pub fn refine_anchors(
    iq_250: &[Complex<f64>],
    epoch_480: f64,
    mut scale: f64,
    mut frequency_hz: f64,
) -> Result<(f64, f64, PilotResidual)> {
    let mut residual = PilotResidual {
        frequency_hz: 0.0,
        clock_fraction: 0.0,
        training_slots: 0,
    };
    for _ in 0..3 {
        let grid = capture_grid(iq_250, epoch_480, scale, frequency_hz)?;
        residual = pilot_residual(&grid)?;
        frequency_hz += residual.frequency_hz;
        scale *= 1.0 + residual.clock_fraction;
    }
    Ok((scale, frequency_hz, residual))
}

#[derive(Debug, Clone)]
pub struct H1Result {
    pub header: HeaderFields,
    pub words: [u32; 2],
    pub pilot_evm: f64,
    pub slots: usize,
    pub normalized: Vec<Complex<f64>>,
}

#[derive(Debug, Clone)]
pub struct PduResult {
    pub header: HeaderFields,
    pub words: Vec<u32>,
    pub bits: Vec<u8>,
    pub start: usize,
}

/// Decode one 2048-bit MCS-5 codeword from the equalized resources.
pub fn decode_mcs5_word(normalized: &[Complex<f64>], start: usize) -> Result<Vec<u8>> {
    if start + 2048 > normalized.len() {
        bail!("MCS-5 word outside resources");
    }
    let llr: Vec<f64> = normalized[start..start + 2048]
        .iter()
        .map(|value| 200.0 * value.re)
        .collect();
    let code = crate::code5::ldpc::LdpcCode::mcs5();
    let bits = code.decode_min_sum(&llr, 60, 0.8);
    if code.unsatisfied(&bits) != 0 {
        bail!("MCS-5 parity failed at offset {start}");
    }
    Ok(bits)
}

fn bits_prefix(bits: &[u8]) -> u16 {
    bits.iter()
        .take(16)
        .fold(0u16, |value, &bit| (value << 1) | (bit as u16 & 1))
}

fn little_bits(bits: &[u8]) -> u32 {
    bits.iter().enumerate().fold(0u32, |value, (index, &bit)| {
        value | ((bit as u32 & 1) << index)
    })
}

/// Decode one H1/H2 PDU at a non-pilot resource offset.
pub fn decode_pdu(normalized: &[Complex<f64>], start: usize, kind: &str) -> Result<PduResult> {
    if start + 114 > normalized.len() {
        bail!("PDU {kind} outside resources");
    }
    let first_llr: Vec<f64> = normalized[start..start + 114]
        .iter()
        .map(|value| value.re)
        .collect();
    let first = viterbi_decode(&first_llr, 32);
    let prefix = bits_prefix(&first);
    let blocks = little_bits(&first[8..11]) as usize;
    let entries = little_bits(&first[12..16]) as usize;
    let role = first[5];
    let admitted = (2..=7).contains(&blocks)
        && (1..=15).contains(&entries)
        && 16 + 20 * entries + 8 <= 32 * blocks
        && if kind == "h1" {
            prefix == 0x3048 && role == 0
        } else {
            (prefix >> 8) == 0x34 && role == 1
        };
    if !admitted {
        bail!("PDU {kind} not admitted: prefix={prefix:04X} role={role} blocks={blocks} entries={entries}");
    }
    let needed = 114 * blocks;
    if start + needed > normalized.len() {
        bail!("PDU {kind} needs {needed} resources");
    }
    let mut bits = Vec::with_capacity(32 * blocks);
    for block in 0..blocks {
        let llr: Vec<f64> = normalized[start + block * 114..start + (block + 1) * 114]
            .iter()
            .map(|value| value.re)
            .collect();
        bits.extend(viterbi_decode(&llr, 32));
    }
    let words: Vec<u32> = bits.chunks(32).map(bits_to_u32).collect();
    let header = parse_header(
        &words
            .iter()
            .map(|word| format!("{word:08X}"))
            .collect::<Vec<_>>()
            .join(" "),
    )?;
    Ok(PduResult {
        header,
        words,
        bits,
        start,
    })
}

fn median(mut values: Vec<f64>) -> f64 {
    values.sort_by(|a, b| a.total_cmp(b));
    values[values.len() / 2]
}

fn bits_to_u32(bits: &[u8]) -> u32 {
    bits.iter()
        .fold(0u32, |value, &bit| (value << 1) | (bit as u32 & 1))
}

/// Decode the H1 header from a 250 MS/s capture using the known UT geometry.
pub fn decode_h1(
    iq_250: &[Complex<f64>],
    epoch_480: f64,
    scale: f64,
    frequency_hz: f64,
) -> Result<H1Result> {
    decode_h1_with_ratio(iq_250, epoch_480, scale, frequency_hz, 250.0 / 480.0)
}

pub fn decode_h1_with_ratio(
    iq: &[Complex<f64>],
    epoch_480: f64,
    scale: f64,
    frequency_hz: f64,
    source_ratio: f64,
) -> Result<H1Result> {
    let grid = capture_grid_with_ratio(iq, epoch_480, scale, frequency_hz, source_ratio)?;
    if grid.spectra.len() < 2 {
        bail!("not enough slots: {}", grid.spectra.len());
    }
    let loaded = loaded_carriers();
    let pilots = pilot_carriers();
    let reference = sss_reference()?;
    let sss_reference_loaded: Vec<Complex<f64>> = loaded
        .iter()
        .map(|&carrier| reference[carrier.rem_euclid(1024) as usize])
        .collect();
    let channel = sss_channel(&grid.spectra[0], &sss_reference_loaded);

    let pilot_positions: Vec<usize> = pilots
        .iter()
        .map(|pilot| {
            loaded
                .iter()
                .position(|&carrier| carrier == *pilot)
                .unwrap()
        })
        .collect();
    let nonpilot_positions: Vec<usize> = (0..loaded.len())
        .filter(|index| !pilot_positions.contains(index))
        .collect();

    let pn_bits = pn_bits();
    let mut equalized = Vec::new();
    for slot_index in 1..grid.spectra.len() {
        let slot = grid.slots[slot_index];
        let mut equal = Vec::with_capacity(loaded.len());
        for (index, &_carrier) in loaded.iter().enumerate() {
            equal.push(grid.spectra[slot_index][index] / channel[index]);
        }
        let pn: Vec<Complex<f64>> = loaded
            .iter()
            .map(|&carrier| pn_reference(&pn_bits, carrier, slot))
            .collect();
        let ratios: Vec<Complex<f64>> = pilot_positions
            .iter()
            .map(|&index| equal[index] / pn[index])
            .collect();
        let k_values: Vec<f64> = TRAIN_PILOTS
            .iter()
            .map(|&index| pilots[index] as f64)
            .collect();
        let mut phases: Vec<f64> = TRAIN_PILOTS
            .iter()
            .map(|&index| ratios[index].arg())
            .collect();
        for index in 1..phases.len() {
            let mut delta = phases[index] - phases[index - 1];
            while delta > std::f64::consts::PI {
                delta -= 2.0 * std::f64::consts::PI;
            }
            while delta < -std::f64::consts::PI {
                delta += 2.0 * std::f64::consts::PI;
            }
            phases[index] = phases[index - 1] + delta;
        }
        let n = k_values.len() as f64;
        let sum_k: f64 = k_values.iter().sum();
        let sum_kk: f64 = k_values.iter().map(|k| k * k).sum();
        let sum_y: f64 = phases.iter().sum();
        let sum_ky: f64 = k_values.iter().zip(phases.iter()).map(|(k, y)| k * y).sum();
        let denominator = n * sum_kk - sum_k * sum_k;
        let slope = (n * sum_ky - sum_k * sum_y) / denominator;
        let intercept = (sum_y - slope * sum_k) / n;
        let gain = median(
            TRAIN_PILOTS
                .iter()
                .map(|&index| ratios[index].norm())
                .collect(),
        );
        let mut corrected = Vec::with_capacity(nonpilot_positions.len());
        for &index in &nonpilot_positions {
            let correction =
                Complex::from_polar(1.0 / gain, -(intercept + slope * loaded[index] as f64));
            corrected.push(equal[index] * correction * pn[index].conj());
        }
        equalized.extend(corrected);
    }

    header_from_resources(&equalized, grid.spectra.len())
}

/// The Qin MAT contains equalized FFT bins in native, unshifted order.
/// The adapter omits the SSS and passes 20 data slots, enough for H1,
/// eight MCS-5 words and the longest H2. Never pad a larger allocation.
pub fn qin_header(bins: &[Complex<f64>]) -> Result<H1Result> {
    if bins.len() != 20 * 1024 {
        bail!("expected 20 data symbols");
    }
    let pilots = pilot_carriers();
    let bits = pn_bits();
    let mut resources = Vec::with_capacity(20 * 1004);
    let carriers: Vec<_> = loaded_carriers()
        .into_iter()
        .filter(|k| !pilots.contains(k))
        .collect();
    for (i, row) in bins.chunks_exact(1024).enumerate() {
        for &k in &carriers {
            let v = row[k.rem_euclid(1024) as usize];
            if !v.re.is_finite() || !v.im.is_finite() {
                bail!("nonfinite data symbol");
            }
            resources.push(v * pn_reference(&bits, k, i + 2).conj());
        }
    }
    header_from_resources(&resources, 20)
}

fn header_from_resources(equalized: &[Complex<f64>], slots: usize) -> Result<H1Result> {
    let prefix = 0x3048u32;
    let mut known_bits = Vec::with_capacity(32);
    for shift in (0..16).rev() {
        known_bits.push(((prefix >> shift) & 1) as u8);
    }
    known_bits.extend(std::iter::repeat(0).take(16));
    let coded = viterbi_encode(&known_bits);
    let signs: Vec<f64> = coded[..48]
        .iter()
        .map(|&bit| if bit == 0 { 1.0 } else { -1.0 })
        .collect();
    let gain_complex: Complex<f64> = equalized[..48]
        .iter()
        .zip(signs.iter())
        .map(|(value, sign)| value * *sign)
        .sum::<Complex<f64>>()
        / 48.0;
    if gain_complex.norm() < 1e-12 {
        bail!("zero H1 gain");
    }
    let normalized: Vec<Complex<f64>> =
        equalized.iter().map(|value| value / gain_complex).collect();
    let llr: Vec<f64> = normalized[..228].iter().map(|value| value.re).collect();
    let mut h1_bits = Vec::with_capacity(64);
    h1_bits.extend(viterbi_decode(&llr[..114], 32));
    h1_bits.extend(viterbi_decode(&llr[114..228], 32));
    let words = [bits_to_u32(&h1_bits[..32]), bits_to_u32(&h1_bits[32..])];
    let header = parse_header(&format!("{:08X} {:08X}", words[0], words[1]))?;
    Ok(H1Result {
        header,
        words,
        pilot_evm: 0.0,
        slots,
        normalized,
    })
}

fn pn_bits() -> Vec<u8> {
    let init = [0u8, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 1, 0];
    let mut bits = vec![0u8; 32767];
    bits[..15].copy_from_slice(&init);
    for index in 15..bits.len() {
        bits[index] = bits[index - 14] ^ bits[index - 15];
    }
    bits
}

fn pn_reference(bits: &[u8], carrier: i32, slot: usize) -> Complex<f64> {
    let signed = if carrier < 512 {
        carrier
    } else {
        carrier - 1024
    };
    let ordinal = if signed < 0 {
        signed + 512
    } else {
        signed + 508
    };
    let d = 1020 * (slot as i32 - 17) + ordinal;
    let first = (d + 16327).rem_euclid(32767) as usize;
    let second = (d + 16320).rem_euclid(32767) as usize;
    let rotation = 2 * bits[first] as i32 + (1 ^ bits[second]) as i32 + 1;
    Complex::from_polar(1.0, 0.5 * std::f64::consts::PI * rotation as f64)
}
