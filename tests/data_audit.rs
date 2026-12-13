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
