use leosop::orbit::hpop::state_at;
use leosop::orbit::scene::generate_scene;
use nalgebra::Vector3;
use std::path::Path;

#[test]
fn tle_scene_has_sgp4_and_hpop_tracks() {
    let path = Path::new("data/tle/starlink_scene_20261212.tle");
    let scene = generate_scene(path, 3, 32).unwrap();
    assert_eq!(scene.satellites.len(), 3);
    assert_eq!(scene.points_per_orbit, 33);
    for satellite in &scene.satellites {
        assert_eq!(satellite.sgp4.len(), 33);
        assert_eq!(satellite.hpop.len(), 33);
        for point in satellite.sgp4.iter().chain(satellite.hpop.iter()) {
            let radius = (point[0].powi(2) + point[1].powi(2) + point[2].powi(2)).sqrt();
            assert!(radius > 6.3e6 && radius < 7.2e6, "radius {radius}");
        }
        let first = satellite.sgp4[0];
        let hpop = satellite.hpop[0];
        let diff = ((first[0] - hpop[0]).powi(2)
            + (first[1] - hpop[1]).powi(2)
            + (first[2] - hpop[2]).powi(2))
        .sqrt();
        assert!(diff < 1000.0);
    }
}

#[test]
fn hpop_j2_is_finite_and_close_at_short_step() {
    let r = Vector3::new(6_728_000.0, 0.0, 0.0);
    let v = Vector3::new(0.0, 7_600.0, 0.0);
    let (r0, v0) = state_at(&r, &v, 0.0);
    assert!((r0 - r).norm() < 1e-9);
    assert!((v0 - v).norm() < 1e-9);
    let (r1, v1) = state_at(&r, &v, 60.0);
    assert!(r1.iter().all(|value| value.is_finite()));
    assert!(v1.iter().all(|value| value.is_finite()));
    assert!((r1.norm() - r.norm()).abs() < 2_000.0);
}

#[test]
fn committed_scene_has_full_hpop() {
    let text = std::fs::read_to_string("web/data/orbit-scene.json").unwrap();
    let scene: serde_json::Value = serde_json::from_str(&text).unwrap();
    assert_eq!(scene["frame"], "GCRF");
    assert!(scene["force_model"]["propagator"]
        .as_str()
        .unwrap()
        .contains("SatKit"));
    assert_eq!(scene["satellites"].as_array().unwrap().len(), 12);
    for satellite in scene["satellites"].as_array().unwrap() {
        assert_eq!(satellite["hpop_full"].as_array().unwrap().len(), 181);
        assert!(satellite["cd_a_over_m"].as_f64().unwrap() > 0.0);
    }
}

/// All three tracks are drawn on the same Earth, so they must share one frame.
/// The initial state of both numerical tracks is the SGP4 osculating state, so
/// they start within a few hundred metres of it (a frame mismatch is ~40 km).
#[test]
fn committed_scene_tracks_share_one_frame() {
    let text = std::fs::read_to_string("web/data/orbit-scene.json").unwrap();
    let scene: serde_json::Value = serde_json::from_str(&text).unwrap();
    assert_eq!(scene["frame"], "GCRF");
    let distance = |a: &serde_json::Value, b: &serde_json::Value| {
        let (a, b) = (a.as_array().unwrap(), b.as_array().unwrap());
        ((a[0].as_f64().unwrap() - b[0].as_f64().unwrap()).powi(2)
            + (a[1].as_f64().unwrap() - b[1].as_f64().unwrap()).powi(2)
            + (a[2].as_f64().unwrap() - b[2].as_f64().unwrap()).powi(2))
        .sqrt()
    };
    for satellite in scene["satellites"].as_array().unwrap() {
        for track in ["hpop", "hpop_full"] {
            let d = distance(&satellite[track][0], &satellite["sgp4"][0]);
            assert!(d < 2_000.0, "{} {track} starts {d:.0} m from SGP4", satellite["name"]);
        }
    }
}
