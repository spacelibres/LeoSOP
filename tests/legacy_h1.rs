use leosop::receiver::frontend::decode_h1_with_ratio;
use leosop::receiver::legacy::read_npy_complex64;
use leosop::receiver::pss::{acquire_pss_480, estimate_pss_cfo_480};
mod common;

#[test]
#[ignore = "requires external recording under LEOSOP_IQ_ROOT"]
fn legacy_wideband_first_frame() {
    let path = &common::recording("legacy_wideband/Starlink_Downlink_IQ.npy");
    let iq = read_npy_complex64(path, 2_000_000).unwrap();
    println!("samples {}", iq.len());
    let coarse = acquire_pss_480(&iq, 630_000.0, 650_000.0, 1.0, 0.0).unwrap();
    let cfo = estimate_pss_cfo_480(&iq, coarse.0).unwrap();
    let fine = acquire_pss_480(&iq, coarse.0 - 100.0, coarse.0 + 100.0, 0.5, cfo).unwrap();
    println!("coarse {:?} cfo {} fine {:?}", coarse, cfo, fine);
    let h1 = decode_h1_with_ratio(&iq, fine.0, 1.0, cfo, 1.0).unwrap();
    assert!(h1.header.crc_ok);
    assert_eq!(h1.words[0], 0x3048A060);
    assert_eq!(h1.header.quantity, 6);
}
