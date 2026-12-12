use leosop::code5::header::parse_header;
use leosop::code5::viterbi::{decode, encode};

const EXPECTED: &str = "000000111100110000110111011000011101010000001010100111101110110001100100111000111011101101011100111000000000000000000000000000000000000000000000000000000000000000000000000000000000000000111011010110001101010011010010110100100111";

fn bits_of(words: &[u32]) -> Vec<u8> {
    let mut bits = Vec::new();
    for word in words {
        for shift in (0..32).rev() {
            bits.push(((word >> shift) & 1) as u8);
        }
    }
    bits
}

#[test]
fn h1_viterbi_matches_published_encoder() {
    let bits = bits_of(&[0x3048A020, 0x000000AD]);
    let coded = encode(&bits[..32])
        .into_iter()
        .chain(encode(&bits[32..]))
        .collect::<Vec<_>>();
    let text: String = coded.iter().map(|bit| char::from(b'0' + bit)).collect();
    assert_eq!(text, EXPECTED);

    let llr: Vec<f64> = coded
        .iter()
        .map(|&bit| if bit == 0 { 3.0 } else { -3.0 })
        .collect();
    let first = decode(&llr[..114], 32);
    let second = decode(&llr[114..], 32);
    let recovered = bits_of(&[
        first.iter().fold(0u32, |v, &b| (v << 1) | b as u32),
        second.iter().fold(0u32, |v, &b| (v << 1) | b as u32),
    ]);
    let parsed = parse_header(&format!(
        "{:08X} {:08X}",
        u32::from_str_radix(
            &recovered[..32]
                .iter()
                .map(|b| char::from(b'0' + b))
                .collect::<String>(),
            2
        )
        .unwrap(),
        u32::from_str_radix(
            &recovered[32..]
                .iter()
                .map(|b| char::from(b'0' + b))
                .collect::<String>(),
            2
        )
        .unwrap()
    ))
    .unwrap();
    assert!(parsed.crc_ok);
    assert_eq!(parsed.mcs, 5);
    assert_eq!(parsed.quantity, 4);
}
