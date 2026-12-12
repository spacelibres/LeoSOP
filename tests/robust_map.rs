use leosop::pnt::{
    generate_observations, generate_scene, solve_single_receiver, SingleReceiverOptions,
};

#[test]
fn huber_map_rejects_pseudorange_outlier() {
    let opts = SingleReceiverOptions {
        n_satellites: 8,
        n_epochs: 80,
        seed: 42,
        ..Default::default()
    };
    let scene = generate_scene(&opts).unwrap();
    let mut observations = generate_observations(&scene, &opts).unwrap();
    observations.observations[0].pseudorange_m += 1000.0;
    let result = solve_single_receiver(&scene, &observations, &opts).unwrap();
    println!(
        "outlier case: error_3d={:.4} m error_h={:.4} m sigma_h={:.4} converged={}",
        result.error_3d_m, result.error_h_m, result.sigma_h_m, result.converged
    );
    assert!(result.converged);
    assert!(result.error_3d_m < 0.05, "3D error {}", result.error_3d_m);
}
