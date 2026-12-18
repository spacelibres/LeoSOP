#![cfg(feature = "native")]
use serde_json::Value;
use std::process::Command;

#[test]
fn orbit_check_collapses_repeated_states_but_refuses_conflicts() {
    let mut rows = Vec::new();
    for ns in [0, 100_000_000, 100_000_000, 200_000_000] {
        rows.push(serde_json::json!({"state":{
            "message_type":0,"tail_zero_bits":0,"satellite_id":7,
            "gps_second":100,"gps_nano":ns,
            "ecef_m":[6900000., ns as f64 * 7e-6, 0.],"velocity_mps":[0.,7000.,0.]
        }}));
    }
    let mut data = serde_json::json!({"attempts":rows});
    let check = |value: &Value| {
        leosop::pnt::session::check_orbit(Some(&serde_json::to_vec(value).unwrap()))
    };
    let report = serde_json::to_value(check(&data).unwrap()).unwrap();
    assert_eq!(report[0]["tested"], 1);
    assert_eq!(report[0]["repeated_states"], 1);
    data["attempts"][2]["state"]["velocity_mps"][0] = 1.into();
    assert!(check(&data).is_err());
}

#[test]
fn corrected_session_rejects_unusable_input_before_positioning() {
    let tmp = tempfile::tempdir().unwrap();
    let observations = tmp.path().join("session.json");
    let products = tmp.path().join("products.json");
    std::fs::write(&observations,r#"{"receiver_id":"station","timebase":"pps","origin_gps_s":1400000000,"epoch_ns":[0,100000000],"kind":"recorded","carrier_hz":11700000000,"tracks":[],"sigma":[0.05,0.002,0.01,0.01],"clock":{"bias_psd_m2_s":1e-6,"drift_psd_m2_s3":2.5e-7},"robust":true}"#).unwrap();
    std::fs::write(
        &products,
        r#"{"source":"test","origin_gps_s":1400000000,"tracks":[]}"#,
    )
    .unwrap();
    let r = Command::new(env!("CARGO_BIN_EXE_leosop"))
        .arg("solve-session")
        .arg(&observations)
        .arg(&products)
        .output()
        .unwrap();
    assert!(!r.status.success());
    assert!(r.stdout.is_empty());
    assert!(
        String::from_utf8_lossy(&r.stderr).contains("satellites"),
        "{}",
        String::from_utf8_lossy(&r.stderr)
    );
}

#[test]
fn leave_one_out_on_two_real_broadcast_tracks() {
    let r = Command::new(env!("CARGO_BIN_EXE_leosop"))
        .arg("check-orbit")
        .output()
        .unwrap();
    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
    let checks: Vec<Value> = serde_json::from_slice(&r.stdout).unwrap();
    assert_eq!(checks.len(), 2);
    let mut n = 0;
    for check in checks {
        n += check["tested"].as_u64().unwrap();
        let rms = check["rms_3d_m"].as_f64().unwrap();
        assert!(rms.is_finite() && rms > 0.);
        assert!(check["max_3d_m"].as_f64().unwrap() < 0.5);
    }
    assert_eq!(n, 27);
}
