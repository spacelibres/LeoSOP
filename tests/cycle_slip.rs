use leosop::pnt::{run_single_receiver_pipeline, CycleSlip, SingleReceiverOptions};

#[test]
fn cycle_slip_with_loss_of_lock_keeps_centimetre_solution() {
    let opts = SingleReceiverOptions {
        n_satellites: 8,
        n_epochs: 80,
        seed: 42,
        cycle_slip: Some(CycleSlip {
            satellite: 0,
            epoch: 40,
            cycles: 7,
        }),
        ..Default::default()
    };
    let r = run_single_receiver_pipeline(&opts).unwrap();
    println!(
        "slip case: error_3d={:.6} m, error_h={:.6} m, sigma_h={:.6} m, frac={:.3}, converged={}",
        r.error_3d_m, r.error_h_m, r.sigma_h_m, r.max_ambiguity_fraction, r.converged
    );
    assert!(r.converged);
    assert!(r.error_3d_m < 0.05, "3D error {:.6}", r.error_3d_m);
}
