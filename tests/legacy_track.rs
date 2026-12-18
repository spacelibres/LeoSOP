use leosop::receiver::legacy::read_npy_complex64;
use leosop::receiver::receive_iq_480;
mod common;

#[test]
#[ignore = "requires external recording under LEOSOP_IQ_ROOT"]
fn legacy_wideband_tracks_three_frames() {
    let path = &common::recording("legacy_wideband/Starlink_Downlink_IQ.npy");
    let iq = read_npy_complex64(path, 3_000_000).unwrap();
    for frame in 0..3 {
        let epoch = 639_992.0 + frame as f64 * 640_010.0;
        let result = receive_iq_480(&iq, epoch, 1.0, 45_170.388).unwrap();
        assert_eq!(result.message.satellite_id, 2472);
        assert_eq!(
            result.h1_words[0],
            [0x3048A060, 0x3048A0A0, 0x3048A0C0][frame]
        );
    }
}
