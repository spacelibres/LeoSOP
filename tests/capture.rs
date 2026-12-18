#![cfg(feature = "native")]
mod common;
use serde_json::Value;
use std::process::Command;

#[test]
fn empty_recording_retains_failures() {
    let path = tempfile::NamedTempFile::new().unwrap();
    let r = Command::new(env!("CARGO_BIN_EXE_leosop"))
        .arg("capture-iq")
        .arg(path.path())
        .args(["--profile", "ut", "--frames", "2"])
        .output()
        .unwrap();
    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
    let x: Value = serde_json::from_slice(&r.stdout).unwrap();
    assert_eq!(x["accepted"], 0);
    assert_eq!(x["attempts"].as_array().unwrap().len(), 2);
    assert!(x["attempts"][1]["rejected"]
        .as_str()
        .unwrap()
        .contains("outside"));
}

#[test]
#[ignore = "requires both external recordings under LEOSOP_IQ_ROOT"]
fn real_capture_reports() {
    for (profile, file, sat, count) in [
        (
            "legacy",
            "legacy_wideband/Starlink_Downlink_IQ.npy",
            2472,
            17,
        ),
        (
            "ut",
            "ut_250msps/Starlink_Downlink_IQ_250MSps.bin",
            31848,
            9,
        ),
    ] {
        let path = common::recording(file);
        let r = Command::new(env!("CARGO_BIN_EXE_leosop"))
            .arg("capture-iq")
            .arg(path)
            .args(["--profile", profile, "--scan", "--search-radius", "4"])
            .output()
            .unwrap();
        assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
        let x: Value = serde_json::from_slice(&r.stdout).unwrap();
        let rows = x["attempts"].as_array().unwrap();
        assert!(rows.len() > count);
        assert!(x.get("position_ecef_m").is_none());
        assert_eq!(x["accepted"], count);
        assert_eq!(
            rows.iter()
                .filter(|row| row.get("rejected").is_some())
                .count(),
            rows.len() - count
        );
        for row in rows.iter().filter(|v| v.get("state").is_some()) {
            assert_eq!(row["state"]["satellite_id"], sat);
            assert!(row["pss_score"].as_f64().unwrap() >= 0.55);
            assert!(row["pss_phase_rad"].as_f64().unwrap().abs() <= std::f64::consts::PI);
            assert!(row.get("pseudorange_m").is_none());
        }
    }
}
