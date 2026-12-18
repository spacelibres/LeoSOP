//! Build a single-receiver scene from real 2025-02-23 broadcast states.

use nalgebra::{Rotation3, Unit, Vector3};

use crate::core::coordinates::geodetic_to_ecef;
use crate::core::KU_WAVELENGTH_M;
use crate::pnt::{SatelliteState, SingleReceiverScene};

use super::RealFrame;

/// Select one capture, rotate its real state into n_virtual satellites and
/// keep the real epoch spacing. The receiver is placed at the decoded ground
/// reference of the first frame. This is a synthetic geometry built from real
/// state magnitudes, not a simultaneous multi-satellite observation.
pub fn build_scene(
    frames: &[RealFrame],
    band: &str,
    n_virtual: usize,
) -> Option<SingleReceiverScene> {
    let mut selected: Vec<&RealFrame> = frames.iter().filter(|frame| frame.band == band).collect();
    selected.sort_by_key(|frame| (frame.gps_second, frame.gps_nano));
    if selected.len() < 4 || n_virtual < 4 {
        return None;
    }

    // Difference integer timestamps before converting to seconds.
    let ns = |frame: &RealFrame| frame.gps_second as i128 * 1_000_000_000 + frame.gps_nano as i128;
    let t0 = ns(selected[0]);
    let epoch_times_s: Vec<f64> = selected
        .iter()
        .map(|frame| (ns(frame) - t0) as f64 * 1.0e-9)
        .collect();
    let receiver = geodetic_to_ecef(
        selected[0].ground_lat_deg,
        selected[0].ground_lon_deg,
        selected[0].ground_alt_m,
    );

    let axis = Unit::new_normalize(Vector3::new(0.25, 0.25, 0.935));
    let mut satellites = vec![Vec::with_capacity(selected.len()); n_virtual];
    for (epoch, frame) in selected.iter().enumerate() {
        let position = Vector3::new(frame.ecef_m[0], frame.ecef_m[1], frame.ecef_m[2]);
        let velocity = Vector3::new(
            frame.velocity_mps[0] as f64,
            frame.velocity_mps[1] as f64,
            frame.velocity_mps[2] as f64,
        );
        for virtual_id in 0..n_virtual {
            let angle = 2.0 * std::f64::consts::PI * virtual_id as f64 / n_virtual as f64;
            let rotation = Rotation3::from_axis_angle(&axis, angle);
            satellites[virtual_id].push(SatelliteState {
                id: virtual_id,
                time_s: epoch_times_s[epoch],
                position_ecef: rotation * position,
                velocity_ecef: rotation * velocity,
                // The workbook does not carry the spacecraft clock correction.
                clock_bias_s: 0.0,
                clock_drift_s_s: 0.0,
            });
        }
    }

    Some(SingleReceiverScene {
        receiver_truth_ecef: receiver,
        epoch_times_s,
        satellites,
        wavelength_m: KU_WAVELENGTH_M,
    })
}
