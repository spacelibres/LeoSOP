use leosop::core::KU_WAVELENGTH_M;
use leosop::pnt::pilot::{extract_observations, PilotIqOptions};
use leosop::pnt::{generate_observations, generate_scene, SingleReceiverOptions};

fn wrap_m(mut value: f64) -> f64 {
    while value > KU_WAVELENGTH_M / 2.0 {
        value -= KU_WAVELENGTH_M;
    }
    while value < -KU_WAVELENGTH_M / 2.0 {
        value += KU_WAVELENGTH_M;
    }
    value
}

#[test]
fn pilot_iq_extracts_carrier_phase_and_doppler() {
    let opts = SingleReceiverOptions {
        n_satellites: 8,
        n_epochs: 20,
        seed: 42,
        ..Default::default()
    };
    let scene = generate_scene(&opts).unwrap();
    let obs = generate_observations(&scene, &opts).unwrap();
    let ext = extract_observations(&scene, &obs, &opts, &PilotIqOptions::default()).unwrap();
    let mut max_phase = 0.0f64;
    let mut max_doppler = 0.0f64;
    for (truth, got) in obs.observations.iter().zip(ext.observations.iter()) {
        max_phase = max_phase.max(wrap_m(got.carrier_phase_m - truth.carrier_phase_m).abs());
        max_doppler = max_doppler.max((got.doppler_m_s - truth.doppler_m_s).abs());
    }
    println!(
        "pilot phase max {:.6} m, doppler max {:.3} m/s",
        max_phase, max_doppler
    );
    assert!(max_phase < 0.005, "phase error {max_phase}");
    assert!(max_doppler < 5.0, "doppler error {max_doppler}");
}
