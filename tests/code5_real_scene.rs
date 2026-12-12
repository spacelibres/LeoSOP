use leosop::code5::load_real_frames;
use leosop::code5::real_scene::build_scene;
use leosop::pnt::{generate_observations, solve_single_receiver, SingleReceiverOptions};

#[test]
fn real_broadcast_states_with_synthetic_observations_close_cm_loop() {
    let file = load_real_frames().unwrap();
    let scene = build_scene(&file.frames, "11.9 GHz", 16).expect("scene");
    let opts = SingleReceiverOptions {
        rover_lat: file.frames[0].ground_lat_deg,
        rover_lon: file.frames[0].ground_lon_deg,
        rover_alt: file.frames[0].ground_alt_m,
        n_satellites: 16,
        n_epochs: scene.epoch_times_s.len(),
        seed: 42,
        initial_position_error_m: 1000.0,
        ..Default::default()
    };
    let observations = generate_observations(&scene, &opts).unwrap();
    let result = solve_single_receiver(&scene, &observations, &opts).unwrap();
    println!(
        "real-state scene: epochs={} sats={} error_3d={:.4} m error_h={:.4} m sigma_h={:.4} converged={}",
        scene.epoch_times_s.len(), scene.satellites.len(), result.error_3d_m,
        result.error_h_m, result.sigma_h_m, result.converged
    );
    assert!(result.converged);
    assert!(result.error_3d_m < 0.20, "3D error {}", result.error_3d_m);
}
