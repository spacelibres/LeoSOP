use leosop::receiver::legacy::{read_npy_complex64, track_legacy_adaptive};
use std::path::Path;

#[test]
#[ignore]
fn legacy_adaptive_tracking() {
    let path = Path::new(r"D:\StarlinkBeacon\data\raw\legacy_wideband\Starlink_Downlink_IQ.npy");
    if !path.exists() {
        return;
    }
    let iq = read_npy_complex64(path, 11_520_180).unwrap();
    let report = track_legacy_adaptive(&iq, 639_992.0, 45_170.388, 17).unwrap();
    for frame in &report.frames {
        println!(
            "frame {:02} epoch {:.3} score {:.4} cfo {:.2} H1 {:08X} {:08X} sat={}",
            frame.frame,
            frame.epoch_480,
            frame.pss_score,
            frame.cfo_hz,
            frame.state.h1_words[0],
            frame.state.h1_words[1],
            frame.state.message.satellite_id
        );
    }
    println!(
        "period {:.6} failures {:?}",
        report.period_480, report.failures
    );
    assert_eq!(report.frames.len(), 17);
    assert!(report.failures.is_empty());
}
