//! TLE-driven scene generation for the 3D homepage.
//!
//! SGP4 is the TLE-native propagator. The optional HPOP track is a numerical
//! J2 RK4 integration initialized from the SGP4 osculating state; it is a
//! display-grade numerical track, not a full EGM/space-weather HPOP.

use std::path::Path;

use anyhow::{bail, Result};
use chrono::{Duration, Utc};
use serde::Serialize;

use crate::orbit::hpop;
use crate::orbit::propagator::{create_satellite, gmst, julian_date, propagate_teme};
use crate::orbit::tle::{parse_tle_file, tle_epoch};

#[derive(Serialize)]
pub struct SceneSatellite {
    pub name: String,
    pub norad: i32,
    pub sgp4: Vec<[f64; 3]>,
    pub hpop: Vec<[f64; 3]>,
}

#[derive(Serialize)]
pub struct OrbitScene {
    pub source: String,
    pub tle_epoch: String,
    pub generated_utc: String,
    pub earth_rotation_rad: f64,
    pub points_per_orbit: usize,
    pub satellites: Vec<SceneSatellite>,
}

pub fn generate_scene(tle_path: &Path, count: usize, samples: usize) -> Result<OrbitScene> {
    let entries = parse_tle_file(tle_path)?;
    if entries.is_empty() {
        bail!("no TLE entries");
    }
    let entry = &entries[0];
    let epoch = tle_epoch(&entry.1)?;
    let jd = julian_date(&epoch);
    let earth_rotation_rad = gmst(jd);
    let mut satellites = Vec::new();
    let samples = samples.max(32);

    for (name, line1, line2) in entries.iter().take(count) {
        let sat = create_satellite(line1, line2)?;
        let norad = line1
            .get(2..7)
            .and_then(|text| text.trim().parse::<i32>().ok())
            .unwrap_or(0);
        let mean_motion = line2
            .get(52..63)
            .ok_or_else(|| anyhow::anyhow!("TLE mean motion missing"))?
            .trim()
            .parse::<f64>()?;
        let period_s = 86_400.0 / mean_motion;
        let mut sgp4_points = Vec::with_capacity(samples + 1);
        let mut hpop_points = Vec::with_capacity(samples + 1);
        let (initial_position, initial_velocity) = propagate_teme(&sat, epoch)?;

        for index in 0..=samples {
            let fraction = index as f64 / samples as f64 - 0.5;
            let seconds = fraction * period_s;
            let time = epoch + Duration::milliseconds((seconds * 1000.0).round() as i64);
            let (position, _) = propagate_teme(&sat, time)?;
            sgp4_points.push([position.x, position.y, position.z]);

            let (hpop_position, _) = hpop::state_at(&initial_position, &initial_velocity, seconds);
            hpop_points.push([hpop_position.x, hpop_position.y, hpop_position.z]);
        }

        satellites.push(SceneSatellite {
            name: name.clone(),
            norad,
            sgp4: sgp4_points,
            hpop: hpop_points,
        });
    }

    Ok(OrbitScene {
        source: tle_path.to_string_lossy().to_string(),
        tle_epoch: epoch.to_rfc3339(),
        generated_utc: Utc::now().to_rfc3339(),
        earth_rotation_rad,
        points_per_orbit: samples + 1,
        satellites,
    })
}
