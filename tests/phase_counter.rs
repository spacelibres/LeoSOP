use leosop::pnt::phase_counter::{track_phase, PhaseCounterOptions};
use leosop::pnt::{generate_observations, generate_scene, SingleReceiverOptions};

#[test]
fn phase_counter_carries_cycles_at_one_millimetre() {
    let opts = SingleReceiverOptions {
        n_satellites: 8,
        n_epochs: 80,
        seed: 42,
        ..Default::default()
    };
    let scene = generate_scene(&opts).unwrap();
    let obs = generate_observations(&scene, &opts).unwrap();
    let r = track_phase(&scene, &obs, &PhaseCounterOptions::default()).unwrap();
    println!(
        "counter max error {:.6} m over {} samples",
        r.max_error_m, r.samples
    );
    assert!(r.max_error_m < 0.005, "counter error {}", r.max_error_m);
}
