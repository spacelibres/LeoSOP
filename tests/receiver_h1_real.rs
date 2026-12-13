use leosop::receiver::frontend::{decode_h1, decode_pdu};
use leosop::receiver::pss::read_ci16;
use std::path::Path;

#[test]
#[ignore]
fn real_ut_capture_h1_h2_decodes() {
    let path = Path::new(r"D:\StarlinkBeacon\data\raw\ut_250msps\Starlink_Downlink_IQ_250MSps.bin");
    if !path.exists() {
        return;
    }
    let iq = read_ci16(path, 500_000).unwrap();
    let h1 = decode_h1(
        &iq,
        240_000.132_751_980_19,
        1.000_014_541_965_773_6,
        -171_761.332_675_490_76,
    )
    .unwrap();
    println!(
        "H1 words {:08X} {:08X} crc={} mcs={} q={}",
        h1.words[0], h1.words[1], h1.header.crc_ok, h1.header.mcs, h1.header.quantity
    );
    assert!(h1.header.crc_ok);
    assert_eq!(h1.words[0], 0x3048A020);
    assert_eq!(h1.words[1], 0x000000AD);

    let start = 228 + 2048 * h1.header.quantity as usize;
    let h2 = decode_pdu(&h1.normalized, start, "h2").unwrap();
    println!(
        "H2 start={} words {:08X?} crc={} blocks={} entries={}",
        h2.start, h2.words, h2.header.crc_ok, h2.header.blocks, h2.header.entry_count
    );
    assert!(h2.header.crc_ok);
    assert_eq!(h2.header.second_header_role, 1);
    assert_eq!(h2.words[0], 0x342A9C80);
}
