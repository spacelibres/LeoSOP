use leosop::receiver::pss::{acquire_pss_250, pss_reference_480, read_ci16};
mod common;

#[test]
fn pss_template_length_is_2112() {
    assert_eq!(pss_reference_480().len(), 2112);
}

#[test]
#[ignore = "requires external recording under LEOSOP_IQ_ROOT"]
fn real_ut_capture_pss_acquires_at_known_epoch() {
    let path = &common::recording("ut_250msps/Starlink_Downlink_IQ_250MSps.bin");
    let iq = read_ci16(path, 140_000).unwrap();
    let result = acquire_pss_250(&iq, 238_000.0, 242_000.0, 1.0, -171_096.296_875);
    println!("pss acquisition {:?}", result);
    let (epoch, score) = result.expect("no PSS correlation");
    assert!(score > 0.80, "score {score}");
    assert!(
        (epoch - 240_000.132_751_980_19).abs() < 8.0,
        "epoch {epoch}"
    );
}
