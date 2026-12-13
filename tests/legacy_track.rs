use leosop::receiver::legacy::read_npy_complex64;
use leosop::receiver::receive_iq_480;
use std::path::Path;

#[test]
#[ignore]
fn legacy_wideband_tracks_three_frames() {
    let path = Path::new(r"D:\StarlinkBeacon\data\raw\legacy_wideband\Starlink_Downlink_IQ.npy");
    if !path.exists() {
        return;
    }
    let iq = read_npy_complex64(path, 3_000_000).unwrap();
    for frame in 0..3 {
        let epoch = 639_992.0 + frame as f64 * 640_010.0;
        match receive_iq_480(&iq, epoch, 1.0, 45_170.388) {
            Ok(result) => println!(
                "frame {} H1 {:08X} {:08X} q={} sat={} lat={:.6} lon={:.6}",
                frame,
                result.h1_words[0],
                result.h1_words[1],
                result.q,
                result.message.satellite_id,
                result.lat_deg,
                result.lon_deg
            ),
            Err(error) => println!("frame {} error {}", frame, error),
        }
    }
}
