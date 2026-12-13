use leosop::receiver::legacy::{read_npy_complex64, track_legacy_adaptive};
use std::path::Path;

#[test]
#[ignore]
fn legacy_adaptive_state_consistency() {
    let path = Path::new(r"D:\StarlinkBeacon\data\raw\legacy_wideband\Starlink_Downlink_IQ.npy");
    if !path.exists() {
        return;
    }
    let iq = read_npy_complex64(path, 11_520_180).unwrap();
    let report = track_legacy_adaptive(&iq, 639_992.0, 45_170.388, 17).unwrap();
    let mut max_residual = 0.0f64;
    for pair in report.frames.windows(2) {
        let a = &pair[0].state;
        let b = &pair[1].state;
        let dt = (b.message.gps_second as f64 - a.message.gps_second as f64)
            + (b.message.gps_nano as f64 - a.message.gps_nano as f64) * 1e-9;
        for axis in 0..3 {
            let dr = b.message.ecef_m[axis] - a.message.ecef_m[axis];
            let v =
                0.5 * (a.message.velocity_mps[axis] as f64 + b.message.velocity_mps[axis] as f64);
            max_residual = max_residual.max((dr - v * dt).abs());
        }
    }
    println!(
        "frames={} period={:.3} max_pos_velocity_residual={:.6} m",
        report.frames.len(),
        report.period_480,
        max_residual
    );
    assert_eq!(report.frames.len(), 17);
    assert!(max_residual < 0.05);
}
