use leosop::code5::pn15::descramble_frozen_word;
use leosop::receiver::frontend::{decode_h1, decode_mcs5_word};
use leosop::receiver::pss::read_ci16;
mod common;

#[test]
#[ignore = "requires external recording under LEOSOP_IQ_ROOT"]
fn real_ut_capture_full_mcs5_payload() {
    let path = &common::recording("ut_250msps/Starlink_Downlink_IQ_250MSps.bin");
    let iq = read_ci16(path, 500_000).unwrap();
    let h1 = decode_h1(
        &iq,
        240_000.132_751_980_19,
        1.000_014_541_965_773_6,
        -171_761.332_675_490_76,
    )
    .unwrap();
    let mut bytes = Vec::new();
    for word in 0..h1.header.quantity as usize {
        let start = 228 + word * 2048;
        let bits = decode_mcs5_word(&h1.normalized, start).unwrap();
        let block = descramble_frozen_word(&bits[..1024]);
        bytes.extend_from_slice(&block);
    }
    let dir_len = u16::from_le_bytes([bytes[0], bytes[1]]) as usize;
    println!(
        "bytes={} dir_len={} first={:02X?}",
        bytes.len(),
        dir_len,
        &bytes[..24.min(bytes.len())]
    );
    assert!(dir_len >= 4 && dir_len <= bytes.len());
    assert!(leosop::code5::directory_crc_ok(&bytes[..dir_len]));
    for length in [135usize, 156, 163] {
        if dir_len + length <= bytes.len() {
            if let Ok(message) = leosop::code5::parse_message(&bytes[dir_len..dir_len + length]) {
                println!(
                    "message len={} sat={} ecef={:?}",
                    length, message.satellite_id, message.ecef_m
                );
                assert_eq!(message.satellite_id, 31848);
                return;
            }
        }
    }
    panic!("no state message found");
}
