use leosop::code5::ldpc::{LdpcCode, N};

#[test]
fn mcs5_qc_ldpc_encodes_and_decodes() {
    let code = LdpcCode::mcs5();
    assert_eq!(code.checks.len(), 1024);
    assert_eq!(code.edge_count(), 6144);

    let info: Vec<u8> = (0..N / 2)
        .map(|index| (((index * 37 + 11) >> 3) & 1) as u8)
        .collect();
    let codeword = code.encode(&info).expect("parity block is singular");
    assert_eq!(code.unsatisfied(&codeword), 0);

    let mut llr: Vec<f64> = codeword
        .iter()
        .map(|&bit| if bit == 0 { 4.0 } else { -4.0 })
        .collect();
    for index in (0..N).step_by(97) {
        llr[index] = -llr[index];
    }
    let decoded = code.decode_min_sum(&llr, 40, 0.8);
    let errors = decoded
        .iter()
        .zip(codeword.iter())
        .filter(|(a, b)| a != b)
        .count();
    println!(
        "ldpc unsatisfied={} errors={}",
        code.unsatisfied(&decoded),
        errors
    );
    assert_eq!(code.unsatisfied(&decoded), 0);
    assert_eq!(errors, 0);
}
