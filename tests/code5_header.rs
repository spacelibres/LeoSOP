use leosop::code5::header::parse_header;
use leosop::code5::load_real_frames;

#[test]
fn real_h1_h2_headers_parse() {
    let known = parse_header("3048A020 000000AD").unwrap();
    assert_eq!(known.second_header_role, 0);
    assert_eq!(known.blocks, 2);
    assert_eq!(known.entry_count, 1);
    assert_eq!(known.mcs, 5);
    assert_eq!(known.quantity, 4);
    assert!(known.crc_ok);

    let file = load_real_frames().unwrap();
    for frame in &file.frames {
        let h1 = parse_header(&frame.h1_hex).unwrap();
        assert!(h1.crc_ok, "{} H1 CRC", frame.id);
        assert_eq!(h1.second_header_role, 0, "{} H1 role", frame.id);
        assert_eq!(h1.blocks, 2, "{} H1 blocks", frame.id);
        assert_eq!(h1.entry_count, 1, "{} H1 entries", frame.id);
        assert_eq!(h1.mcs, 5, "{} H1 MCS", frame.id);
        assert_eq!(h1.quantity as u32, frame.q, "{} H1 quantity", frame.id);

        let h2 = parse_header(&frame.h2_hex).unwrap();
        assert!(h2.crc_ok, "{} H2 CRC", frame.id);
        assert_eq!(h2.second_header_role, 1, "{} H2 role", frame.id);
        assert!(h2.blocks >= 2 && h2.blocks <= 8, "{} H2 blocks", frame.id);
        assert!(
            h2.entry_count >= 1 && h2.entry_count <= 8,
            "{} H2 entries",
            frame.id
        );
    }
    println!("parsed {} H1/H2 pairs with valid CRC", file.frames.len());
}
