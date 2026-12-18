//! TLE-driven scene generation for the 3D homepage.
//!
//! The fallback track is a J2 RK4 numerical propagation. The full track uses
//! SatKit's numerical HPOP force model (EGM2008, Sun/Moon, solid tides,
//! relativity, NRLMSISE-00 drag with space weather, and SRP) and is only built
//! when the native feature and the SatKit data files are available.

use std::path::Path;

use anyhow::{bail, Result};
use chrono::{Duration, Utc};
use serde::Serialize;

#[cfg(feature = "native")]
use crate::orbit::full_hpop;
use crate::orbit::hpop;
use crate::orbit::propagator::{create_satellite, gmst, julian_date, propagate_teme};
use crate::orbit::tle::{parse_tle_file, tle_epoch};

#[derive(Serialize)]
pub struct SceneSatellite {
    pub name: String,
    pub norad: i32,
    pub sgp4: Vec<[f64; 3]>,
    pub hpop: Vec<[f64; 3]>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub hpop_full: Vec<[f64; 3]>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cd_a_over_m: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cr_a_over_m: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hpop_steps: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hpop_evals: Option<usize>,
}

#[derive(Serialize)]
pub struct ForceModel {
    pub propagator: String,
    pub gravity: String,
    pub gravity_degree: u16,
    pub gravity_order: u16,
    pub drag: String,
    pub space_weather: String,
    pub srp: String,
    pub third_body: String,
    pub tides: String,
    pub relativity: bool,
    pub integrator: String,
    pub tolerance: String,
    pub initial_state: String,
    pub sat_properties: String,
    pub eop_coverage: bool,
}

#[derive(Serialize)]
pub struct OrbitScene {
    pub source: String,
    pub tle_epoch: String,
    pub generated_utc: String,
    pub earth_rotation_rad: f64,
    pub points_per_orbit: usize,
    pub frame: String,
    pub force_model: ForceModel,
    pub satellites: Vec<SceneSatellite>,
}

fn fallback_model() -> ForceModel {
    ForceModel {
        propagator: "J2 RK4 (display fallback)".to_string(),
        gravity: "point mass + J2".to_string(),
        gravity_degree: 2,
        gravity_order: 0,
        drag: "none".to_string(),
        space_weather: "none".to_string(),
        srp: "none".to_string(),
        third_body: "none".to_string(),
        tides: "none".to_string(),
        relativity: false,
        integrator: "fixed-step RK4, 5 s".to_string(),
        tolerance: "fixed step".to_string(),
        initial_state: "TLE SGP4 osculating state".to_string(),
        sat_properties: "none".to_string(),
        eop_coverage: false,
    }
}

fn full_model() -> ForceModel {
    ForceModel {
        propagator: "SatKit numerical HPOP".to_string(),
        gravity: "EGM2008 spherical harmonics".to_string(),
        gravity_degree: 70,
        gravity_order: 70,
        drag: "NRLMSISE-00 with space weather".to_string(),
        space_weather: "observed F10.7/Ap + SWPC forecast + MSAFE".to_string(),
        srp: "cannonball solar radiation pressure".to_string(),
        third_body: "Sun and Moon, JPL DE440".to_string(),
        tides: "solid Earth tides (IERS 2010)".to_string(),
        relativity: true,
        integrator: "Verner 9(8) RKV98, dense output".to_string(),
        tolerance: "abs 1e-10, rel 1e-10".to_string(),
        initial_state: "TLE SGP4 osculating TEME -> GCRF".to_string(),
        sat_properties: "CdA/m from TLE B*; CrA/m = 0.6 CdA/m (assumption)".to_string(),
        eop_coverage: true,
    }
}

pub fn generate_scene(tle_path: &Path, count: usize, samples: usize) -> Result<OrbitScene> {
    build_scene(tle_path, count, samples, false)
}

#[cfg(feature = "native")]
pub fn generate_scene_full(tle_path: &Path, count: usize, samples: usize) -> Result<OrbitScene> {
    build_scene(tle_path, count, samples, true)
}

fn build_scene(tle_path: &Path, count: usize, samples: usize, full: bool) -> Result<OrbitScene> {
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
            let fraction = index as f64 / samples as f64;
            let seconds = fraction * period_s;
            let time = epoch + Duration::milliseconds((seconds * 1000.0).round() as i64);
            let (position, _) = propagate_teme(&sat, time)?;
            #[cfg(feature = "native")]
            let sgp4_point = if full {
                full_hpop::teme_to_gcrf(&position, time)?
            } else {
                [position.x, position.y, position.z]
            };
            #[cfg(not(feature = "native"))]
            let sgp4_point = [position.x, position.y, position.z];
            sgp4_points.push(sgp4_point);

            let (hpop_position, _) = hpop::state_at(&initial_position, &initial_velocity, seconds);
            // Both numerical tracks must be expressed in the scene frame;
            // the J2 integration runs in TEME like its initial state.
            #[cfg(feature = "native")]
            let hpop_point = if full {
                full_hpop::teme_to_gcrf(&hpop_position, time)?
            } else {
                [hpop_position.x, hpop_position.y, hpop_position.z]
            };
            #[cfg(not(feature = "native"))]
            let hpop_point = [hpop_position.x, hpop_position.y, hpop_position.z];
            hpop_points.push(hpop_point);
        }

        #[cfg_attr(not(feature = "native"), allow(unused_mut))]
        let mut satellite = SceneSatellite {
            name: name.clone(),
            norad,
            sgp4: sgp4_points,
            hpop: hpop_points,
            hpop_full: Vec::new(),
            cd_a_over_m: None,
            cr_a_over_m: None,
            hpop_steps: None,
            hpop_evals: None,
        };

        #[cfg(feature = "native")]
        if full {
            let full_track = full_hpop::full_track(line1, line2, period_s, samples, epoch)?;
            satellite.hpop_full = full_track.points;
            satellite.cd_a_over_m = Some(full_track.cd_a_over_m);
            satellite.cr_a_over_m = Some(full_track.cr_a_over_m);
            satellite.hpop_steps = Some(full_track.accepted_steps);
            satellite.hpop_evals = Some(full_track.function_evals);
            let _ = full_track.initial_step_secs;
        }

        satellites.push(satellite);
    }

    Ok(OrbitScene {
        source: tle_path.to_string_lossy().to_string(),
        tle_epoch: epoch.to_rfc3339(),
        generated_utc: Utc::now().to_rfc3339(),
        earth_rotation_rad,
        points_per_orbit: samples + 1,
        frame: if full {
            "GCRF".to_string()
        } else {
            "TEME".to_string()
        },
        force_model: if full { full_model() } else { fallback_model() },
        satellites,
    })
}
