use leosop::pnt::{run_single_receiver_pipeline, SingleReceiverOptions};

#[test]
fn single_receiver_reaches_centimetres_without_reference() {
    let opts = SingleReceiverOptions {
        n_satellites: 8,
        n_epochs: 80,
        seed: 42,
        ..Default::default()
    };
    let r = run_single_receiver_pipeline(&opts).unwrap();
    println!(
        "error_3d={:.6} m, error_h={:.6} m, sigma_h={:.6} m, fix={}, frac={:.3}, converged={}",
        r.error_3d_m, r.error_h_m, r.sigma_h_m, r.fix_status, r.max_ambiguity_fraction, r.converged
    );
    assert!(r.converged, "solver did not converge");
    assert!(r.error_3d_m < 0.05, "3D error {:.6} m", r.error_3d_m);
    assert!(r.sigma_h_m.is_finite() && r.sigma_h_m < 0.05);
    assert!(r.max_ambiguity_fraction < 0.30);
}
