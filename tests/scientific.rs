use leosop::core::{C, LEO_ORBIT_RADIUS_M};
use leosop::pnt::*;

#[test]
fn failed_start_does_not_erase_better_candidate() {
    use leosop::code5::{load_real_frames, real_scene::build_scene};
    let scene = build_scene(&load_real_frames().unwrap().frames, "11.9 GHz", 32).unwrap();
    let opts = SingleReceiverOptions {
        n_satellites: 32,
        n_epochs: 14,
        ..Default::default()
    };
    let obs = generate_observations(&scene, &opts).unwrap();
    let start = cold_start_position(&scene, &obs.observations).expect("lost valid cold start");
    assert!((start - scene.receiver_truth_ecef).norm() < 1.0);
}

#[test]
fn invalid_options_are_rejected() {
    let mut o = SingleReceiverOptions::default();
    o.sigma_carrier_m = 0.;
    assert!(run_single_receiver_pipeline(&o).is_err());
    o.sigma_carrier_m = 0.002;
    o.rover_lat = 91.;
    assert!(generate_scene(&o).is_err());
    o.rover_lat = 0.;
    o.epoch_interval_s = f64::NAN;
    assert!(generate_scene(&o).is_err());
}

#[test]
fn malformed_or_rank_deficient_inputs_are_errors() {
    let o = SingleReceiverOptions {
        n_epochs: 4,
        ..Default::default()
    };
    let mut s = generate_scene(&o).unwrap();
    let obs = generate_observations(&s, &o).unwrap();
    for i in 0..4 {
        let mut bad = obs.clone();
        match i {
            0 => bad.observations.push(bad.observations[0].clone()),
            1 => bad.observations[0].carrier_phase_m = f64::NAN,
            2 => bad.observations[0].epoch = usize::MAX,
            _ => bad.observations.retain(|v| v.epoch != 0),
        }
        assert!(solve_single_receiver(&s, &bad, &o).is_err(), "bad data {i}");
    }
    for i in 1..s.satellites.len() {
        s.satellites[i] = s.satellites[0].clone();
        for p in &mut s.satellites[i] {
            p.id = i;
        }
    }
    let obs = generate_observations(&s, &o).unwrap();
    assert!(solve_single_receiver(&s, &obs, &o).is_err());
}

#[test]
fn differential_observables_match_their_time_derivatives() {
    let dt = 0.01;
    let o = SingleReceiverOptions {
        n_epochs: 3,
        epoch_interval_s: dt,
        sigma_pseudorange_m: 1e-12,
        sigma_doppler_m_s: 1e-12,
        sigma_doppler_rate_m_s2: 1e-12,
        ..Default::default()
    };
    let s = generate_scene(&o).unwrap();
    let data = generate_observations(&s, &o).unwrap();
    for (i, sat) in s.satellites.iter().enumerate() {
        let at = |k: usize| &data.observations[k * o.n_satellites + i];
        assert!(
            ((at(2).pseudorange_m - at(0).pseudorange_m) / (2. * dt) + at(1).doppler_m_s).abs()
                < 1e-4
        );
        assert!(
            ((at(2).doppler_m_s - at(0).doppler_m_s) / (2. * dt) - at(1).doppler_rate_m_s2).abs()
                < 1e-5
        );
        assert!((sat[1].position_ecef.norm() - LEO_ORBIT_RADIUS_M).abs() < 1e-6);
        assert!(
            ((sat[2].position_ecef - sat[0].position_ecef) / (2. * dt) - sat[1].velocity_ecef)
                .norm()
                < 1e-4
        );
        let clock = data.receiver_clock_bias_s
            + dt * data.receiver_clock_drift_s_s
            + 0.5 * dt * dt * data.receiver_clock_drift_rate_s_s2;
        let range = (sat[1].position_ecef - s.receiver_truth_ecef).norm();
        assert!((at(1).pseudorange_m - range - C * (clock - sat[1].clock_bias_s)).abs() < 1e-7);
    }
}

#[test]
fn truth_metadata_cannot_change_estimate() {
    let o = SingleReceiverOptions {
        n_epochs: 10,
        ..Default::default()
    };
    let mut s = generate_scene(&o).unwrap();
    let mut obs = generate_observations(&s, &o).unwrap();
    let before = solve_single_receiver(&s, &obs, &o).unwrap();
    s.receiver_truth_ecef.x += 10000.;
    obs.true_ambiguities_cycles.clear();
    obs.receiver_clock_bias_s = f64::NAN;
    let after = solve_single_receiver(&s, &obs, &o).unwrap();
    assert_eq!(before.position_ecef, after.position_ecef);
    assert_eq!(before.sigma_h_m, after.sigma_h_m);
    assert!(after.error_3d_m > 9999.);
}

#[test]
fn phase_and_pilot_cannot_pass_through_bad_sampling() {
    use leosop::pnt::{phase_counter::*, pilot::*};
    let o = SingleReceiverOptions {
        n_epochs: 3,
        ..Default::default()
    };
    let scene = generate_scene(&o).unwrap();
    let obs = generate_observations(&scene, &o).unwrap();
    let iq = PilotIqOptions {
        duration_s: 1e-6,
        ..Default::default()
    };
    assert!(extract_observations(&scene, &obs, &o, &iq).is_err());
    let counter = PhaseCounterOptions {
        sample_interval_s: 0.,
        ..Default::default()
    };
    assert!(track_phase(&scene, &obs, &counter).is_err());
}

#[test]
fn covariance_and_arc_accounting() {
    let o = SingleReceiverOptions {
        n_epochs: 10,
        ..Default::default()
    };
    let s = generate_scene(&o).unwrap();
    let mut obs = generate_observations(&s, &o).unwrap();
    obs.observations.remove(21);
    let r = solve_single_receiver(&s, &obs, &o).unwrap();
    assert_eq!(r.diagnostics.arcs, 9);
    assert_eq!(r.diagnostics.degrees_of_freedom, 4 * 79 - 24);
    let h = r.horizontal;
    assert!(
        (h.major95_m.powi(2) + h.minor95_m.powi(2) - CHI2_95_2D * r.sigma_h_m.powi(2)).abs()
            < 1e-12
    );
    let (sin, cos) = h.angle_deg.to_radians().sin_cos();
    let (e, n) = (r.error_enu_m.x, r.error_enu_m.y);
    let d2 =
        ((e * cos + n * sin) / h.major95_m).powi(2) + ((n * cos - e * sin) / h.minor95_m).powi(2);
    assert!((d2 * CHI2_95_2D - r.horizontal_nees).abs() < 1e-8);
}
