use leosop::receiver::pss::read_ci16;
use leosop::receiver::receive_iq;
use std::path::Path;

#[test]
#[ignore]
fn real_ut_capture_full_iq_to_state() {
    let path = Path::new(r"D:\StarlinkBeacon\data\raw\ut_250msps\Starlink_Downlink_IQ_250MSps.bin");
    if !path.exists() {
        return;
    }
    let iq = read_ci16(path, 500_000).unwrap();
    let result = receive_iq(
        &iq,
        240_000.132_751_980_19,
        1.000_014_541_965_773_6,
        -171_761.332_675_490_76,
    )
    .unwrap();
    println!(
        "H1 {:08X} {:08X} H2 {:08X?} Q={} slots={} dir={} sat={} lat={:.9} lon={:.9} alt={:.3}",
        result.h1_words[0],
        result.h1_words[1],
        result.h2_words,
        result.q,
        result.slots,
        result.directory_len,
        result.message.satellite_id,
        result.lat_deg,
        result.lon_deg,
        result.alt_m
    );
    assert_eq!(result.message.satellite_id, 31848);
    assert_eq!(result.q, 4);
    assert_eq!(result.slots, 301);
}
