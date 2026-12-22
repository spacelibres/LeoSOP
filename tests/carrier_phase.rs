use approx::assert_relative_eq;

use leosop::carrier_phase::{
    apply_ambiguity_correction, audit_phase, compute_dd_carrier_phase, float_solution,
    lambda_decorrelation, lambda_search, multi_epoch_float, rank_independent_cycles,
    resolve_ambiguities, simulate_ambiguity_resolution, AnchorStatus, CycleAnchor, LAMBDA_KU,
};

#[test]
fn wavelength_is_ku_band() {
    assert!(LAMBDA_KU > 0.025 && LAMBDA_KU < 0.028);
}

#[test]
fn wavelength_millimeters() {
    assert_relative_eq!(LAMBDA_KU * 1000.0, 26.47, epsilon = 0.1);
}

#[test]
fn dd_reduces_count() {
    let dd = compute_dd_carrier_phase(&[100.0, 200.0, 300.0, 400.0], 0);
    assert_eq!(dd.len(), 3);
}

#[test]
fn dd_reference_eliminated() {
    let dd = compute_dd_carrier_phase(&[10.0, 20.0, 30.0], 0);
    assert_eq!(dd, vec![10.0, 20.0]);
}

#[test]
fn dd_different_reference() {
    let dd = compute_dd_carrier_phase(&[10.0, 20.0, 30.0], 1);
    assert_eq!(dd, vec![-10.0, 10.0]);
}

#[test]
fn float_solution_recovers_integer() {
    let true_n = [5.0, -3.0];
    let ranges = [1000.0, 2000.0];
    let phases: Vec<f64> = ranges
        .iter()
        .zip(true_n.iter())
        .map(|(r, n)| r / LAMBDA_KU + n)
        .collect();
    let (float_n, _) = float_solution(&phases, &ranges, 0.01);
    assert_relative_eq!(float_n[0], 5.0, epsilon = 1e-9);
    assert_relative_eq!(float_n[1], -3.0, epsilon = 1e-9);
}

#[test]
fn float_covariance_shape() {
    let (_, q) = float_solution(&[0.0; 3], &[0.0; 3], 0.01);
    assert_eq!(q.nrows(), 3);
    assert_eq!(q.ncols(), 3);
}

#[test]
fn float_covariance_diagonal() {
    let (_, q) = float_solution(&[0.0; 3], &[0.0; 3], 0.01);
    for i in 0..3 {
        for j in 0..3 {
            if i != j {
                assert_eq!(q[(i, j)], 0.0);
            }
        }
    }
}

#[test]
fn float_covariance_scales_with_sigma() {
    let (_, q1) = float_solution(&[0.0; 3], &[0.0; 3], 0.01);
    let (_, q2) = float_solution(&[0.0; 3], &[0.0; 3], 0.02);
    assert!(q2[(0, 0)] > q1[(0, 0)]);
}

#[test]
fn decorrelation_z_is_integer() {
    let q: nalgebra::DMatrix<f64> = nalgebra::DMatrix::from_row_slice(2, 2, &[1.0, 0.5, 0.5, 2.0]);
    let (z, _) = lambda_decorrelation(&q);
    for i in 0..2 {
        for j in 0..2 {
            assert_eq!(z[(i, j)], z[(i, j)].round());
        }
    }
}

#[test]
fn decorrelation_preserves_volume() {
    let q: nalgebra::DMatrix<f64> = nalgebra::DMatrix::from_row_slice(2, 2, &[1.0, 0.5, 0.5, 2.0]);
    let det_before = q.determinant().abs();
    let (_, qz) = lambda_decorrelation(&q);
    assert_relative_eq!(qz.determinant().abs(), det_before, epsilon = 1e-6);
}

#[test]
fn decorrelation_diagonal_is_identity() {
    let q = nalgebra::DMatrix::from_diagonal(&nalgebra::DVector::from_vec(vec![1.0, 2.0, 3.0]));
    let (z, _) = lambda_decorrelation(&q);
    for i in 0..3 {
        for j in 0..3 {
            assert_relative_eq!(z[(i, j)], if i == j { 1.0 } else { 0.0 });
        }
    }
}

#[test]
fn half_cycle_tie_must_never_be_fixed() {
    for x in [0.5, -0.5, 3.5, -7.5] {
        let state = resolve_ambiguities(&[x], &[0.], 0.01, 3., None);
        assert_eq!(state.ratio_test, 1., "tie at {x} cycles: {state:?}");
        assert!(!state.success && state.fixed_ambiguities.is_none());
        let q = nalgebra::DMatrix::identity(1, 1);
        let (a, b, _) = lambda_search(&[x], &q, 2);
        assert_ne!(a, b);
        assert_eq!((b[0] as f64 - x).abs(), 0.5);
    }
}

#[test]
fn no_fixed_count_if_the_vector_is_rejected() {
    let state = resolve_ambiguities(&[1., 2.49], &[0.; 2], 0.01, 3., None);
    assert!(!state.success);
    assert_eq!(state.n_fixed, 0);
}

// Independent integer arithmetic oracle: 33 x 33 floats on an eighth-cycle
// grid and three distinct weight pairs. All nearest and runner-up scores
// occur inside [-3,3]^2 because both float coordinates are in [-2,2].
#[test]
fn two_best_candidates_match_integer_enumeration() {
    for (w1, w2) in [(1_i64, 1_i64), (1, 4), (16, 2)] {
        for x in -16_i64..=16 {
            for y in -16_i64..=16 {
                let cost = |a: i64, b: i64| w1 * (8 * a - x).pow(2) + w2 * (8 * b - y).pow(2);
                let mut scores = Vec::with_capacity(49);
                for a in -3..=3 {
                    for b in -3..=3 {
                        scores.push(cost(a, b));
                    }
                }
                scores.sort_unstable();
                let audit = audit_phase(
                    &[x as f64 / 8., y as f64 / 8.],
                    &[1. / w1 as f64, 1. / w2 as f64],
                    3.,
                    None,
                )
                .unwrap();
                let c = &audit.candidates;
                assert_ne!(c.best, c.second);
                assert_eq!(cost(c.best[0], c.best[1]), scores[0]);
                assert_eq!(cost(c.second[0], c.second[1]), scores[1]);
                assert_eq!(64. * c.best_score, scores[0] as f64);
                assert_eq!(64. * c.second_score, scores[1] as f64);
                assert_eq!(audit.ratio_passed, scores[1] >= 3 * scores[0]);
                assert!(audit.anchored_candidate.is_none());
            }
        }
    }
}

#[test]
fn common_prelock_bias_preserves_ratio_but_conflicts_with_anchors() {
    let anchors = [
        CycleAnchor {
            center_cycles: 2.125,
            max_error_cycles: 0.125,
        },
        CycleAnchor {
            center_cycles: -0.875,
            max_error_cycles: 0.125,
        },
    ];
    let check = |k: f64| {
        audit_phase(
            &[2.0625 + k, -1.0625 + k],
            &[0.25, 0.125],
            3.,
            Some(&anchors),
        )
        .unwrap()
    };
    let nominal = check(0.);
    assert_eq!(nominal.anchored_candidate, Some(vec![2, -1]));
    for shift in -50..=50 {
        if shift == 0 {
            continue;
        }
        let shifted = check(shift as f64);
        assert!(shifted.ratio_passed && nominal.ratio_passed);
        assert_eq!(shifted.candidates.ratio, nominal.candidates.ratio);
        assert_eq!(shifted.conflicting_channels, vec![0, 1]);
        assert!(matches!(shifted.anchor_status, AnchorStatus::Conflict));
        assert!(shifted.anchored_candidate.is_none());
    }
    let tied = audit_phase(&[2.5, -1.], &[1.; 2], 3., Some(&anchors)).unwrap();
    assert!(!tied.ratio_passed && tied.anchored_candidate.is_none());
}

#[test]
fn zero_score_and_invalid_inputs_are_distinct() {
    let exact = rank_independent_cycles(&[3., 5.], &[1., 4.]).unwrap();
    assert_eq!(exact.best_score, 0.);
    assert_eq!(exact.second_score, 0.25);
    assert_eq!(exact.ratio, None);
    assert!(rank_independent_cycles(&[], &[]).is_err());
    assert!(rank_independent_cycles(&[1.], &[]).is_err());
    for x in [
        f64::INFINITY,
        f64::NAN,
        (1_u64 << 52) as f64,
        f64::MIN_POSITIVE,
    ] {
        assert!(rank_independent_cycles(&[x], &[1.]).is_err());
    }
    for v in [0., -1., f64::INFINITY, f64::NAN] {
        assert!(rank_independent_cycles(&[1.], &[v]).is_err());
        assert!(!resolve_ambiguities(&[1.], &[0.], v, 3., None).success);
    }
    for t in [0., 1., f64::INFINITY, f64::NAN] {
        assert!(audit_phase(&[0.], &[1.], t, None).is_err());
        assert!(!resolve_ambiguities(&[0.], &[0.], 0.01, t, None).success);
    }
    assert!(!resolve_ambiguities(&[], &[], 0.01, 3., None).success);
    assert!(!resolve_ambiguities(&[1., 2.], &[0.], 0.01, 3., None).success);
    assert!(
        multi_epoch_float(&[vec![1.], vec![]], &[vec![0.], vec![0.]], 0.01)
            .0
            .is_empty()
    );
    assert!(simulate_ambiguity_resolution(3, 0, 0.01, 1).is_err());
    let correlated = nalgebra::DMatrix::from_row_slice(2, 2, &[1., 0.2, 0.2, 1.]);
    assert_eq!(
        lambda_search(&[0., 0.], &correlated, 2),
        (vec![], vec![], 0.)
    );
    assert_eq!(lambda_search(&[0.], &correlated, 2), (vec![], vec![], 0.));
}

#[test]
fn lambda_search_recovers_integer() {
    let true_n = [5.0, -3.0, 8.0];
    let float_n = [5.1, -3.05, 8.15];
    let q = nalgebra::DMatrix::identity(3, 3) * 0.01;
    let (best, _second, _ratio) = lambda_search(&float_n, &q, 2);
    assert_eq!(best, vec![5, -3, 8]);
    let _ = true_n;
}

#[test]
fn lambda_search_ratio_positive() {
    let float_n = [1.2, 2.1, 3.3];
    let q = nalgebra::DMatrix::identity(3, 3) * 0.01;
    let (_, _, ratio) = lambda_search(&float_n, &q, 2);
    assert!(ratio > 0.0);
}

#[test]
fn lambda_search_second_differs() {
    let float_n = [1.2, 2.6, 3.3];
    let q = nalgebra::DMatrix::identity(3, 3) * 0.01;
    let (best, second, _) = lambda_search(&float_n, &q, 2);
    assert_ne!(best, second);
}

#[test]
fn resolve_success_noiseless() {
    let true_n = [5.0, -3.0, 8.0];
    let ranges = [1000.0, 2000.0, 1500.0];
    let phases: Vec<f64> = ranges
        .iter()
        .zip(true_n.iter())
        .map(|(r, n)| r / LAMBDA_KU + n)
        .collect();
    let state = resolve_ambiguities(&phases, &ranges, 0.01, 3.0, None);
    assert!(state.success);
    assert_eq!(state.fixed_ambiguities.unwrap(), vec![5, -3, 8]);
    assert_eq!(state.n_fixed, 3);
}

#[test]
fn resolve_float_ambiguities_present() {
    let ranges = [1000.0, 2000.0];
    let phases = [5.0, -3.0];
    let state = resolve_ambiguities(&phases, &ranges, 0.01, 3.0, None);
    assert_eq!(state.float_ambiguities.len(), 2);
    assert_eq!(state.n_ambiguities, 2);
}

#[test]
fn resolve_satellite_pairs_default() {
    let state = resolve_ambiguities(&[1.0, 2.0], &[0.0, 0.0], 0.01, 3.0, None);
    assert_eq!(state.satellite_pairs, vec![(0, 1), (0, 2)]);
}

#[test]
fn apply_correction_formula() {
    let phases = [10.0, 20.0];
    let amb = [2, 3];
    let r = apply_ambiguity_correction(&phases, &amb);
    assert_relative_eq!(r[0], 8.0 * LAMBDA_KU);
    assert_relative_eq!(r[1], 17.0 * LAMBDA_KU);
}

#[test]
fn multi_epoch_recovers_integer() {
    let ranges1 = [1000.0, 2000.0];
    let ranges2 = [1010.0, 1990.0];
    let n = [5.0, -3.0];
    let p1: Vec<f64> = ranges1
        .iter()
        .zip(n.iter())
        .map(|(r, v)| r / LAMBDA_KU + v)
        .collect();
    let p2: Vec<f64> = ranges2
        .iter()
        .zip(n.iter())
        .map(|(r, v)| r / LAMBDA_KU + v)
        .collect();
    let (float_n, _) = multi_epoch_float(&[p1, p2], &[ranges1.to_vec(), ranges2.to_vec()], 0.01);
    assert_relative_eq!(float_n[0], 5.0, epsilon = 1e-9);
    assert_relative_eq!(float_n[1], -3.0, epsilon = 1e-9);
}

#[test]
fn multi_epoch_covariance_shrinks() {
    let r = [1000.0, 2000.0];
    let n = [5.0, -3.0];
    let p: Vec<f64> = r
        .iter()
        .zip(n.iter())
        .map(|(x, v)| x / LAMBDA_KU + v)
        .collect();
    let (_, q1) = multi_epoch_float(&[p.clone()], &[r.to_vec()], 0.01);
    let epochs = vec![p.clone(), p.clone(), p.clone(), p];
    let ranges = vec![r.to_vec(), r.to_vec(), r.to_vec(), r.to_vec()];
    let (_, q4) = multi_epoch_float(&epochs, &ranges, 0.01);
    assert!(q4[(0, 0)] < q1[(0, 0)]);
}

#[test]
fn independent_phase_noise_matches_difference_variance() {
    let sigma = 0.125_f64;
    let x = [sigma, -sigma, sigma, -sigma];
    let y = [sigma, sigma, -sigma, -sigma];
    let empirical = x.iter().zip(y).map(|(a, b)| (a - b).powi(2)).sum::<f64>() / 4.;
    let (_, single) = float_solution(&[0.], &[0.], sigma);
    let (_, batch) = multi_epoch_float(&vec![vec![0.]; 4], &vec![vec![0.]; 4], sigma);
    assert_eq!(empirical, single[(0, 0)]);
    assert_eq!(empirical / 4., batch[(0, 0)]);
    assert_relative_eq!(
        empirical,
        (std::f64::consts::SQRT_2 * sigma).powi(2),
        epsilon = 1e-16
    );
}

#[test]
fn simulate_returns_fields() {
    let r = simulate_ambiguity_resolution(6, 8, 0.01, 42).unwrap();
    assert_eq!(r.n_sats, 6);
    assert_eq!(r.n_epochs, 8);
    assert_eq!(r.n_dd, 5);
    assert_eq!(r.true_ambiguities.len(), 5);
}

#[test]
fn simulate_wavelength_mm() {
    let r = simulate_ambiguity_resolution(4, 4, 0.01, 1).unwrap();
    assert_relative_eq!(r.wavelength_mm, 26.47, epsilon = 0.1);
}

#[test]
fn simulate_ratios_positive() {
    let r = simulate_ambiguity_resolution(6, 8, 0.01, 42).unwrap();
    assert!(r.single_ratio > 0.0);
    assert!(r.multi_ratio > 0.0);
}

#[test]
fn simulate_seed_reproducible() {
    let a = simulate_ambiguity_resolution(5, 6, 0.01, 7).unwrap();
    let b = simulate_ambiguity_resolution(5, 6, 0.01, 7).unwrap();
    assert_eq!(a.true_ambiguities, b.true_ambiguities);
    assert_relative_eq!(a.multi_ratio, b.multi_ratio, epsilon = 1e-9);
}

#[test]
fn simulate_too_few_satellites_errors() {
    assert!(simulate_ambiguity_resolution(1, 4, 0.01, 1).is_err());
}
