//! Synthetic two-station timing and local register checks. No multi-source
//! fusion. One broadcast state defines one static geometry experiment.
use super::Record;
use crate::{
    carrier_phase::origin::*,
    core::{
        coordinates::{enu_rotation, geodetic_to_ecef},
        C,
    },
};
use anyhow::Result;
use nalgebra::Vector3;
use serde::Serialize;

#[derive(Serialize)]
pub struct Pair {
    pub synthetic: bool,
    pub baseline_m: f64,
    pub skew_ns: f64,
    pub turns: i32,
    pub true_delta_m: f64,
    pub observed_tdoa_ns: f64,
    pub time_error_mm: f64,
    pub wavelength_mm: f64,
    pub phase_error_mm: f64,
    pub reset_ok: [bool; 2],
    pub absolute_integer_origin_verified: bool,
}

fn reset(station: &str, channel: usize, meta: &Record, rate: f64, bias: i32) -> Result<bool> {
    let start = u64::from(meta.gps_second) * 1_000_000_000 + u64::from(meta.gps_nano);
    let epoch = (start + 10_000_000).to_string();
    let key = Channel {
        satellite: meta.satellite.to_string(),
        beam: format!("sim-{channel}"),
        main_arc: "sim-main".into(),
        witness_arc: "sim-witness".into(),
    };
    let command = Command {
        channel: key.clone(),
        issued_gps_ns: (start - 1).to_string(),
        edge_gps_ns: start.to_string(),
        main_preset_turns: 1,
        witness_preset_turns: 0,
    };
    let samples = (0..=10)
        .map(|i| {
            let predicted = rate * i as f64 / 1000.;
            let full = predicted.round() as i64 + i64::from(bias);
            let phase = predicted - predicted.round();
            Latch {
                gps_ns: (start + i * 1_000_000).to_string(),
                main_locked: true,
                witness_locked: true,
                main_turns: 1 + full,
                witness_turns: full,
                main_fraction: phase,
                witness_fraction: phase,
                predicted_change_cycles: predicted,
                max_error_cycles: 0.02,
            }
        })
        .collect();
    let id = |s: &str| format!("sim-{station}-{s}");
    let record = OriginRecord {
        station: station.into(),
        controller_id: id("controller"),
        recorder_id: id("logger"),
        receiver_id: id("main"),
        witness_id: id("witness"),
        timebase_id: id("time"),
        predictor_id: id("predictor"),
        epoch_gps_ns: epoch.clone(),
        cadence_ns: 1_000_000,
        commands: vec![command],
        logs: vec![ChannelLog {
            channel: key.clone(),
            samples,
        }],
    };
    let evidence = OriginEvidence {
        station: station.into(),
        epoch_gps_ns: epoch,
        targets: vec![key],
        reference: None,
        record,
    };
    Ok(check_origin(&evidence, 1, false)?.local_reset_consistent)
}

pub(super) fn simulate(
    meta: &Record,
    channel: usize,
    rf_mhz: f64,
    anchor: [f64; 2],
    baseline_m: f64,
    skew_ns: f64,
    turns: i32,
) -> Result<Pair> {
    let [lat, lon] = anchor;
    let a = geodetic_to_ecef(lat, lon, 0.);
    let b = a + enu_rotation(lat, lon).transpose() * Vector3::new(baseline_m, 0., 0.);
    let sat = Vector3::from(meta.xyz);
    let vel = Vector3::from(meta.velocity.map(f64::from));
    let d = (sat - b).norm() - (sat - a).norm();
    let lambda = C / (rf_mhz * 1e6);
    let t = d / C + skew_ns * 1e-9;
    // Evaluate the proven error identity without subtracting nearly equal ranges.
    let clock_error_m = skew_ns * 1e-9 * C;
    let rate = |site: Vector3<f64>| (sat - site).normalize().dot(&vel) / lambda;
    let reset_ok = [
        reset("A", channel, meta, rate(a), 0)?,
        reset("B", channel, meta, rate(b), turns)?,
    ];
    Ok(Pair {
        synthetic: true,
        baseline_m,
        skew_ns,
        turns,
        true_delta_m: d,
        observed_tdoa_ns: t * 1e9,
        time_error_mm: 1000. * clock_error_m,
        wavelength_mm: 1000. * lambda,
        phase_error_mm: 1000. * (clock_error_m + f64::from(turns) * lambda),
        reset_ok,
        absolute_integer_origin_verified: false,
    })
}
