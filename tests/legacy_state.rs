use leosop::receiver::legacy::read_npy_complex64;
use leosop::receiver::receive_iq_480;
use std::path::Path;

#[test]
#[ignore]
fn legacy_wideband_frame0_state() {
    let path = Path::new(r"D:\StarlinkBeacon\data\raw\legacy_wideband\Starlink_Downlink_IQ.npy");
    if !path.exists() {
        return;
    }
    let iq = read_npy_complex64(path, 2_000_000).unwrap();
    match receive_iq_480(&iq, 639_992.0, 1.0, 45_170.388) {
        Ok(result) => println!(
            "H1 {:08X} {:08X} q={} sat={} lat={} lon={} alt={}",
            result.h1_words[0],
            result.h1_words[1],
            result.q,
            result.message.satellite_id,
            result.lat_deg,
            result.lon_deg,
            result.alt_m
        ),
        Err(error) => println!("legacy state error: {error}"),
    }
}
