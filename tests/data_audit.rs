use leosop::pnt::data_audit::{audit_captures, readiness_summary};

#[test]
fn no_capture_is_absolute_pnt_ready() {
    let captures = audit_captures();
    assert!(captures.iter().all(|capture| !capture.absolute_pnt_ready()));
    assert!(captures
        .iter()
        .any(|capture| capture.name.contains("legacy")));
    assert!(captures
        .iter()
        .any(|capture| capture.name.contains("2025-02-23")));
    println!("{}", readiness_summary());
}

#[test]
fn metadata_without_iq_cannot_qualify_as_end_to_end_evidence() {
    let mut c = audit_captures().remove(2);
    c.same_timebase = true;
    c.satellites = 4;
    c.receiver_truth = true;
    c.simultaneous_satellites = 4;
    c.timing_metadata = true;
    assert!(!c.absolute_pnt_ready());
    c.raw_iq = true;
    assert!(!c.absolute_pnt_ready());
    c.precise_orbit_clock = true;
    assert!(!c.absolute_pnt_ready());
    c.calibrated_ranges = true;
    assert!(c.absolute_pnt_ready());
    c.simultaneous_satellites = 1;
    assert!(!c.absolute_pnt_ready());
}

#[cfg(feature = "native")]
#[test]
fn distinguishes_archived_measurements_from_eligible_fixes() {
    let p = std::process::Command::new(env!("CARGO_BIN_EXE_leosop"))
        .arg("data-audit")
        .output()
        .unwrap();
    assert!(p.status.success());
    let report = String::from_utf8(p.stdout).unwrap();
    assert!(report.contains("1009 accepted"));
    assert!(report.contains("26 multi-satellite windows"));
    assert!(report.contains("0/52 within 1 cm"));
    assert!(report.contains("no blind 3D validation"));
    assert!(report.contains("8451 unique CFO measurements"));
    assert!(report.contains("No matched precise satellite clocks"));
    assert!(report.contains("455 paired recordings"));
    assert!(report.contains("at most 3 labels per sample"));
    assert!(report.contains("No independent centimetre truth"));
}
