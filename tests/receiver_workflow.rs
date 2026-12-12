use leosop::receiver::receive_all_real_frames;

#[test]
fn receiver_workflow_replays_all_31_real_frames() {
    let frames = receive_all_real_frames().unwrap();
    assert_eq!(frames.len(), 31);
    assert!(frames.iter().all(|f| f.stages.len() == 7));
    assert!(frames.iter().all(|f| f.stages.iter().all(|s| s.ok)));
    let q: u32 = frames.iter().map(|f| f.q).sum();
    println!(
        "received {} frames, {} codewords, first={} last={}",
        frames.len(),
        q,
        frames[0].frame_id,
        frames.last().unwrap().frame_id
    );
    assert_eq!(q, 110);
}
