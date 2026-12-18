use chrono::{Duration, Utc};
use leosop::orbit::propagator::{
    create_satellite, julian_date, propagate, propagate_teme, teme_to_ecef,
};
use leosop::orbit::tle::parse_tle_text;

fn first_satellite() -> leosop::orbit::propagator::Satellite {
    let text = include_str!("../data/tle/starlink_scene_20261212.tle");
    let entries = parse_tle_text(text);
    let (_, line1, line2) = &entries[0];
    create_satellite(line1, line2).unwrap()
}

#[test]
fn ecef_velocity_includes_earth_rotation_transport_term() {
    let sat = first_satellite();
    let t = Utc::now();

    let (r_ecef, v_ecef) = propagate(&sat, t).unwrap();
    let (r_teme, v_teme) = propagate_teme(&sat, t).unwrap();
    let jd = julian_date(&t);

    // A finite difference of the Earth-fixed position is the ground truth for
    // the Earth-fixed velocity (central difference, ~0.3 m/s truncation).
    let (r_next, _) = propagate(&sat, t + Duration::milliseconds(500)).unwrap();
    let (r_prev, _) = propagate(&sat, t - Duration::milliseconds(500)).unwrap();
    let finite = (r_next - r_prev) / 1.0;
    assert!(
        (finite - v_ecef).norm() < 2.0,
        "ecef velocity {} differs from finite difference {} by {} m/s",
        v_ecef,
        finite,
        (finite - v_ecef).norm()
    );

    // The plain rotation of the TEME velocity misses omega x r.
    let naive = teme_to_ecef(&v_teme, jd);
    assert!((naive - v_ecef).norm() > 300.0);
    assert!((r_teme.norm() - r_ecef.norm()).abs() < 1e-3);
}
