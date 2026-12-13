use leosop::receiver::frontend::{decode_h1, refine_anchors};
use leosop::receiver::pss::read_ci16;
use std::path::Path;

#[test]
#[ignore]
fn real_ut_capture_refines_cfo_and_scale() {
    let path = Path::new(r"D:\StarlinkBeacon\data\raw\ut_250msps\Starlink_Downlink_IQ_250MSps.bin");
    if !path.exists() {
        return;
    }
    let iq = read_ci16(path, 500_000).unwrap();
    let (scale, cfo, residual) =
        refine_anchors(&iq, 240_000.132_751_980_19, 1.0, -171_096.296_875).unwrap();
    println!(
        "refined scale={:.12} cfo={:.6} residual={:?}",
        scale, cfo, residual
    );
    assert!((scale - 1.000_014_541_965_773_6).abs() < 5e-5);
    assert!((cfo + 171_761.332_675_490_76).abs() < 1_000.0);
    let h1 = decode_h1(&iq, 240_000.132_751_980_19, scale, cfo).unwrap();
    println!(
        "H1 {:08X} {:08X} crc={}",
        h1.words[0], h1.words[1], h1.header.crc_ok
    );
    assert_eq!(h1.words[0], 0x3048A020);
    assert_eq!(h1.words[1], 0x000000AD);
}
