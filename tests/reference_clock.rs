//! Separate dense controls for the structured Rust solvers and reset gate.
use leosop::{
    carrier_phase::{
        audit_observation, audit_phase_model,
        origin::{check_origin, OriginEvidence},
        reference::rank_shared_cycles,
        CycleAnchor,
    },
    clock::radial::{fit, Epoch},
};
use nalgebra::{DMatrix, DVector, Matrix3, Vector3};

fn near(a: f64, b: f64) {
    assert!((a - b).abs() < 2e-10 * (1. + b.abs()), "{a} vs {b}");
}

#[test]
fn shared_scores_match_dense_inverse_on_2187_cases() {
    for (v, r) in [
        ([1., 1., 1.], 1.),
        ([0.25, 1., 4.], 8.),
        ([4., 0.5, 0.125], 0.0625),
    ] {
        let q = Matrix3::from_diagonal(&Vector3::from(v)) + Matrix3::repeat(r);
        let inv = q.try_inverse().unwrap();
        for a in -4..=4 {
            for b in -4..=4 {
                for c in -4..=4 {
                    let x = Vector3::new(a as f64, b as f64, c as f64) / 4.;
                    let result = rank_shared_cycles(x.as_slice(), &v, r).unwrap();
                    let score = |n: Vector3<f64>| {
                        let d = x - n;
                        d.dot(&(inv * d))
                    };
                    let (mut lo, mut hi) = (f64::INFINITY, f64::INFINITY);
                    for i in -3..=3 {
                        for j in -3..=3 {
                            for k in -3..=3 {
                                let s = score(Vector3::new(i as f64, j as f64, k as f64));
                                if s < lo {
                                    hi = lo;
                                    lo = s;
                                } else if s < hi {
                                    hi = s;
                                }
                            }
                        }
                    }
                    assert_ne!(result.best, result.second);
                    let as_vector = |v: &[i64]| Vector3::new(v[0] as f64, v[1] as f64, v[2] as f64);
                    near(lo, result.best_score);
                    near(hi, result.second_score);
                    near(lo, score(as_vector(&result.best)));
                    near(hi, score(as_vector(&result.second)));
                }
            }
        }
    }
}

#[test]
fn different_reference_is_a_change_of_datum() {
    let x = [0.03, 1.12, -2.125, 5.0];
    let v = [0.01, 0.2, 0.05, 0.02];
    let solve = |k: usize| {
        let targets: Vec<_> = (0..4).filter(|&i| i != k).collect();
        let d: Vec<_> = targets.iter().map(|&i| x[i] - x[k]).collect();
        let q: Vec<_> = targets.iter().map(|&i| v[i]).collect();
        rank_shared_cycles(&d, &q, v[k]).unwrap()
    };
    let base = solve(0);
    for k in 1..4 {
        let changed = solve(k);
        near(base.best_score, changed.best_score);
        near(base.second_score, changed.second_score);
    }
    let tie = audit_phase_model(&[0.5], &[0.125], Some(0.25), 1.001, None).unwrap();
    assert!(!tie.ratio_passed);
    assert!(rank_shared_cycles(&[0.], &[1.], 0.).is_err());
    assert!(rank_shared_cycles(&[0.], &[1.], f64::NAN).is_err());
    assert!(rank_shared_cycles(&[0.; 65], &[1.; 65], 1.).is_err());
    assert!(rank_shared_cycles(&[0.], &[], 1.).is_err());
}

fn evidence() -> OriginEvidence {
    let mut v: serde_json::Value =
        serde_json::from_str(include_str!("../docs/origin-example.json")).unwrap();
    serde_json::from_value(v["origin"].take()).unwrap()
}

#[test]
fn dual_chain_common_steps_are_vetoed_including_reference() {
    for channel in 0..2 {
        for index in 0..2 {
            for step in [-10, -1, 1, 10] {
                let mut ev = evidence();
                for sample in &mut ev.record.logs[channel].samples[index..] {
                    sample.main_turns += step;
                    sample.witness_turns += step;
                }
                let out = audit_observation(
                    &[2.0625],
                    &[0.125],
                    Some(0.25),
                    3.,
                    Some(&[CycleAnchor {
                        center_cycles: 2.,
                        max_error_cycles: 0.1,
                    }]),
                    Some(&ev),
                )
                .unwrap();
                assert!(out.ratio_passed && out.anchored_candidate.is_none());
                let report = out.local_reset.unwrap();
                assert_eq!(report.channels[channel].first_failed_index, Some(index));
                assert!(!report.local_reset_consistent);
            }
        }
    }
    let out =
        audit_observation(&[2.0625], &[0.125], Some(0.25), 3., None, Some(&evidence())).unwrap();
    assert!(out.local_reset.unwrap().local_reset_consistent);
    assert!(out.anchored_candidate.is_none() && !out.absolute_integer_origin_verified);
}

#[test]
fn missing_wrong_or_aliased_counter_evidence_fails_closed() {
    let invalid = |ev: OriginEvidence| assert!(check_origin(&ev, 1, true).is_err());
    let mut ev = evidence();
    ev.record.logs.pop();
    invalid(ev);
    let mut ev = evidence();
    ev.record.recorder_id.clone_from(&ev.record.controller_id);
    invalid(ev);
    let mut ev = evidence();
    ev.record.commands[0].issued_gps_ns = ev.record.commands[0].edge_gps_ns.clone();
    invalid(ev);
    let mut ev = evidence();
    ev.record.logs[1].samples[1].gps_ns = "1400000000010000001".into();
    invalid(ev);
    let mut ev = evidence();
    ev.targets[0].beam = "other".into();
    invalid(ev);
    let mut ev = evidence();
    ev.record.logs[0].samples[1].max_error_cycles = 0.5;
    invalid(ev);
    let mut ev = evidence();
    ev.record.logs[1].samples[1].witness_locked = false;
    assert!(!check_origin(&ev, 1, true).unwrap().local_reset_consistent);
}

fn epoch() -> Epoch {
    serde_json::from_str(include_str!("../docs/clock-example.json")).unwrap()
}

#[test]
fn two_beam_fit_matches_independent_dense_normal_and_covariance() {
    let mut e = epoch();
    e.links[1].residual_m += 0.007;
    let f = fit(&e).unwrap();
    let mut h = DMatrix::zeros(4, 3);
    let mut y = DVector::zeros(4);
    for (i, l) in e.links.iter().enumerate() {
        h[(i, 0)] = l.projection / l.sigma_m;
        h[(i, if l.beam == "A" { 1 } else { 2 })] = -1. / l.sigma_m;
        y[i] = l.residual_m / l.sigma_m;
    }
    let r = e.radial.as_ref().unwrap();
    h[(3, 0)] = 1. / r.sigma_m;
    y[3] = r.correction_m / r.sigma_m;
    let cov = (h.transpose() * &h).try_inverse().unwrap();
    let x = &cov * h.transpose() * &y;
    near(f.radial_m, x[0]);
    near(f.radial_sigma_m.powi(2), cov[(0, 0)]);
    near(f.chi_squared, (&h * &x - y).norm_squared());
    assert_eq!(f.degrees_of_freedom, 1);
    for (k, b) in f.beams.iter().enumerate() {
        near(b.clock_m, x[k + 1]);
        near(b.clock_sigma_m.powi(2), cov[(k + 1, k + 1)]);
        near(b.radial_clock_covariance_m2, cov[(0, k + 1)]);
    }
    e.radial.as_mut().unwrap().correction_m += 0.01;
    let biased = fit(&e).unwrap();
    for (a, b) in f.beams.iter().zip(biased.beams) {
        near(
            b.clock_m - a.clock_m,
            0.01 * f.independent_information_fraction * a.radial_to_clock_gain,
        );
    }
}

#[test]
fn no_information_from_geometry_between_free_beams() {
    let mut e = epoch();
    e.radial = None;
    let f = fit(&e).unwrap();
    near(f.radial_m, 0.10);
    near(f.beams[0].clock_m, 0.04);
    near(f.beams[1].clock_m, -0.02);
    e.links[1].projection = e.links[0].projection;
    assert!(fit(&e).is_err());
    e.links.remove(1);
    assert!(fit(&e).is_err());
    e.radial = epoch().radial;
    let f = fit(&e).unwrap();
    near(f.independent_information_fraction, 1.);
    assert_eq!(f.degrees_of_freedom, 0);
    e.radial.as_mut().unwrap().epoch_gps_ns = "1400000000010000001".into();
    assert!(fit(&e).is_err());
    e = epoch();
    e.links[1].station = e.links[0].station.clone();
    assert!(fit(&e).is_err());
}
