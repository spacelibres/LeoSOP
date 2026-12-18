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

/// The estimator must not rely on a truth-derived start: with no added
/// position error the only initial value is the pseudorange cold start.
#[test]
fn single_receiver_converges_from_pseudorange_cold_start() {
    for seed in 42..46u64 {
        let opts = SingleReceiverOptions {
            n_satellites: 8,
            n_epochs: 80,
            seed,
            initial_position_error_m: 0.0,
            ..Default::default()
        };
        let r = run_single_receiver_pipeline(&opts).unwrap();
        assert!(r.converged, "seed {seed} did not converge");
        assert!(
            r.error_3d_m < 0.05,
            "seed {seed} 3D error {:.4} m",
            r.error_3d_m
        );
    }
}

#[test]
fn single_receiver_tolerates_large_initial_error_around_cold_start() {
    let opts = SingleReceiverOptions {
        n_satellites: 8,
        n_epochs: 80,
        seed: 42,
        initial_position_error_m: 300_000.0,
        ..Default::default()
    };
    let r = run_single_receiver_pipeline(&opts).unwrap();
    assert!(r.converged);
    assert!(r.error_3d_m < 0.05, "3D error {:.4} m", r.error_3d_m);
}
