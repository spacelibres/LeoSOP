//! Offline conversion only. Verify the whole input before parsing the pinned
//! little-endian real/imaginary f64 compound layout of the MATLAB v7.3 file.
use super::{Record, LEGACY, MAGIC, QIN};
use crate::receiver::{
    decode_with_h1,
    frontend::{decode_h1_with_ratio, qin_header, H1Result},
    legacy,
};
use anyhow::{ensure, Result};
use hdf5_reader::{Hdf5File, OpenOptions};
use num_complex::Complex;
use sha2::{Digest, Sha256};
use std::{fs::File, io::copy, path::Path};

fn verify(path: &Path, hash: &str) -> Result<()> {
    let mut sha = Sha256::new();
    copy(&mut File::open(path)?, &mut sha)?;
    ensure!(
        format!("{:x}", sha.finalize()) == hash,
        "unrecognized capture"
    );
    Ok(())
}

fn append(
    out: &mut Vec<u8>,
    h1: H1Result,
    toa_s: f64,
    sinr_db: Option<f64>,
    id: u16,
) -> Result<()> {
    let mut points = Vec::with_capacity(512);
    for z in &h1.normalized[..256] {
        for x in [z.re, z.im] {
            ensure!(x.is_finite(), "nonfinite symbol");
            points.push((x * 64.).round() as i8 as u8);
        }
    }
    let frame = decode_with_h1(h1)?;
    let msg = frame.message;
    ensure!(
        msg.satellite_id == id && msg.gps_nano < 1_000_000_000 && frame.q > 0,
        "invalid broadcast"
    );
    let row = Record {
        toa_s,
        sinr_db,
        satellite: id,
        gps_second: msg.gps_second,
        gps_nano: msg.gps_nano,
        xyz: msg.ecef_m,
        velocity: msg.velocity_mps,
        words: frame.h1_words,
        cw: frame.q,
    };
    let data = serde_json::to_vec(&row)?;
    out.extend(u16::try_from(data.len())?.to_le_bytes());
    out.extend(data);
    out.extend(points);
    Ok(())
}

fn qin(out: &mut Vec<u8>) -> Result<()> {
    let path = Path::new("data/field/qin/decodedExemplarFrames_20251019T2214.mat");
    verify(
        path,
        "86ca4b20970e79d4ab5b6612262b1dc0a1335f4e6e54bf8b381aedcc6054c77b",
    )?;
    let file = Hdf5File::open_with_options(
        path,
        OpenOptions::default().with_max_read_bytes(QIN * 301 * 1024 * 16),
    )?;
    let toa = file.dataset("/TOAs")?.read_array::<f64>()?;
    let sinr = file.dataset("/SINRs")?.read_array::<f64>()?;
    let soft = file.dataset("/yDataSoft")?;
    ensure!(
        soft.shape() == [QIN as u64, 301, 1024] && toa.len() == QIN && sinr.len() == QIN,
        "unexpected dataset"
    );
    eprintln!(
        "Reading verified Qin soft symbols, chunks {:?}",
        soft.chunks()
    );
    let bytes = soft.read_raw_bytes()?;
    ensure!(
        bytes.len() == QIN * 301 * 1024 * 16,
        "incomplete compound array"
    );
    let mut last = 0.;
    for (index, (t, s)) in toa.iter().zip(sinr.iter()).enumerate() {
        ensure!(
            t.is_finite() && *t > last && s.is_finite(),
            "invalid time or SINR"
        );
        last = *t;
        let start = (index * 301 + 1) * 1024 * 16;
        let bins: Vec<_> = bytes[start..start + 20 * 1024 * 16]
            .chunks_exact(16)
            .map(|b| {
                Complex::new(
                    f64::from_le_bytes(b[..8].try_into().unwrap()),
                    f64::from_le_bytes(b[8..].try_into().unwrap()),
                )
            })
            .collect();
        append(out, qin_header(&bins)?, *t, Some(*s), 31848)?;
        // Store normalized, frequency-ordered mean soft-symbol energy. The
        // equalizer has removed absolute RF gain. This is never dBFS.
        for k in 0..1024 {
            let p = bins[(k + 512) % 1024..]
                .iter()
                .step_by(1024)
                .map(|z| z.norm_sqr())
                .sum::<f64>()
                / 20.;
            ensure!(p.is_finite(), "nonfinite FFT bin");
            out.push((40. * p.max(1e-3).log10()).round() as i8 as u8);
        }
    }
    Ok(())
}

pub fn build() -> Result<Vec<u8>> {
    let mut out = MAGIC.to_vec();
    qin(&mut out)?;
    let path = Path::new("data/field/legacy/Starlink_Downlink_IQ.npy");
    verify(
        path,
        "a218fc9d307b7c0f3acb8263529ab5a690618119604adbcc4847ea87e6272abf",
    )?;
    let iq = legacy::read_npy_complex64(path, 13_000_000)?;
    let report = legacy::track_legacy_adaptive(&iq, 639992., 45170.4, LEGACY)?;
    ensure!(report.frames.len() == LEGACY, "legacy track incomplete");
    for r in report.frames {
        append(
            &mut out,
            decode_h1_with_ratio(&iq, r.epoch_480, 1., r.cfo_hz, 1.)?,
            r.epoch_480 / 480e6,
            None,
            2472,
        )?;
    }
    Ok(out)
}
