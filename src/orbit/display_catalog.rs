//! Compact SGP4 catalog for the homepage globe.
//!
//! Every satellite is propagated with SGP4 from its own TLE to one common
//! epoch, then sampled over one mean-motion revolution. The page interpolates
//! those samples. This is a propagated TLE drawing, not a measurement and not
//! the full numerical force model.

use std::fs::File;
use std::io::{BufWriter, Write};
use std::path::Path;

use anyhow::{bail, Result};
use chrono::{DateTime, Duration, Utc};

use crate::orbit::propagator::{create_satellite, gmst, julian_date, propagate_teme};
use crate::orbit::tle::{parse_tle_file, tle_epoch};

pub const DISPLAY_MAGIC: &[u8; 4] = b"LSGP";
pub const DISPLAY_VERSION: u16 = 1;

pub struct DisplayStats {
    pub written: usize,
    pub skipped: usize,
    pub points: usize,
    pub epoch: DateTime<Utc>,
    pub epoch_min: DateTime<Utc>,
    pub epoch_max: DateTime<Utc>,
}

pub fn write_display_catalog(tle_path: &Path, out: &Path, samples: usize) -> Result<DisplayStats> {
    let entries = parse_tle_file(tle_path)?;
    if entries.is_empty() {
        bail!("no TLE entries in {}", tle_path.display());
    }
    let samples = samples.max(8);
    let points = samples + 1;

    let mut epochs = Vec::with_capacity(entries.len());
    for (_, line1, _) in &entries {
        epochs.push(tle_epoch(line1)?);
    }
    let epoch_min = epochs.iter().copied().min().unwrap();
    let epoch_max = epochs.iter().copied().max().unwrap();
    let epoch = epoch_max;
    let earth_rotation_rad = gmst(julian_date(&epoch));

    let mut periods = Vec::with_capacity(entries.len());
    let mut tracks = Vec::with_capacity(entries.len());
    let mut skipped = 0usize;

    for (index, ((_, line1, line2), _)) in entries.iter().zip(epochs.iter()).enumerate() {
        if index > 0 && index % 1000 == 0 {
            eprintln!("sgp4 display {index}/{}", entries.len());
        }
        match propagate_track(line1, line2, epoch, points) {
            Ok((period_s, xyz)) => {
                periods.push(period_s);
                tracks.push(xyz);
            }
            Err(_) => skipped += 1,
        }
    }
    if periods.is_empty() {
        bail!("every TLE failed SGP4");
    }

    if let Some(parent) = out.parent() {
        std::fs::create_dir_all(parent)?;
    }
    let mut file = BufWriter::new(File::create(out)?);
    file.write_all(DISPLAY_MAGIC)?;
    file.write_all(&DISPLAY_VERSION.to_le_bytes())?;
    file.write_all(&(points as u16).to_le_bytes())?;
    file.write_all(&(periods.len() as u32).to_le_bytes())?;
    file.write_all(&earth_rotation_rad.to_le_bytes())?;
    file.write_all(&epoch.timestamp_millis().to_le_bytes())?;
    for period in &periods {
        file.write_all(&period.to_le_bytes())?;
    }
    for track in &tracks {
        for value in track {
            file.write_all(&value.to_le_bytes())?;
        }
    }
    file.flush()?;

    Ok(DisplayStats {
        written: periods.len(),
        skipped,
        points,
        epoch,
        epoch_min,
        epoch_max,
    })
}

fn propagate_track(
    line1: &str,
    line2: &str,
    epoch: DateTime<Utc>,
    points: usize,
) -> Result<(f32, Vec<f32>)> {
    let sat = create_satellite(line1, line2)?;
    let mean_motion = line2
        .get(52..63)
        .ok_or_else(|| anyhow::anyhow!("TLE mean motion missing"))?
        .trim()
        .parse::<f64>()?;
    if !(0.5..=20.0).contains(&mean_motion) {
        bail!("mean motion {mean_motion} rev/day is outside the LEO display range");
    }
    let period_s = 86_400.0 / mean_motion;
    let mut xyz = Vec::with_capacity(points * 3);
    for index in 0..points {
        let fraction = index as f64 / (points - 1) as f64;
        let time = epoch + Duration::milliseconds((fraction * period_s * 1000.0).round() as i64);
        let (position, _) = propagate_teme(&sat, time)?;
        let radius = position.norm();
        if !(6_500_000.0..=8_500_000.0).contains(&radius) {
            bail!("radius {radius} m is outside the display shell");
        }
        xyz.push(position.x as f32);
        xyz.push(position.y as f32);
        xyz.push(position.z as f32);
    }
    Ok((period_s as f32, xyz))
}
