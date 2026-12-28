//! Receiver workflow on the decoded 2025-02-23 frame artifacts.
//!
//! This is the payload/state half of the StarlinkBeacon receiver workflow:
//! PSS anchor -> H1/H2 -> MCS-5 block boundaries -> directory -> 0x00 state ->
//! WGS-84. The IQ/PSS/SSS/FFT stages are represented by their recorded anchors;
//! the bytes below are the decoded on-air artifacts, not a fresh RF decode.

#[cfg(feature = "native")]
pub mod capture;
pub mod downlink;
pub mod frontend;
pub mod legacy;
pub mod pss;
#[cfg(feature = "native")]
pub mod qin;
pub mod sss;

use anyhow::{bail, Result};
use serde::Serialize;

use crate::code5::header::parse_header;
use crate::code5::pn15::descramble_frozen_word;
use crate::code5::{
    directory_crc_ok, hex, load_real_frames, parse_message, Code5Message, RealFrame,
};
use crate::core::coordinates::ecef_to_geodetic;
use crate::receiver::frontend::{
    decode_h1, decode_h1_with_ratio, decode_mcs5_word, decode_pdu, refine_anchors,
};
use num_complex::Complex;

#[derive(Debug, Clone, Serialize)]
pub struct StageReport {
    pub name: String,
    pub ok: bool,
    pub detail: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct ReceivedFrame {
    pub frame_id: String,
    pub satellite_id: u16,
    pub ecef_m: [f64; 3],
    pub velocity_mps: [f32; 3],
    pub gps_second: u32,
    pub gps_nano: u32,
    pub lat_deg: f64,
    pub lon_deg: f64,
    pub alt_m: f64,
    pub q: u32,
    pub stages: Vec<StageReport>,
}

fn stage(name: &str, ok: bool, detail: impl Into<String>) -> StageReport {
    StageReport {
        name: name.to_string(),
        ok,
        detail: detail.into(),
    }
}

/// Run the decoded-frame receiver workflow for one real frame.
pub fn receive_frame(frame: &RealFrame) -> Result<ReceivedFrame> {
    let mut stages = Vec::with_capacity(8);

    // 1. PSS anchor: the recorded timing/CFO must be finite and plausible.
    let anchor_ok = frame.pss_file_time_s.is_finite()
        && frame.pss_file_time_s >= 0.0
        && frame.coarse_cfo_hz.is_finite()
        && frame.pss_correlation > 0.5;
    stages.push(stage(
        "PSS anchor",
        anchor_ok,
        format!(
            "sample={} t={:.9}s corr={:.3} cfo={:.1}Hz",
            frame.read_start_sample,
            frame.pss_file_time_s,
            frame.pss_correlation,
            frame.coarse_cfo_hz
        ),
    ));
    if !anchor_ok {
        bail!("PSS anchor invalid for {}", frame.id);
    }

    // 2. H1: CRC, two coded blocks, MCS 5 and the first allocation quantity.
    let h1 = parse_header(&frame.h1_hex)?;
    let h1_ok = h1.crc_ok
        && h1.second_header_role == 0
        && h1.blocks == 2
        && h1.entry_count == 1
        && h1.mcs == 5
        && h1.quantity as u32 == frame.q;
    stages.push(stage(
        "H1 header",
        h1_ok,
        format!(
            "crc={} blocks={} entries={} mcs={} q={}",
            h1.crc_ok, h1.blocks, h1.entry_count, h1.mcs, h1.quantity
        ),
    ));
    if !h1_ok {
        bail!("H1 rejected for {}", frame.id);
    }

    // 3. H2: independent CRC and second-header role.
    let h2 = parse_header(&frame.h2_hex)?;
    let h2_ok = h2.crc_ok && h2.second_header_role == 1;
    stages.push(stage(
        "H2 header",
        h2_ok,
        format!(
            "crc={} blocks={} entries={}",
            h2.crc_ok, h2.blocks, h2.entry_count
        ),
    ));
    if !h2_ok {
        bail!("H2 rejected for {}", frame.id);
    }

    // 4. MCS-5 resource boundary and per-codeword systematic blocks.
    let expected_end = 228 + 2048 * frame.q as usize;
    let mut all = Vec::new();
    for block in &frame.system_blocks_hex {
        all.extend(hex::decode(block)?);
    }
    let blocks_ok = frame.system_blocks_hex.len() == frame.q as usize
        && all.len() == 128 * frame.q as usize
        && frame.mcs_end_r == expected_end;
    stages.push(stage(
        "MCS-5 blocks",
        blocks_ok,
        format!(
            "q={} blocks={} bytes={} end_r={} expected={}",
            frame.q,
            frame.system_blocks_hex.len(),
            all.len(),
            frame.mcs_end_r,
            expected_end
        ),
    ));
    if !blocks_ok {
        bail!("MCS-5 block layout rejected for {}", frame.id);
    }

    // 5. Directory length + CRC-24. The first two allocation bytes are L.
    if all.len() < 2 {
        bail!("allocation too short for {}", frame.id);
    }
    let dir_len = u16::from_le_bytes([all[0], all[1]]) as usize;
    let directory = &all[..dir_len.min(all.len())];
    let directory_ok = dir_len == frame.dir_len
        && dir_len <= all.len()
        && directory_crc_ok(directory)
        && directory[directory.len() - 3..]
            .iter()
            .map(|byte| format!("{byte:02X}"))
            .collect::<String>()
            == frame.dir_crc_hex.replace(' ', "").to_uppercase();
    stages.push(stage(
        "Directory CRC-24",
        directory_ok,
        format!(
            "L={} declared={} crc_bytes={}",
            dir_len, frame.dir_len, frame.dir_crc_hex
        ),
    ));
    if !directory_ok {
        bail!("directory rejected for {}", frame.id);
    }

    // 6. First 0x00 state message.
    let message_end = dir_len + frame.sdu_first_len as usize;
    if message_end > all.len() {
        bail!("message extends past allocation for {}", frame.id);
    }
    let message_bytes = &all[dir_len..message_end];
    let message = parse_message(message_bytes)?;
    let message_ok = message.satellite_id == frame.sat_id
        && message.gps_second == frame.gps_second
        && message.gps_nano == frame.gps_nano;
    stages.push(stage(
        "0x00 state",
        message_ok,
        format!(
            "sat={} gps={}.{:09} bytes={}",
            message.satellite_id,
            message.gps_second,
            message.gps_nano,
            message_bytes.len()
        ),
    ));
    if !message_ok {
        bail!("state message rejected for {}", frame.id);
    }

    // 7. WGS-84 conversion from the decoded ECEF state.
    let (lat, lon, alt) = ecef_to_geodetic(message.ecef_m[0], message.ecef_m[1], message.ecef_m[2]);
    let geodetic_ok = (lat - frame.lat_deg).abs() < 1.0e-6
        && (lon - frame.lon_deg).abs() < 1.0e-6
        && (alt - frame.alt_m).abs() < 0.01;
    stages.push(stage(
        "WGS-84",
        geodetic_ok,
        format!("{lat:.9} {lon:.9} {alt:.3}"),
    ));
    if !geodetic_ok {
        bail!("WGS-84 mismatch for {}", frame.id);
    }

    Ok(ReceivedFrame {
        frame_id: frame.id.clone(),
        satellite_id: message.satellite_id,
        ecef_m: message.ecef_m,
        velocity_mps: message.velocity_mps,
        gps_second: message.gps_second,
        gps_nano: message.gps_nano,
        lat_deg: lat,
        lon_deg: lon,
        alt_m: alt,
        q: frame.q,
        stages,
    })
}

/// Run the workflow over all 31 real frames.
pub fn receive_all_real_frames() -> Result<Vec<ReceivedFrame>> {
    let file = load_real_frames()?;
    let mut out = Vec::with_capacity(file.frames.len());
    for frame in &file.frames {
        out.push(receive_frame(frame)?);
    }
    Ok(out)
}

#[derive(Debug, Clone, Serialize)]
pub struct ReceivedIq {
    pub h1_words: [u32; 2],
    pub h2_words: Vec<u32>,
    pub q: u32,
    pub slots: usize,
    pub directory_len: usize,
    pub message: Code5Message,
    pub lat_deg: f64,
    pub lon_deg: f64,
    pub alt_m: f64,
}

/// Full receiver on a 250 MS/s capture with known epoch/scale/CFO anchors.
pub fn receive_iq(
    iq_250: &[Complex<f64>],
    epoch_480: f64,
    scale: f64,
    cfo_hz: f64,
) -> Result<ReceivedIq> {
    let h1 = decode_h1(iq_250, epoch_480, scale, cfo_hz)?;
    decode_with_h1(h1)
}

/// Full receiver on a 480 MS/s NPY/flat capture.
pub fn receive_iq_480(
    iq_480: &[Complex<f64>],
    epoch_480: f64,
    scale: f64,
    cfo_hz: f64,
) -> Result<ReceivedIq> {
    let h1 = decode_h1_with_ratio(iq_480, epoch_480, scale, cfo_hz, 1.0)?;
    decode_with_h1(h1)
}

fn decode_with_h1(h1: crate::receiver::frontend::H1Result) -> Result<ReceivedIq> {
    anyhow::ensure!(
        h1.header.crc_ok && h1.header.second_header_role == 0 && h1.header.mcs == 5,
        "invalid H1 CRC, role or MCS"
    );
    let q = h1.header.quantity as u32;
    let h2_start = 228 + 2048 * q as usize;
    let h2 = decode_pdu(&h1.normalized, h2_start, "h2")?;
    anyhow::ensure!(
        h2.header.crc_ok && h2.header.second_header_role == 1,
        "invalid H2 CRC or role"
    );

    let mut bytes = Vec::new();
    for word in 0..q as usize {
        let start = 228 + word * 2048;
        let bits = decode_mcs5_word(&h1.normalized, start)?;
        let block = descramble_frozen_word(&bits[..1024]);
        bytes.extend_from_slice(&block);
    }
    if bytes.len() < 2 {
        bail!("MCS-5 payload too short");
    }
    let directory_len = u16::from_le_bytes([bytes[0], bytes[1]]) as usize;
    if directory_len < 4 || directory_len > bytes.len() {
        bail!(
            "directory length {directory_len} outside {} bytes",
            bytes.len()
        );
    }
    if !directory_crc_ok(&bytes[..directory_len]) {
        bail!("directory CRC-24 failed");
    }
    let message = [135usize, 156, 163]
        .iter()
        .find_map(|&length| {
            if directory_len + length <= bytes.len() {
                parse_message(&bytes[directory_len..directory_len + length]).ok()
            } else {
                None
            }
        })
        .ok_or_else(|| anyhow::anyhow!("no 0x00 state message"))?;
    let (lat, lon, alt) = ecef_to_geodetic(message.ecef_m[0], message.ecef_m[1], message.ecef_m[2]);
    Ok(ReceivedIq {
        h1_words: h1.words,
        h2_words: h2.words,
        q,
        slots: h1.slots,
        directory_len,
        message,
        lat_deg: lat,
        lon_deg: lon,
        alt_m: alt,
    })
}

/// Autonomous variant: refine CFO and sampling scale from the pilot phase,
/// then decode the frame with the refined anchors.
pub fn receive_iq_autonomous(
    iq_250: &[Complex<f64>],
    epoch_480: f64,
    coarse_cfo_hz: f64,
) -> Result<ReceivedIq> {
    let (scale, cfo, _) = refine_anchors(iq_250, epoch_480, 1.0, coarse_cfo_hz)?;
    receive_iq(iq_250, epoch_480, scale, cfo)
}
