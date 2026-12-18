//! Code 5 / MCS-5 research data and payload primitives.
//!
//! The 2025-02-23 workbook contains 31 validated frames and 110 MCS-5
//! codewords from two Ku-band captures. This module keeps the derived frame
//! data and the parts of the payload chain that can be checked directly:
//! the directory CRC-24 and the 0x00 state message.

use anyhow::{bail, Result};
use serde::{Deserialize, Serialize};

pub mod header;
pub mod ldpc;
pub mod pn15;
pub mod real_scene;
pub mod viterbi;

use crate::core::coordinates::ecef_to_geodetic;

/// Raw workbook-derived dataset. The JSON file records the source hash.
pub const REAL_FRAMES_JSON: &str = include_str!("../../data/code5/real_frames_2025-02-23.json");

#[derive(Debug, Clone, Deserialize)]
pub struct RealFramesFile {
    pub source: String,
    pub source_sha256: String,
    pub frames: Vec<RealFrame>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct RealFrame {
    pub id: String,
    pub band: String,
    pub window: u32,
    pub frame: u32,
    pub sat_id: u16,
    pub norad: u32,
    pub utc: String,
    pub gps_second: u32,
    pub gps_nano: u32,
    pub ecef_m: [f64; 3],
    pub velocity_mps: [f32; 3],
    pub lat_deg: f64,
    pub lon_deg: f64,
    pub alt_m: f64,
    pub ground_lat_deg: f64,
    pub ground_lon_deg: f64,
    pub ground_alt_m: f64,
    pub q: u32,
    pub sdu_first_len: u32,
    pub h1_hex: String,
    pub h2_hex: String,
    pub directory_hex: String,
    pub message_hex: String,
    #[serde(default)]
    pub system_blocks_hex: Vec<String>,
    #[serde(default)]
    pub read_start_sample: u64,
    #[serde(default)]
    pub pss_file_time_s: f64,
    #[serde(default)]
    pub pss_sample: f64,
    #[serde(default)]
    pub byte_offset: u64,
    #[serde(default)]
    pub pss_correlation: f64,
    #[serde(default)]
    pub coarse_cfo_hz: f64,
    #[serde(default)]
    pub mcs_end_r: usize,
    #[serde(default)]
    pub h2_start: String,
    #[serde(default)]
    pub dir_len: usize,
    #[serde(default)]
    pub dir_crc_hex: String,
}

/// Parsed first 0x00 state message.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Code5Message {
    pub message_type: u8,
    pub tail_zero_bits: u8,
    pub satellite_id: u16,
    pub ecef_m: [f64; 3],
    pub velocity_mps: [f32; 3],
    pub gps_second: u32,
    pub gps_nano: u32,
    pub ground_ecef_m: Option<[f64; 3]>,
}

fn reverse_bits_u8(value: u8) -> u8 {
    value.reverse_bits()
}

/// CRC-24 used by the Code 5 directory.
///
/// Bytes are fed least-significant bit first; the register is 24 bits wide,
/// shifts left, and XORs 0x1F21C5 on feedback. The published comparison also
/// bit-reverses each of the three received CRC bytes.
pub fn crc24(data: &[u8]) -> u32 {
    let mut reg: u32 = 0x0AE0BC;
    for byte in data {
        for bit in 0..8 {
            let input = ((byte >> bit) & 1) as u32;
            let feedback = ((reg >> 23) & 1) ^ input;
            reg = (reg << 1) & 0xFF_FFFF;
            if feedback != 0 {
                reg ^= 0x1F21C5;
            }
        }
    }
    reg ^ 0xF51F43
}

/// Verify the last three directory bytes against the CRC-24.
pub fn directory_crc_ok(directory: &[u8]) -> bool {
    if directory.len() < 4 {
        return false;
    }
    let computed = crc24(&directory[..directory.len() - 3]);
    for index in 0..3 {
        let byte = ((computed >> (16 - 8 * index)) & 0xFF) as u8;
        if directory[directory.len() - 3 + index] != reverse_bits_u8(byte) {
            return false;
        }
    }
    true
}

/// Read up to 64 bits, least-significant bit first, from a byte string.
pub fn bits_u64(bytes: &[u8], start_bit: usize, length: usize) -> Option<u64> {
    if length > 64 || start_bit + length > bytes.len() * 8 {
        return None;
    }
    let mut value = 0u64;
    for offset in 0..length {
        let bit_index = start_bit + offset;
        let bit = (bytes[bit_index / 8] >> (bit_index % 8)) & 1;
        value |= (bit as u64) << offset;
    }
    Some(value)
}

pub fn bits_u32(bytes: &[u8], start_bit: usize, length: usize) -> Option<u32> {
    bits_u64(bytes, start_bit, length).map(|value| value as u32)
}

fn read_f64(bytes: &[u8], start_bit: usize) -> Option<f64> {
    bits_u64(bytes, start_bit, 64).map(f64::from_bits)
}

fn read_f32(bytes: &[u8], start_bit: usize) -> Option<f32> {
    bits_u32(bytes, start_bit, 32).map(f32::from_bits)
}

/// Parse the first 0x00 state message (135, 156 or 163 bytes).
pub fn parse_message(bytes: &[u8]) -> Result<Code5Message> {
    if !matches!(bytes.len(), 135 | 156 | 163) {
        bail!("unexpected 0x00 message length {}", bytes.len());
    }
    let message_type = bits_u32(bytes, 0, 8).unwrap() as u8;
    if message_type != 0 {
        bail!("not a type-0 state message: {message_type}");
    }
    let tail_zero_bits = bits_u32(bytes, 8, 3).unwrap() as u8;
    let satellite_id = bits_u32(bytes, 11, 15).unwrap() as u16;
    let ecef_m = [
        read_f64(bytes, 60).unwrap(),
        read_f64(bytes, 124).unwrap(),
        read_f64(bytes, 188).unwrap(),
    ];
    let velocity_mps = [
        read_f32(bytes, 252).unwrap(),
        read_f32(bytes, 284).unwrap(),
        read_f32(bytes, 316).unwrap(),
    ];
    let gps_second = bits_u32(bytes, 348, 32).unwrap();
    let gps_nano = bits_u32(bytes, 380, 32).unwrap();
    let ground_offset_bytes = match bytes.len() {
        135 => 75,
        156 => 96,
        163 => 103,
        _ => unreachable!(),
    };
    let ground_ecef_m = Some([
        read_f64(bytes, ground_offset_bytes * 8).unwrap(),
        read_f64(bytes, ground_offset_bytes * 8 + 64).unwrap(),
        read_f64(bytes, ground_offset_bytes * 8 + 128).unwrap(),
    ]);
    Ok(Code5Message {
        message_type,
        tail_zero_bits,
        satellite_id,
        ecef_m,
        velocity_mps,
        gps_second,
        gps_nano,
        ground_ecef_m,
    })
}

/// Load the derived 2025-02-23 dataset.
pub fn load_real_frames() -> Result<RealFramesFile> {
    Ok(serde_json::from_str(REAL_FRAMES_JSON)?)
}

/// Satellite ECEF position from a decoded frame, converted to WGS-84.
pub fn satellite_geodetic(frame: &RealFrame) -> (f64, f64, f64) {
    ecef_to_geodetic(frame.ecef_m[0], frame.ecef_m[1], frame.ecef_m[2])
}

/// Parse the directory and message bytes of a frame.
pub fn parse_frame(frame: &RealFrame) -> Result<(Vec<u8>, Code5Message)> {
    let directory = hex::decode(&frame.directory_hex)?;
    let message = hex::decode(&frame.message_hex)?;
    if !directory_crc_ok(&directory) {
        bail!("directory CRC failed for {}", frame.id);
    }
    Ok((directory, parse_message(&message)?))
}

/// Minimal hex decoder so the library does not need a new dependency.
pub mod hex {
    use anyhow::{bail, Result};

    pub fn decode(text: &str) -> Result<Vec<u8>> {
        let clean: Vec<u8> = text
            .bytes()
            .filter(|byte| !byte.is_ascii_whitespace())
            .collect();
        if clean.len() % 2 != 0 {
            bail!("odd hex length");
        }
        let mut out = Vec::with_capacity(clean.len() / 2);
        for pair in clean.chunks(2) {
            let hi = nibble(pair[0])?;
            let lo = nibble(pair[1])?;
            out.push((hi << 4) | lo);
        }
        Ok(out)
    }

    fn nibble(byte: u8) -> Result<u8> {
        match byte {
            b'0'..=b'9' => Ok(byte - b'0'),
            b'a'..=b'f' => Ok(byte - b'a' + 10),
            b'A'..=b'F' => Ok(byte - b'A' + 10),
            _ => bail!("invalid hex digit {}", byte as char),
        }
    }
}
