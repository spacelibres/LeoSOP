//! Single-satellite, single-epoch radial correction with one clock per beam.
//! Observations are station-clock and propagation corrected before fitting.
//! All residuals and clock equivalents are in metres, y = a*r - c_beam.
use anyhow::{ensure, Result};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, Deserialize)]
#[cfg_attr(feature = "mcp", derive(schemars::JsonSchema))]
#[serde(deny_unknown_fields)]
pub struct Link {
    pub station: String,
    pub beam: String,
    /// LOS from station to satellite dotted with outward radial unit vector.
    pub projection: f64,
    pub residual_m: f64,
    pub sigma_m: f64,
}

#[derive(Debug, Deserialize)]
#[cfg_attr(feature = "mcp", derive(schemars::JsonSchema))]
#[serde(deny_unknown_fields)]
pub struct RadialObservation {
    pub source_id: String,
    pub satellite: String,
    pub epoch_gps_ns: String,
    /// Independent observed minus nominal geocentric radius at the same epoch.
    pub correction_m: f64,
    pub sigma_m: f64,
}

#[derive(Debug, Deserialize)]
#[cfg_attr(feature = "mcp", derive(schemars::JsonSchema))]
#[serde(deny_unknown_fields)]
pub struct Epoch {
    pub satellite: String,
    /// Exact GPS nanoseconds as decimal text, common to all links.
    pub epoch_gps_ns: String,
    pub links: Vec<Link>,
    pub radial: Option<RadialObservation>,
}

#[derive(Debug, Serialize)]
pub struct BeamFit {
    pub beam: String,
    pub station_count: usize,
    pub clock_m: f64,
    pub clock_sigma_m: f64,
    pub radial_clock_covariance_m2: f64,
    pub radial_to_clock_gain: f64,
    pub radial_clock_correlation: f64,
}

#[derive(Debug, Serialize)]
pub struct JointFit {
    pub satellite: String,
    pub epoch_gps_ns: String,
    pub independent_source_id: Option<String>,
    pub radial_m: f64,
    pub radial_sigma_m: f64,
    pub link_information_per_m2: f64,
    pub independent_information_fraction: f64,
    pub beams: Vec<BeamFit>,
    pub chi_squared: f64,
    pub degrees_of_freedom: usize,
}

fn weight(sigma: f64) -> Result<f64> {
    let w = sigma.recip().powi(2);
    ensure!(
        sigma > 0. && w.is_finite() && w > 0.,
        "need positive finite uncertainty"
    );
    Ok(w)
}

struct Group<'a> {
    name: &'a str,
    rows: Vec<(&'a Link, f64)>,
    mean_a: f64,
    mean_y: f64,
    total: f64,
}

/// Profile out one nuisance clock for each beam. Never pool the projections
/// of *different* beams to manufacture apparent radial information.
pub fn fit(epoch: &Epoch) -> Result<JointFit> {
    ensure!(
        !epoch.satellite.trim().is_empty()
            && epoch.epoch_gps_ns.parse::<u64>()?.to_string() == epoch.epoch_gps_ns,
        "invalid satellite or GPS epoch"
    );
    ensure!(!epoch.links.is_empty(), "no downlink observations");
    let mut rows = BTreeMap::<&str, Vec<(&Link, f64)>>::new();
    let mut seen = BTreeSet::new();
    for row in &epoch.links {
        ensure!(
            !row.station.trim().is_empty()
                && !row.beam.trim().is_empty()
                && seen.insert((&row.station, &row.beam)),
            "invalid or repeated station/beam pair"
        );
        ensure!(
            row.projection.abs() <= 1. && row.residual_m.is_finite(),
            "invalid LOS projection or residual"
        );
        rows.entry(&row.beam)
            .or_default()
            .push((row, weight(row.sigma_m)?));
    }
    let mut groups = Vec::new();
    let mut info = 0.;
    let mut rhs = 0.;
    for (name, rows) in rows {
        // Center before accumulating moments. Identical LOS factors yield
        // exactly zero information even with unequal measurement weights.
        let base = rows[0].0;
        let total = rows.iter().map(|(_, w)| *w).sum::<f64>();
        ensure!(total.is_finite(), "beam weight overflow");
        let offset_a = rows
            .iter()
            .map(|(l, w)| w * (l.projection - base.projection))
            .sum::<f64>()
            / total;
        let offset_y = rows
            .iter()
            .map(|(l, w)| w * (l.residual_m - base.residual_m))
            .sum::<f64>()
            / total;
        for (l, w) in &rows {
            let a = (l.projection - base.projection) - offset_a;
            let y = (l.residual_m - base.residual_m) - offset_y;
            info += w * a * a;
            rhs += w * a * y;
        }
        groups.push(Group {
            name,
            mean_a: base.projection + offset_a,
            mean_y: base.residual_m + offset_y,
            total,
            rows,
        });
    }
    let (prior, observed) = if let Some(z) = &epoch.radial {
        ensure!(
            z.satellite == epoch.satellite
                && z.epoch_gps_ns == epoch.epoch_gps_ns
                && !z.source_id.trim().is_empty()
                && z.correction_m.is_finite(),
            "radial source, satellite or epoch mismatch"
        );
        (weight(z.sigma_m)?, z.correction_m)
    } else {
        (0., 0.)
    };
    let normal = info + prior;
    ensure!(
        normal > 0. && normal.is_finite(),
        "radial correction unobservable within beams without independent radius"
    );
    let radial_m = (rhs + prior * observed) / normal;
    let variance = normal.recip();
    ensure!(
        radial_m.is_finite() && variance.is_finite(),
        "unresolved radial scale"
    );
    let mut chi_squared = prior * (radial_m - observed).powi(2);
    let mut beams = Vec::new();
    for g in groups {
        let clock_m = g.mean_a * radial_m - g.mean_y;
        let covariance = g.mean_a * variance;
        let sigma = (g.total.recip() + g.mean_a * covariance).sqrt();
        let correlation = g.mean_a * variance.sqrt() / sigma;
        ensure!(
            clock_m.is_finite() && sigma.is_finite() && sigma > 0. && correlation.is_finite(),
            "unresolved clock scale"
        );
        for (l, w) in &g.rows {
            chi_squared += w * (l.projection * radial_m - clock_m - l.residual_m).powi(2);
        }
        beams.push(BeamFit {
            beam: g.name.into(),
            station_count: g.rows.len(),
            clock_m,
            clock_sigma_m: sigma,
            radial_clock_covariance_m2: covariance,
            radial_to_clock_gain: g.mean_a,
            radial_clock_correlation: correlation,
        });
    }
    ensure!(chi_squared.is_finite(), "residual overflow");
    Ok(JointFit {
        satellite: epoch.satellite.clone(),
        epoch_gps_ns: epoch.epoch_gps_ns.clone(),
        independent_source_id: epoch.radial.as_ref().map(|z| z.source_id.clone()),
        radial_m,
        radial_sigma_m: variance.sqrt(),
        link_information_per_m2: info,
        independent_information_fraction: prior / normal,
        chi_squared,
        degrees_of_freedom: epoch.links.len() + usize::from(epoch.radial.is_some())
            - beams.len()
            - 1,
        beams,
    })
}
