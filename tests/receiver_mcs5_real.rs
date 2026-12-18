use leosop::code5::ldpc::LdpcCode;
use leosop::receiver::frontend::{decode_h1, decode_mcs5_word};
use leosop::receiver::pss::read_ci16;
mod common;

#[test]
#[ignore = "requires external recording under LEOSOP_IQ_ROOT"]
fn real_ut_capture_mcs5_words_decode() {
    let path = &common::recording("ut_250msps/Starlink_Downlink_IQ_250MSps.bin");
    let iq = read_ci16(path, 500_000).unwrap();
    let h1 = decode_h1(
        &iq,
        240_000.132_751_980_19,
        1.000_014_541_965_773_6,
        -171_761.332_675_490_76,
    )
    .unwrap();
    assert_eq!(h1.header.quantity, 4);
    let code = LdpcCode::mcs5();
    for word in 0..h1.header.quantity as usize {
        let start = 228 + word * 2048;
        let bits = decode_mcs5_word(&h1.normalized, start).unwrap();
        let failed = code.unsatisfied(&bits);
        assert_eq!(failed, 0);
        let bytes: Vec<String> = bits[..64]
            .chunks(8)
            .map(|chunk| chunk.iter().fold(0u8, |v, &b| (v << 1) | b).to_string())
            .collect();
        println!(
            "word {} unsatisfied={} first_bits={:?}",
            word, failed, bytes
        );
    }
}
