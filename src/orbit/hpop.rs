//! Numerical HPOP-style propagation with the J2 gravity term.
//!
//! The initial state comes from the TLE/SGP4 osculating state. This propagator
//! integrates the two-body plus J2 acceleration with fixed-step RK4; it is a
//! display-grade numerical propagator, not a full EGM/space-weather HPOP.

use nalgebra::Vector3;

use crate::core::{EARTH_J2, EARTH_MU, EARTH_RADIUS_M};

fn acceleration(position: &Vector3<f64>) -> Vector3<f64> {
    let r2 = position.norm_squared();
    let r = r2.sqrt();
    let z2 = position.z * position.z;
    let common = 1.5 * EARTH_J2 * EARTH_MU * EARTH_RADIUS_M * EARTH_RADIUS_M / r.powi(5);
    let two_body = -EARTH_MU / (r2 * r);
    Vector3::new(
        two_body * position.x + common * position.x * (5.0 * z2 / r2 - 1.0),
        two_body * position.y + common * position.y * (5.0 * z2 / r2 - 1.0),
        two_body * position.z + common * position.z * (5.0 * z2 / r2 - 3.0),
    )
}

/// Propagate from an initial osculating state to a relative time in seconds.
pub fn state_at(
    initial_position: &Vector3<f64>,
    initial_velocity: &Vector3<f64>,
    seconds: f64,
) -> (Vector3<f64>, Vector3<f64>) {
    if seconds == 0.0 {
        return (*initial_position, *initial_velocity);
    }
    let direction = seconds.signum();
    let duration = seconds.abs();
    let step = 5.0 * direction;
    let steps = (duration / step.abs()).ceil() as usize;
    let last = duration - (steps.saturating_sub(1) as f64) * step.abs();
    let mut r = *initial_position;
    let mut v = *initial_velocity;
    let mut remaining = duration;
    for index in 0..steps {
        let h = if index + 1 == steps {
            last * direction
        } else {
            step
        };
        let k1_r = v;
        let k1_v = acceleration(&r);
        let k2_r = v + k1_v * (0.5 * h);
        let k2_v = acceleration(&(r + k1_r * (0.5 * h)));
        let k3_r = v + k2_v * (0.5 * h);
        let k3_v = acceleration(&(r + k2_r * (0.5 * h)));
        let k4_r = v + k3_v * h;
        let k4_v = acceleration(&(r + k3_r * h));
        r += (k1_r + k2_r * 2.0 + k3_r * 2.0 + k4_r) * (h / 6.0);
        v += (k1_v + k2_v * 2.0 + k3_v * 2.0 + k4_v) * (h / 6.0);
        remaining -= h.abs();
        if remaining <= 1e-9 {
            break;
        }
    }
    (r, v)
}
