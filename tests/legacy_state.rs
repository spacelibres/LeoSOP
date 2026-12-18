use leosop::receiver::legacy::read_npy_complex64;
use leosop::receiver::receive_iq_480;
mod common;

#[test]
#[ignore = "requires external recording under LEOSOP_IQ_ROOT"]
fn legacy_wideband_frame0_state() {
    let path = &common::recording("legacy_wideband/Starlink_Downlink_IQ.npy");
    let iq = read_npy_complex64(path, 2_000_000).unwrap();
    let result = receive_iq_480(&iq, 639_992.0, 1.0, 45_170.388).unwrap();
    assert_eq!(result.message.satellite_id, 2472);
    assert_eq!(result.q, 6);
}
