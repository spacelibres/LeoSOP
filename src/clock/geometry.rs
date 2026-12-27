//! Sensitivity experiment on real geometry. GPS range residuals and
//! independent radius measurements are controlled injections, not truth.
use super::radial::{fit, Epoch, Link, RadialObservation};
use anyhow::{ensure, Context, Result};
use flate2::read::GzDecoder;
use nalgebra::Vector3;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    fs,
    io::{BufRead, BufReader},
    path::Path,
};

fn quantiles(mut values: Vec<f64>) -> Value {
    values.sort_by(f64::total_cmp);
    let n = values.len();
    json!({"median":(values[(n-1)/2]+values[n/2])/2., "p95":values[(95*n).div_ceil(100)-1]})
}

pub fn clock_geometry(dir: &Path) -> Result<Value> {
    let manifest: Value = serde_json::from_str(include_str!("../../docs/cors-clock-sources.json"))?;
    let read = |name: &str| -> Result<Vec<u8>> {
        let bytes = fs::read(dir.join(name))?;
        ensure!(
            manifest[name]["sha256"] == format!("{:x}", Sha256::digest(&bytes)),
            "changed product {name}"
        );
        Ok(bytes)
    };
    let mut stations = Vec::new();
    for name in manifest
        .as_object()
        .unwrap()
        .keys()
        .filter(|s| s.ends_with(".coord.txt"))
    {
        let file = String::from_utf8(read(name)?)?;
        // First published ITRF2020 ARP block. Static planning geometry only.
        let xyz = |key: &str| -> Result<f64> {
            let token = file
                .lines()
                .find_map(|s| s.strip_prefix(key))
                .and_then(|s| s.split_whitespace().next())
                .context("missing station coordinate")?;
            Ok(token.parse()?)
        };
        let p = Vector3::new(xyz("|     X =")?, xyz("|     Y =")?, xyz("|     Z =")?);
        ensure!((6.3e6..6.5e6).contains(&p.norm()), "unexpected ARP");
        stations.push((name[..4].to_owned(), p));
    }
    ensure!(stations.len() == 13, "incomplete network");
    let mut free = Vec::new();
    let mut constrained = Vec::new();
    let mut leakage = Vec::new();
    let mut max_clean_error = 0_f64;
    let mut rows = 0;
    let mut invalid = 0;
    let mut sparse = 0;
    let mut epochs = 0;
    for day in 13..=17 {
        let data = read(&format!("IGS0OPSRAP_20250{day}0000_01D_15M_ORB.SP3.gz"))?;
        let mut stamp = None;
        let mut count = 0;
        for line in BufReader::new(GzDecoder::new(data.as_slice())).lines() {
            let row = line?;
            if row.starts_with("* ") {
                let fields: Vec<_> = row.split_whitespace().collect();
                ensure!(
                    fields.len() == 7
                        && fields[1] == "2025"
                        && fields[2].parse::<usize>()? == 1
                        && fields[3].parse::<usize>()? == day
                        && fields[4].parse::<usize>()? == count / 4
                        && fields[5].parse::<usize>()? == 15 * (count % 4)
                        && fields[6].parse::<f64>()? == 0.,
                    "unexpected SP3 grid"
                );
                // GPS week 2348 starts 2025-01-05, times in SP3 GPS.
                stamp = Some(
                    ((2348_u64 * 604800 + (day as u64 - 5) * 86400 + count as u64 * 900)
                        * 1_000_000_000)
                        .to_string(),
                );
                count += 1;
            }
            if !row.starts_with("PG") {
                continue;
            }
            rows += 1;
            let satellite = row[1..4].to_owned();
            let coord =
                |i: usize| -> Result<f64> { Ok(row[i..i + 14].trim().parse::<f64>()? * 1000.) };
            let sat = Vector3::new(coord(4)?, coord(18)?, coord(32)?);
            if !(2e7..3e7).contains(&sat.norm()) {
                invalid += 1;
                continue;
            }
            let links: Vec<_> = stations
                .iter()
                .filter_map(|(station, p)| {
                    let ray = sat - p;
                    let los = ray.normalize();
                    if los.dot(&p.normalize()) < 10_f64.to_radians().sin() {
                        return None;
                    }
                    let projection = los.dot(&sat.normalize());
                    let residual_m = (ray + sat.normalize() * 0.100).norm() - ray.norm() - 0.040;
                    Some(Link {
                        station: station.clone(),
                        beam: "common".into(),
                        projection,
                        residual_m,
                        sigma_m: 0.001,
                    })
                })
                .collect();
            if links.len() < 4 {
                sparse += 1;
                continue;
            }
            let mut epoch = Epoch {
                satellite,
                epoch_gps_ns: stamp.clone().context("position before timestamp")?,
                links,
                radial: None,
            };
            let blind = fit(&epoch)?;
            free.push(blind.beams[0].clock_sigma_m);
            epoch.radial = Some(RadialObservation {
                source_id: "synthetic-radius".into(),
                satellite: epoch.satellite.clone(),
                epoch_gps_ns: epoch.epoch_gps_ns.clone(),
                correction_m: 0.100,
                sigma_m: 0.010,
            });
            let aided = fit(&epoch)?;
            constrained.push(aided.beams[0].clock_sigma_m);
            max_clean_error = max_clean_error.max((aided.beams[0].clock_m - 0.040).abs());
            epoch.radial.as_mut().unwrap().correction_m += 0.010;
            let biased = fit(&epoch)?;
            leakage.push((biased.beams[0].clock_m - aided.beams[0].clock_m).abs());
        }
        ensure!(count == 96, "missing SP3 epochs");
        epochs += count;
    }
    ensure!(
        !free.is_empty() && free.len() + invalid + sparse == rows,
        "incomplete accounting"
    );
    Ok(
        json!({"source":"IGS rapid 2025-01-13..17 and 13 NOAA CORS ARPs",
        "manifest":"docs/cors-clock-sources.json", "synthetic_residuals":true,
        "gps_epochs":epochs,"gps_rows":rows,"invalid_positions":invalid,"fewer_than_four_links":sparse,
        "solved":free.len(),"elevation_mask_geocentric_deg":10,"link_sigma_m":0.001,
        "injected_radial_m":0.100,"injected_clock_m":0.040,"external_sigma_m":0.010,
        "formal_clock_sigma_without_radius_m":quantiles(free),
        "formal_clock_sigma_with_radius_m":quantiles(constrained),
        "clock_change_from_10mm_radius_bias_m":quantiles(leakage),
        "max_noiseless_aided_clock_error_m":max_clean_error,"field_accuracy_verified":false}),
    )
}
