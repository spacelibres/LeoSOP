use chrono::Duration;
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
    // Sample a complete revolution of the archived 91.5 minute orbit.
    for minute in 0..=92 {
        let t = sat.epoch + Duration::minutes(minute);

        let (r_ecef, v_ecef) = propagate(&sat, t).unwrap();
        let (r_teme, v_teme) = propagate_teme(&sat, t).unwrap();
        let jd = julian_date(&t);

        // Independently differentiate the Earth-fixed positions over one second.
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

        // The omitted transport term depends on distance to Earth's rotation
        // axis. Near maximum latitude its norm falls below 300 m/s on this orbit.
        // Use the rounded WGS-84 angular speed independently of the propagator.
        let omitted = teme_to_ecef(&v_teme, jd) - v_ecef;
        let omega = 7.292_115e-5;
        let expected = nalgebra::Vector3::new(-omega * r_ecef.y, omega * r_ecef.x, 0.0);
        assert!(
            (omitted - expected).norm() < 1e-4,
            "minute {minute}, expected {expected:?} m/s, got {omitted:?} m/s"
        );
        assert!((r_teme.norm() - r_ecef.norm()).abs() < 1e-3);
    }
}
