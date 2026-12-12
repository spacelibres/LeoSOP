use leosop::code5::viterbi::{decode, encode, CODE_BITS, INFO_BITS};

#[test]
fn convolutional_header_roundtrip() {
    let info: Vec<u8> = (0..INFO_BITS)
        .map(|i| ((i * 7 + 3) % 5 < 2) as u8)
        .collect();
    let coded = encode(&info);
    assert_eq!(coded.len(), CODE_BITS);

    let mut llr: Vec<f64> = coded
        .iter()
        .map(|&bit| if bit == 0 { 3.0 } else { -3.0 })
        .collect();
    for index in (0..llr.len()).step_by(29) {
        llr[index] = -llr[index];
    }
    let decoded = decode(&llr, INFO_BITS);
    println!("info={:?}", info);
    println!("decoded={:?}", decoded);
    assert_eq!(decoded, info);
}
