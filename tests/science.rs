//! Check the registry against the source tree and exercise model identities
//! through Rust production APIs. These are finite IEEE-754 regression tests.
use leosop::{
    core::coordinates::ecef_to_enu,
    science::{query, Catalog},
};
use nalgebra::Vector3;
use std::{collections::BTreeSet, path::Path};

fn domain_sources(root: &Path, dir: &Path, out: &mut BTreeSet<String>) {
    for entry in dir.read_dir().unwrap() {
        let path = entry.unwrap().path();
        if path.is_dir() {
            domain_sources(root, &path, out);
        } else if path.extension().is_some_and(|ext| ext == "rs") {
            let name = path
                .strip_prefix(root)
                .unwrap()
                .to_str()
                .unwrap()
                .replace('\\', "/");
            if !matches!(
                name.as_str(),
                "src/main.rs"
                    | "src/cli.rs"
                    | "src/lib.rs"
                    | "src/wasm_api.rs"
                    | "src/bin/leosop-mcp.rs"
                    | "src/science.rs"
            ) {
                out.insert(name);
            }
        }
    }
}

#[test]
fn every_domain_source_and_theorem_is_accounted_for() {
    let catalog = Catalog::load().unwrap();
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let mut ids = BTreeSet::new();
    let mut mapped = BTreeSet::new();
    let mut refs = BTreeSet::new();
    for row in &catalog.families {
        assert!(ids.insert(&row.id) && !row.id.is_empty());
        assert!(!row.rust.is_empty() && !row.theorems.is_empty());
        assert!(!row.scope.is_empty() && !row.limitations.is_empty() && !row.algorithm.is_empty());
        mapped.extend(row.rust.iter().cloned());
        assert!(!row.checks.is_empty());
        for file in &row.checks {
            assert!(
                file.starts_with("tests/") && file.ends_with(".rs") && root.join(file).is_file(),
                "{file}"
            );
        }
        let detail = query(Some(&row.id)).unwrap();
        for name in &row.theorems {
            assert!(detail["proofs"][name]
                .as_str()
                .unwrap()
                .starts_with(&format!("theorem {name} ")));
        }
        for key in &row.refs {
            let r = &catalog.references[key];
            assert!(r.url.starts_with("https://") && !r.title.is_empty());
            refs.insert(key);
        }
        for kinds in [&["project"][..], &["paper", "reference"][..]] {
            assert!(
                row.refs
                    .iter()
                    .any(|key| kinds.contains(&catalog.references[key].kind.as_str())),
                "{}",
                row.id
            );
        }
    }
    assert_eq!(refs, catalog.references.keys().collect());
    let mut files = BTreeSet::new();
    domain_sources(root, &root.join("src"), &mut files);
    assert_eq!(mapped, files);
    let source = include_str!("../formal/LeoSOP.lean");
    let mut names = BTreeSet::new();
    for line in source.lines() {
        if let Some(rest) = line.strip_prefix("theorem ") {
            assert!(names.insert(rest.split_whitespace().next().unwrap()));
        }
    }
    assert_eq!(names, catalog.theorems());
    assert!(names.len() >= 44, "review changes to the proof baseline");
    assert!(query(Some("")).is_err());
}

#[test]
fn enu_doppler_and_atmosphere_identities() {
    use leosop::{
        gnss::{ionosphere::iono_delay_m, troposphere::compute_slant_delay},
        orbit::doppler::*,
    };
    for lat in [-90., -35., 0., 48., 90.] {
        for lon in [-180., -23., 0., 90., 180.] {
            let xyz = Vector3::new(2.3e6, -7.5e5, 4.7e6);
            assert!((ecef_to_enu(&xyz, lat, lon).norm() - xyz.norm()).abs() < 3e-9);
        }
        for dry in [0., 0.45, 1.] {
            assert!((compute_slant_delay(2.4, 90., lat, 180, dry) - 2.4).abs() < 1e-14);
        }
    }
    for f in [1.57542e9, 10.7e9, 12.7e9] {
        assert_eq!(4. * iono_delay_m(38., 2. * f), iono_delay_m(38., f));
        for rate in [-7600., -0.02, 0., 500., 7100.] {
            let hz = range_rate_to_doppler(rate, f);
            assert!((doppler_to_range_rate(hz, f) - rate).abs() < 3e-12);
            assert!(rate * hz <= 0.);
        }
    }
}

#[test]
fn differences_and_corrections_are_origin_invariant() {
    use leosop::{carrier_phase::apply_ambiguity_correction, tdoa::solver::double_difference_tdoa};
    let samples = [1.25, -2.5, 3.75, 8.];
    for k in [-1024, -1, 0, 33, 1024] {
        let shifted = samples.map(|v| v + k as f64);
        for idx in 0..4 {
            assert_eq!(
                double_difference_tdoa(&samples, idx),
                double_difference_tdoa(&shifted, idx)
            );
        }
        let n = [-6, 2, 4, 17];
        assert_eq!(
            apply_ambiguity_correction(&samples, &n),
            apply_ambiguity_correction(&shifted, &n.map(|v| v + k))
        );
    }
}

#[test]
fn clock_rebase_preserves_predictions_and_phase() {
    use leosop::clock::estimator::SatelliteClock;
    let model = SatelliteClock {
        norad_id: 1,
        epoch: 1_700_000_000.,
        a0: 3e-6,
        a1: 7e-9,
        a2: -2e-12,
        a3: 0.2e-6,
        omega_t: 0.004,
        phi_t: 0.1,
        sigma: 1e-10,
        n_observations: 50,
    };
    for h in [-3600., -0.125, 45., 600.] {
        let shifted = SatelliteClock {
            epoch: model.epoch + h,
            a0: model.a0 + h * (model.a1 + h * model.a2),
            a1: model.a1 + 2. * h * model.a2,
            phi_t: model.phi_t + model.omega_t * h,
            ..model.clone()
        };
        for dt in [-1200., 0., 0.125, 1200.] {
            let t = model.epoch + dt;
            assert!((model.predict(t) - shifted.predict(t)).abs() < 1e-18);
        }
    }
}

#[test]
fn audit_gate_exhaustive_boolean_inputs() {
    use leosop::pnt::data_audit::audit_captures;
    let mut entry = audit_captures().remove(0);
    for mask in 0..64u8 {
        entry.same_timebase = mask & 1 != 0;
        entry.timing_metadata = mask & 2 != 0;
        entry.receiver_truth = mask & 4 != 0;
        entry.raw_iq = mask & 8 != 0;
        entry.precise_orbit_clock = mask & 16 != 0;
        entry.calibrated_ranges = mask & 32 != 0;
        for total in 0..=6 {
            for simultaneous in 0..=6 {
                entry.satellites = total;
                entry.simultaneous_satellites = simultaneous;
                assert_eq!(
                    entry.absolute_pnt_ready(),
                    mask == 63 && (4..=total).contains(&simultaneous)
                );
            }
        }
    }
}
