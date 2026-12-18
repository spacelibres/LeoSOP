use leosop::receiver::legacy::{read_npy_complex64, track_legacy_frames};
mod common;

#[test]
#[ignore = "requires external recording under LEOSOP_IQ_ROOT"]
fn legacy_wideband_tracks_all_frames() {
    let path = &common::recording("legacy_wideband/Starlink_Downlink_IQ.npy");
    let iq = read_npy_complex64(path, 11_520_180).unwrap();
    let frames = track_legacy_frames(&iq, 639_992.0, 640_010.0, 17, 45_170.388).unwrap();
    for (index, frame) in frames.iter().enumerate() {
        println!(
            "frame {:02} H1 {:08X} {:08X} q={} sat={} alt={:.1}",
            index,
            frame.h1_words[0],
            frame.h1_words[1],
            frame.q,
            frame.message.satellite_id,
            frame.alt_m
        );
    }
    assert_eq!(frames.len(), 17);
    assert!(frames
        .iter()
        .all(|frame| frame.message.satellite_id == 2472));
    let first = frames[0].h1_words;
    let last = frames.last().unwrap().h1_words;
    println!("first {:08X?} last {:08X?}", first, last);
}
