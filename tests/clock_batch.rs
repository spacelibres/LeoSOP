#![cfg(feature = "native")]
use serde_json::Value;
use std::process::Command;

fn trial(scenario: &str, args: &[&str]) -> Value {
    let r = Command::new(env!("CARGO_BIN_EXE_leosop"))
        .args([
            "experiment",
            "--scenario",
            scenario,
            "--trials",
            "4",
            "--seed",
            "5231",
        ])
        .args(args)
        .output()
        .unwrap();
    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
    let v: Value = serde_json::from_slice(&r.stdout).unwrap();
    assert_eq!(v["solved"], 4, "{}", v["failures"]);
    v
}

#[test]
fn free_arc_offsets_remove_unknown_bias_without_scenario_hints() {
    let nominal = trial("nominal", &["--wnbls"]);
    let biased = trial("bias", &["--wnbls"]);
    for (a, b) in nominal["samples"]
        .as_array()
        .unwrap()
        .iter()
        .zip(biased["samples"].as_array().unwrap())
    {
        assert!(
            (a["error_3d_m"].as_f64().unwrap() - b["error_3d_m"].as_f64().unwrap()).abs() < 1e-6
        );
        assert_eq!(b["diagnostics"]["arcs"], 8);
        assert_eq!(b["diagnostics"]["automatic_splits"], 0);
        assert_eq!(
            b["diagnostics"]["degrees_of_freedom"],
            4 * 640 + 2 * 79 - (4 + 160 + 15)
        );
    }
    assert!(biased["statistics"]["p95_3d_m"].as_f64().unwrap() < 0.10);
}

#[test]
fn unflagged_code_and_carrier_steps_are_segmented() {
    let v = trial("jump", &["--wnbls", "--wls"]);
    for s in v["samples"].as_array().unwrap() {
        assert_eq!(s["diagnostics"]["arcs"], 10);
        assert_eq!(s["diagnostics"]["automatic_splits"], 2);
        assert!(s["error_3d_m"].as_f64().unwrap() < 0.10);
    }
}

#[test]
fn centimetre_counts_include_only_actual_hits() {
    let v = trial("drift", &["--wnbls"]);
    let hits = v["samples"]
        .as_array()
        .unwrap()
        .iter()
        .filter(|s| s["error_3d_m"].as_f64().unwrap() <= 0.01)
        .count();
    assert_eq!(v["statistics"]["within_1cm_3d"], hits);
    assert!(hits < 4);
}

#[test]
fn slope_model_removes_a_consistent_ramp_and_doppler_bias() {
    let args = ["--wnbls", "--arc-drift", "--n-epochs", "320"];
    let a = trial("nominal", &args);
    let b = trial("drift", &args);
    for (u, v) in a["samples"]
        .as_array()
        .unwrap()
        .iter()
        .zip(b["samples"].as_array().unwrap())
    {
        assert!(
            (u["error_3d_m"].as_f64().unwrap() - v["error_3d_m"].as_f64().unwrap()).abs() < 1e-5
        );
    }
    assert_eq!(b["statistics"]["drift_warnings"], 0);
}

use leosop::pnt::{
    generate_observations, generate_scene, ClockProcess, CorrectedBatch, SingleReceiverOptions,
};

fn batch() -> CorrectedBatch {
    let o = SingleReceiverOptions {
        n_epochs: 80,
        ..Default::default()
    };
    let s = generate_scene(&o).unwrap();
    let d = generate_observations(&s, &o).unwrap();
    CorrectedBatch {
        satellites: s.satellites,
        observations: d.observations,
        epoch_times_s: s.epoch_times_s,
        wavelength_m: s.wavelength_m,
        sigma: [
            o.sigma_pseudorange_m,
            o.sigma_carrier_m,
            o.sigma_doppler_m_s,
            o.sigma_doppler_rate_m_s2,
        ],
        clock: ClockProcess::default(),
        robust: true,
    }
}

#[test]
fn corrected_batch_cli_requires_no_truth_and_rejects_extra_fields() {
    let b = batch();
    let expected = b.solve().unwrap();
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("measurements.json");
    let run = |value: &Value| {
        std::fs::write(&path, serde_json::to_vec(value).unwrap()).unwrap();
        Command::new(env!("CARGO_BIN_EXE_leosop"))
            .arg("fit-batch")
            .arg(&path)
            .output()
            .unwrap()
    };
    let mut value = serde_json::to_value(b).unwrap();
    let out = run(&value);
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    let fit: Value = serde_json::from_slice(&out.stdout).unwrap();
    assert!(fit.get("error_3d_m").is_none());
    for (i, v) in expected.position_ecef_m.iter().enumerate() {
        assert!((fit["position_ecef_m"][i].as_f64().unwrap() - v).abs() < 1e-5);
    }
    value["receiver_truth_ecef"] = serde_json::json!([0, 0, 0]);
    assert!(!run(&value).status.success());
}

#[test]
fn clock_batch_honors_reported_gaps_and_rejects_invalid_inputs() {
    let mut b = batch();
    b.observations.remove(40);
    b.observations[132].loss_of_lock = true;
    b.observations.reverse();
    let r = b.solve().unwrap();
    assert_eq!(r.diagnostics.arcs, 10);
    assert_eq!(r.diagnostics.automatic_splits, 0);
    b.clock.bias_psd_m2_s = 0.;
    assert!(b.solve().is_err());
    b.clock = ClockProcess::default();
    b.sigma[0] = f64::NAN;
    assert!(b.solve().is_err());
    b.sigma[0] = 0.05;
    b.observations.push(b.observations[0].clone());
    assert!(b.solve().is_err());
}

#[test]
fn adaptive_scale_prevents_spurious_arc_splits_and_trends_warn() {
    let noisy = trial("noise", &["--wnbls"]);
    for sample in noisy["samples"].as_array().unwrap() {
        let scale = sample["diagnostics"]["sigma_scale"].as_f64().unwrap();
        assert!((2.3..3.7).contains(&scale));
        assert_eq!(sample["diagnostics"]["automatic_splits"], 0);
    }
    let drift = trial("drift", &["--wnbls"]);
    assert_eq!(drift["statistics"]["drift_warnings"], 4);
}
