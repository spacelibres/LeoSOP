//! Single-receiver autonomous PNT (no reference station).
//!
//! This module implements the positioning core of the StarlinkBeacon-style
//! architecture: self-contained satellite broadcast states, pseudorange,
//! carrier phase and Doppler observations, and a joint weighted least-squares
//! solve for receiver position, clock, drift and float carrier ambiguities.
//!
//! It is a simulation of the estimator, not a real Ku-band decoder. The
//! signal-level chain (pilot phase, TDCP, Code 5) is intentionally separated
//! from this measurement model.

use anyhow::{bail, Result};
use nalgebra::{DMatrix, DVector, Rotation3, Unit, Vector3};
use rand::rngs::StdRng;
use rand::{Rng, SeedableRng};
use rand_distr::{Distribution, Normal};

pub mod data_audit;
pub mod phase_counter;
pub mod pilot;

use crate::core::coordinates::{enu_rotation, geodetic_to_ecef};
use crate::core::{C, EARTH_MU, EARTH_RADIUS_M, KU_WAVELENGTH_M, LEO_ALTITUDE_M};

/// One self-contained broadcast state (what Code 5 would carry).
#[derive(Clone, Debug)]
pub struct SatelliteState {
    pub id: usize,
    pub time_s: f64,
    pub position_ecef: Vector3<f64>,
    pub velocity_ecef: Vector3<f64>,
    pub clock_bias_s: f64,
    pub clock_drift_s_s: f64,
}

/// Synthetic scene used to exercise the estimator.
#[derive(Clone, Debug)]
pub struct SingleReceiverScene {
    pub receiver_truth_ecef: Vector3<f64>,
    pub epoch_times_s: Vec<f64>,
    /// Satellites indexed as [satellite][epoch].
    pub satellites: Vec<Vec<SatelliteState>>,
    pub wavelength_m: f64,
}

/// One measurement of one satellite at one epoch.
#[derive(Clone, Debug)]
pub struct SingleObservation {
    pub satellite: usize,
    pub epoch: usize,
    pub pseudorange_m: f64,
    pub carrier_phase_m: f64,
    pub doppler_m_s: f64,
    /// Doppler rate [m/s^2], the time derivative of the Doppler proxy.
    pub doppler_rate_m_s2: f64,
    /// Receiver-reported loss of lock at this epoch; starts a new ambiguity arc.
    pub loss_of_lock: bool,
}

/// Generated observations and the integer ambiguities used by the simulator.
#[derive(Clone, Debug)]
pub struct ObservationSet {
    pub observations: Vec<SingleObservation>,
    pub true_ambiguities_cycles: Vec<i64>,
    pub receiver_clock_bias_s: f64,
    pub receiver_clock_drift_s_s: f64,
    pub receiver_clock_drift_rate_s_s2: f64,
}

/// One injected cycle slip, used to exercise arc handling.
#[derive(Debug, Clone, Copy)]
pub struct CycleSlip {
    pub satellite: usize,
    pub epoch: usize,
    /// Integer carrier cycles added at and after this epoch.
    pub cycles: i64,
}

/// Options for the simulated single-receiver pipeline.
#[derive(Debug, Clone)]
pub struct SingleReceiverOptions {
    pub rover_lat: f64,
    pub rover_lon: f64,
    pub rover_alt: f64,
    pub n_satellites: usize,
    pub n_epochs: usize,
    pub epoch_interval_s: f64,
    pub seed: u64,
    pub sigma_pseudorange_m: f64,
    pub sigma_carrier_m: f64,
    pub sigma_doppler_m_s: f64,
    pub sigma_doppler_rate_m_s2: f64,
    pub initial_position_error_m: f64,
    /// Optional injected cycle slip with a receiver loss-of-lock flag.
    pub cycle_slip: Option<CycleSlip>,
    /// Huber re-weighting of the batch MAP normal equations.
    pub robust: bool,
}

impl Default for SingleReceiverOptions {
    fn default() -> Self {
        Self {
            rover_lat: 59.92,
            rover_lon: 10.79,
            rover_alt: 50.0,
            n_satellites: 8,
            n_epochs: 40,
            epoch_interval_s: 0.1,
            seed: 42,
            sigma_pseudorange_m: 0.05,
            sigma_carrier_m: 0.002,
            sigma_doppler_m_s: 0.01,
            sigma_doppler_rate_m_s2: 0.01,
            initial_position_error_m: 1000.0,
            cycle_slip: None,
            robust: true,
        }
    }
}

/// Result of the single-receiver solve.
#[derive(Debug, Clone)]
pub struct SingleReceiverResult {
    pub position_ecef: Vector3<f64>,
    pub true_position_ecef: Vector3<f64>,
    pub error_3d_m: f64,
    pub error_h_m: f64,
    pub error_v_m: f64,
    pub sigma_h_m: f64,
    pub sigma_v_m: f64,
    pub sigma_3d_m: f64,
    pub clock_bias_s: f64,
    pub clock_drift_s_s: f64,
    pub clock_drift_rate_s_s2: f64,
    pub n_satellites: usize,
    pub n_epochs: usize,
    pub converged: bool,
    pub quality: String,
    pub fix_status: String,
    pub max_ambiguity_fraction: f64,
    pub suggestions: Vec<String>,
}

/// Build a synthetic constellation and a static receiver.
pub fn generate_scene(opts: &SingleReceiverOptions) -> Result<SingleReceiverScene> {
    if opts.n_satellites < 4 {
        bail!("single-receiver positioning needs at least 4 satellites");
    }
    if opts.n_epochs < 2 {
        bail!("single-receiver positioning needs at least 2 epochs");
    }

    let mut rng = StdRng::seed_from_u64(opts.seed);
    let receiver = geodetic_to_ecef(opts.rover_lat, opts.rover_lon, opts.rover_alt);
    let enu = enu_rotation(opts.rover_lat, opts.rover_lon);
    let epoch_times: Vec<f64> = (0..opts.n_epochs)
        .map(|i| i as f64 * opts.epoch_interval_s)
        .collect();

    let orbit_radius = EARTH_RADIUS_M + LEO_ALTITUDE_M;
    let omega = (EARTH_MU / orbit_radius.powi(3)).sqrt();
    let mut satellites = Vec::with_capacity(opts.n_satellites);

    for s in 0..opts.n_satellites {
        let elevation = rng.gen_range(15.0..80.0_f64).to_radians();
        let azimuth = rng.gen_range(0.0..360.0_f64).to_radians();
        let direction_enu = Vector3::new(
            elevation.cos() * azimuth.sin(),
            elevation.cos() * azimuth.cos(),
            elevation.sin(),
        );
        let range = -(EARTH_RADIUS_M * elevation.sin())
            + ((orbit_radius * orbit_radius) - (EARTH_RADIUS_M * elevation.cos()).powi(2)).sqrt();
        let position0 = receiver + enu.transpose() * direction_enu * range;
        let radial = position0.normalize();
        let mut tangent = Vector3::new(rng.gen::<f64>(), rng.gen::<f64>(), rng.gen::<f64>());
        tangent -= radial * radial.dot(&tangent);
        let tangent = tangent.normalize();
        let normal = Unit::new_normalize(radial.cross(&tangent));

        let clock_bias0 = rng.gen_range(-1.0e-6..1.0e-6);
        let clock_drift = rng.gen_range(-1.0e-11..1.0e-11);

        let mut states = Vec::with_capacity(opts.n_epochs);
        for &t in &epoch_times {
            let angle = omega * t;
            let rotation = Rotation3::from_axis_angle(&normal, angle);
            let position = rotation * position0;
            let velocity = normal.cross(&position) * omega;
            states.push(SatelliteState {
                id: s,
                time_s: t,
                position_ecef: position,
                velocity_ecef: velocity,
                clock_bias_s: clock_bias0 + clock_drift * t,
                clock_drift_s_s: clock_drift,
            });
        }
        satellites.push(states);
    }

    Ok(SingleReceiverScene {
        receiver_truth_ecef: receiver,
        epoch_times_s: epoch_times,
        satellites,
        wavelength_m: KU_WAVELENGTH_M,
    })
}

/// Generate pseudorange, carrier-phase and Doppler observations.
pub fn generate_observations(
    scene: &SingleReceiverScene,
    opts: &SingleReceiverOptions,
) -> Result<ObservationSet> {
    let mut rng = StdRng::seed_from_u64(opts.seed ^ 0x5A5A_1234_9E37_79B9);
    let normal = Normal::new(0.0, 1.0).unwrap();
    let receiver_clock_bias = rng.gen_range(-5.0e-6..5.0e-6);
    let receiver_clock_drift = rng.gen_range(-1.0e-9..1.0e-9);
    let receiver_clock_drift_rate = rng.gen_range(-1.0e-12..1.0e-12);

    let n_sats = scene.satellites.len();
    let true_ambiguities: Vec<i64> = (0..n_sats).map(|_| rng.gen_range(0i64..2000i64)).collect();

    let mut observations = Vec::with_capacity(n_sats * scene.epoch_times_s.len());
    for (epoch, &t) in scene.epoch_times_s.iter().enumerate() {
        let receiver_clock =
            receiver_clock_bias + receiver_clock_drift * t + rng.gen_range(-1.0e-12..1.0e-12);
        for (sat, states) in scene.satellites.iter().enumerate() {
            let state = &states[epoch];
            let delta = state.position_ecef - scene.receiver_truth_ecef;
            let range = delta.norm();
            let line_of_sight = delta / range;
            let range_rate = line_of_sight.dot(&state.velocity_ecef);

            let pseudorange = range
                + C * (receiver_clock - state.clock_bias_s)
                + normal.sample(&mut rng) * opts.sigma_pseudorange_m;
            let slip_cycles = match opts.cycle_slip {
                Some(slip) if slip.satellite == sat && epoch >= slip.epoch => slip.cycles as f64,
                _ => 0.0,
            };
            let loss_of_lock = matches!(
                opts.cycle_slip,
                Some(slip) if slip.satellite == sat && epoch == slip.epoch
            );
            let phase = range
                + C * (receiver_clock - state.clock_bias_s)
                + scene.wavelength_m * (true_ambiguities[sat] as f64 + slip_cycles)
                + normal.sample(&mut rng) * opts.sigma_carrier_m;
            let doppler = -range_rate
                + C * (receiver_clock_drift - state.clock_drift_s_s)
                + normal.sample(&mut rng) * opts.sigma_doppler_m_s;

            let speed_squared = state.velocity_ecef.norm_squared();
            let radius = state.position_ecef.norm();
            let satellite_acceleration = -state.position_ecef * (EARTH_MU / radius.powi(3));
            let range_acceleration = (speed_squared - range_rate * range_rate) / range
                + line_of_sight.dot(&satellite_acceleration);
            let doppler_rate = -range_acceleration
                + C * receiver_clock_drift_rate
                + normal.sample(&mut rng) * opts.sigma_doppler_rate_m_s2;

            observations.push(SingleObservation {
                satellite: sat,
                epoch,
                pseudorange_m: pseudorange,
                carrier_phase_m: phase,
                doppler_m_s: doppler,
                doppler_rate_m_s2: doppler_rate,
                loss_of_lock,
            });
        }
    }

    Ok(ObservationSet {
        observations,
        true_ambiguities_cycles: true_ambiguities,
        receiver_clock_bias_s: receiver_clock_bias,
        receiver_clock_drift_s_s: receiver_clock_drift,
        receiver_clock_drift_rate_s_s2: receiver_clock_drift_rate,
    })
}

/// Pseudorange-only point solution for a static receiver: position plus one
/// receiver clock per epoch. Gauss-Newton is started from every sub-satellite
/// point as well as the Earth centre (a single start from the centre converges
/// to a wrong basin), and the candidate with the smallest residual wins. This
/// is the cold-start initial value for the joint solve; it uses no truth.
pub fn cold_start_position(
    scene: &SingleReceiverScene,
    observations: &[SingleObservation],
) -> Option<Vector3<f64>> {
    let n_epochs = scene.epoch_times_s.len();
    let n = 3 + n_epochs;
    let starts = std::iter::once(Vector3::new(0.0, 0.0, 0.0)).chain(
        scene
            .satellites
            .iter()
            .map(|states| states[0].position_ecef.normalize() * EARTH_RADIUS_M),
    );
    let mut best: Option<(f64, Vector3<f64>)> = None;
    for start in starts {
        let mut x = DVector::<f64>::zeros(n);
        x[0] = start.x;
        x[1] = start.y;
        x[2] = start.z;
        let mut converged = false;
        for _ in 0..60 {
            let position = Vector3::new(x[0], x[1], x[2]);
            let mut jtj = DMatrix::<f64>::zeros(n, n);
            let mut jtr = DVector::<f64>::zeros(n);
            for obs in observations {
                let sat = &scene.satellites[obs.satellite][obs.epoch];
                let delta = sat.position_ecef - position;
                let range = delta.norm();
                if !(1.0..1.0e8).contains(&range) {
                    return None;
                }
                let u = delta / range;
                let residual =
                    range + C * (x[3 + obs.epoch] - sat.clock_bias_s) - obs.pseudorange_m;
                let mut row = DVector::<f64>::zeros(n);
                row[0] = -u.x;
                row[1] = -u.y;
                row[2] = -u.z;
                row[3 + obs.epoch] = C;
                for a in 0..n {
                    if row[a] == 0.0 {
                        continue;
                    }
                    jtr[a] += row[a] * residual;
                    for b in a..n {
                        if row[b] != 0.0 {
                            jtj[(a, b)] += row[a] * row[b];
                            if a != b {
                                jtj[(b, a)] += row[a] * row[b];
                            }
                        }
                    }
                }
            }
            for a in 0..n {
                jtj[(a, a)] += 1e-6;
            }
            let step = jtj.lu().solve(&(-jtr))?;
            let step_norm = step.norm();
            // Keep the iteration from jumping across the globe.
            let scale = if step_norm > 1.0e7 { 1.0e7 / step_norm } else { 1.0 };
            x += step * scale;
            if !x.iter().all(|v| v.is_finite()) {
                return None;
            }
            if step_norm * scale < 1e-4 {
                converged = true;
                break;
            }
        }
        let position = Vector3::new(x[0], x[1], x[2]);
        if !converged || !(EARTH_RADIUS_M - 1.0e5..EARTH_RADIUS_M + 2.0e6).contains(&position.norm()) {
            continue;
        }
        let rms = (observations.iter()
            .map(|obs| {
                let sat = &scene.satellites[obs.satellite][obs.epoch];
                let residual = (sat.position_ecef - position).norm()
                    + C * (x[3 + obs.epoch] - sat.clock_bias_s)
                    - obs.pseudorange_m;
                residual * residual
            })
            .sum::<f64>()
            / observations.len().max(1) as f64)
            .sqrt();
        if best.as_ref().map_or(true, |(b, _)| rms < *b) {
            best = Some((rms, position));
        }
    }
    // A visible-LEO pseudorange solution is at most a few kilometres out.
    best.filter(|(rms, _)| *rms < 1.0e4).map(|(_, position)| position)
}

fn range_acceleration(
    scene: &SingleReceiverScene,
    satellite: usize,
    epoch: usize,
    receiver: &Vector3<f64>,
) -> f64 {
    let state = &scene.satellites[satellite][epoch];
    let delta = state.position_ecef - receiver;
    let range = delta.norm();
    let line_of_sight = delta / range;
    let range_rate = line_of_sight.dot(&state.velocity_ecef);
    let speed_squared = state.velocity_ecef.norm_squared();
    let radius = state.position_ecef.norm();
    let satellite_acceleration = -state.position_ecef * (EARTH_MU / radius.powi(3));
    (speed_squared - range_rate * range_rate) / range + line_of_sight.dot(&satellite_acceleration)
}

fn median(values: &mut [f64]) -> f64 {
    if values.is_empty() {
        return f64::NAN;
    }
    values.sort_by(|a, b| a.total_cmp(b));
    values[values.len() / 2]
}

/// Solve position, clock, drift and float ambiguities from the measurements.
pub fn solve_single_receiver(
    scene: &SingleReceiverScene,
    observations: &ObservationSet,
    opts: &SingleReceiverOptions,
) -> Result<SingleReceiverResult> {
    let n_sats = scene.satellites.len();
    let n_epochs = scene.epoch_times_s.len();
    let lambda = scene.wavelength_m;

    let mut loss = vec![vec![false; n_epochs]; n_sats];
    for obs in &observations.observations {
        loss[obs.satellite][obs.epoch] |= obs.loss_of_lock;
    }
    let mut arc_of = vec![vec![0usize; n_epochs]; n_sats];
    let mut arc_offsets = vec![0usize; n_sats];
    let mut total_arcs = 0usize;
    for sat in 0..n_sats {
        arc_offsets[sat] = total_arcs;
        let mut arc = 0usize;
        for epoch in 0..n_epochs {
            if epoch > 0 && loss[sat][epoch] {
                arc += 1;
            }
            arc_of[sat][epoch] = arc;
        }
        total_arcs += arc + 1;
    }
    let n_params = 5 + n_epochs + total_arcs;
    let drift_rate_index = 4 + n_epochs + total_arcs;

    let mut rng = StdRng::seed_from_u64(opts.seed ^ 0xDEAD_BEEF_CAFE_1234);
    // Cold start from the pseudoranges alone, so no a-priori position is
    // needed; the configured error is then added to exercise convergence.
    let start = cold_start_position(&scene, &observations.observations)
        .unwrap_or_else(|| Vector3::new(0.0, 0.0, 0.0));
    let guess = start
        + Vector3::new(rng.gen::<f64>(), rng.gen::<f64>(), rng.gen::<f64>()).normalize()
            * opts.initial_position_error_m;

    let mut clock = vec![0.0; n_epochs];
    for (epoch, slot) in clock.iter_mut().enumerate() {
        let mut values = Vec::with_capacity(n_sats);
        for (sat, states) in scene.satellites.iter().enumerate() {
            let state = &states[epoch];
            let range = (state.position_ecef - guess).norm();
            if let Some(obs) = observations
                .observations
                .iter()
                .find(|o| o.satellite == sat && o.epoch == epoch)
            {
                values.push((obs.pseudorange_m - range) / C + state.clock_bias_s);
            }
        }
        *slot = median(&mut values);
    }

    let mut arc_values = vec![Vec::<f64>::new(); total_arcs];
    for obs in &observations.observations {
        let index = arc_offsets[obs.satellite] + arc_of[obs.satellite][obs.epoch];
        arc_values[index].push((obs.carrier_phase_m - obs.pseudorange_m) / lambda);
    }
    let mut ambiguities = vec![0.0; total_arcs];
    for (slot, values) in ambiguities.iter_mut().zip(arc_values.iter_mut()) {
        *slot = median(values);
    }

    let mut state = DVector::<f64>::zeros(n_params);
    state[0] = guess.x;
    state[1] = guess.y;
    state[2] = guess.z;
    state[3] = 0.0;
    for (epoch, value) in clock.iter().enumerate() {
        state[4 + epoch] = *value;
    }
    for (arc, value) in ambiguities.iter().enumerate() {
        state[4 + n_epochs + arc] = *value;
    }
    state[drift_rate_index] = 0.0;

    let mut covariance = None;
    let mut converged = false;
    let mut robust_factors = vec![1.0f64; observations.observations.len()];

    for _iteration in 0..40 {
        let position = Vector3::new(state[0], state[1], state[2]);
        let drift = state[3];
        let clock_drift_rate = state[drift_rate_index];

        if opts.robust {
            for (obs_index, obs) in observations.observations.iter().enumerate() {
                let sat_state = &scene.satellites[obs.satellite][obs.epoch];
                let delta = sat_state.position_ecef - position;
                let range = delta.norm();
                let u = delta / range;
                let dt = state[4 + obs.epoch];
                let ambiguity_index =
                    4 + n_epochs + arc_offsets[obs.satellite] + arc_of[obs.satellite][obs.epoch];
                let ambiguity = state[ambiguity_index];
                let range_rate = u.dot(&sat_state.velocity_ecef);
                let pr_pred = range + C * (dt - sat_state.clock_bias_s);
                let phase_pred = range + C * (dt - sat_state.clock_bias_s) + lambda * ambiguity;
                let doppler_pred = -range_rate + C * (drift - sat_state.clock_drift_s_s);
                let rate_pred = -range_acceleration(scene, obs.satellite, obs.epoch, &position)
                    + C * clock_drift_rate;

                let z2 = ((pr_pred - obs.pseudorange_m) / opts.sigma_pseudorange_m).powi(2)
                    + ((phase_pred - obs.carrier_phase_m) / opts.sigma_carrier_m).powi(2)
                    + ((doppler_pred - obs.doppler_m_s) / opts.sigma_doppler_m_s).powi(2)
                    + ((rate_pred - obs.doppler_rate_m_s2) / opts.sigma_doppler_rate_m_s2).powi(2);
                let z = z2.sqrt();
                robust_factors[obs_index] = if z > 3.0 { 3.0 / z } else { 1.0 };
            }
        }

        let mut jtj = DMatrix::<f64>::zeros(n_params, n_params);
        let mut jtr = DVector::<f64>::zeros(n_params);

        for (obs_index, obs) in observations.observations.iter().enumerate() {
            let sat_state = &scene.satellites[obs.satellite][obs.epoch];
            let delta = sat_state.position_ecef - position;
            let range = delta.norm();
            let u = delta / range;
            let dt = state[4 + obs.epoch];
            let ambiguity_index =
                4 + n_epochs + arc_offsets[obs.satellite] + arc_of[obs.satellite][obs.epoch];
            let ambiguity = state[ambiguity_index];
            let range_rate = u.dot(&sat_state.velocity_ecef);
            let robust = robust_factors[obs_index];

            let pr_pred = range + C * (dt - sat_state.clock_bias_s);
            let phase_pred = range + C * (dt - sat_state.clock_bias_s) + lambda * ambiguity;
            let doppler_pred = -range_rate + C * (drift - sat_state.clock_drift_s_s);

            let mut accum = |residual: f64, jac: &mut dyn FnMut(&mut DVector<f64>), weight: f64| {
                let mut jacobian_row = DVector::<f64>::zeros(n_params);
                jac(&mut jacobian_row);
                let w = weight;
                for a in 0..n_params {
                    let ja = jacobian_row[a];
                    if ja == 0.0 {
                        continue;
                    }
                    jtr[a] += w * ja * residual;
                    for b in a..n_params {
                        let jb = jacobian_row[b];
                        if jb != 0.0 {
                            let value = w * ja * jb;
                            jtj[(a, b)] += value;
                            if a != b {
                                jtj[(b, a)] += value;
                            }
                        }
                    }
                }
            };

            accum(
                pr_pred - obs.pseudorange_m,
                &mut |row| {
                    row[0] = -u.x;
                    row[1] = -u.y;
                    row[2] = -u.z;
                    row[4 + obs.epoch] = C;
                },
                robust / (opts.sigma_pseudorange_m * opts.sigma_pseudorange_m),
            );
            accum(
                phase_pred - obs.carrier_phase_m,
                &mut |row| {
                    row[0] = -u.x;
                    row[1] = -u.y;
                    row[2] = -u.z;
                    row[4 + obs.epoch] = C;
                    row[ambiguity_index] = lambda;
                },
                robust / (opts.sigma_carrier_m * opts.sigma_carrier_m),
            );
            let dv = (sat_state.velocity_ecef - u * range_rate) / range;
            accum(
                doppler_pred - obs.doppler_m_s,
                &mut |row| {
                    row[0] = dv.x;
                    row[1] = dv.y;
                    row[2] = dv.z;
                    row[3] = C;
                },
                robust / (opts.sigma_doppler_m_s * opts.sigma_doppler_m_s),
            );

            let range_acceleration_value =
                range_acceleration(scene, obs.satellite, obs.epoch, &position);
            let doppler_rate_pred = -range_acceleration_value + C * clock_drift_rate;
            let step = 1.0;
            let mut derivative = Vector3::zeros();
            for axis in 0..3 {
                let mut plus = position;
                plus[axis] += step;
                let mut minus = position;
                minus[axis] -= step;
                derivative[axis] = (range_acceleration(scene, obs.satellite, obs.epoch, &plus)
                    - range_acceleration(scene, obs.satellite, obs.epoch, &minus))
                    / (2.0 * step);
            }
            accum(
                doppler_rate_pred - obs.doppler_rate_m_s2,
                &mut |row| {
                    row[0] = -derivative.x;
                    row[1] = -derivative.y;
                    row[2] = -derivative.z;
                    row[drift_rate_index] = C;
                },
                robust / (opts.sigma_doppler_rate_m_s2 * opts.sigma_doppler_rate_m_s2),
            );
        }

        for a in 0..n_params {
            jtj[(a, a)] += 1.0e-9 * jtj[(a, a)].abs().max(1.0);
        }
        let step = match jtj.clone().lu().solve(&(-jtr)) {
            Some(step) => step,
            None => break,
        };
        if !step.iter().all(|v| v.is_finite()) {
            break;
        }
        state += &step;
        if !state.iter().all(|v| v.is_finite()) {
            break;
        }

        let position_step = Vector3::new(step[0], step[1], step[2]).norm();
        let ambiguity_step = (0..total_arcs)
            .map(|arc| step[4 + n_epochs + arc].abs())
            .fold(0.0, f64::max);
        covariance = jtj.clone().lu().try_inverse();
        if position_step < 1.0e-6 && ambiguity_step < 1.0e-5 {
            converged = true;
            break;
        }
    }

    let position = Vector3::new(state[0], state[1], state[2]);
    let (lat, lon, _) =
        crate::core::coordinates::ecef_to_geodetic(position.x, position.y, position.z);
    let rot = enu_rotation(lat, lon);
    let error_ecef = position - scene.receiver_truth_ecef;
    let error_enu = rot * error_ecef;
    let error_3d = error_ecef.norm();
    let error_h = (error_enu.x * error_enu.x + error_enu.y * error_enu.y).sqrt();
    let error_v = error_enu.z.abs();

    let (sigma_h, sigma_v, sigma_3d) = match covariance.as_ref() {
        Some(cov) if cov.iter().all(|v| v.is_finite()) => {
            let cov_pos = cov.view((0, 0), (3, 3)).into_owned();
            let cov_enu = rot * cov_pos.clone() * rot.transpose();
            (
                (cov_enu[(0, 0)] + cov_enu[(1, 1)]).max(0.0).sqrt(),
                cov_enu[(2, 2)].max(0.0).sqrt(),
                (cov_pos[(0, 0)] + cov_pos[(1, 1)] + cov_pos[(2, 2)])
                    .max(0.0)
                    .sqrt(),
            )
        }
        _ => (f64::NAN, f64::NAN, f64::NAN),
    };

    let max_ambiguity_fraction = (0..total_arcs)
        .map(|arc| {
            let value = state[4 + n_epochs + arc];
            (value - value.round()).abs()
        })
        .fold(0.0, f64::max);

    let fix_status = if max_ambiguity_fraction < 0.05 {
        "float-near-integer"
    } else if max_ambiguity_fraction < 0.30 {
        "float"
    } else {
        "float-weak"
    }
    .to_string();

    let quality = if sigma_h.is_finite() && sigma_h < 0.02 && converged {
        "优"
    } else if sigma_h.is_finite() && sigma_h < 0.20 && converged {
        "良"
    } else {
        "差"
    }
    .to_string();

    let mut suggestions = Vec::new();
    if !converged {
        suggestions.push(
            "仿真解未收敛。请检查卫星数、历元数和伪距噪声；这不是实测定位。".to_string(),
        );
    }
    if sigma_h.is_finite() && sigma_h > 0.20 {
        suggestions.push(
            "形式水平精度较弱。该数值来自假定噪声，不是实测精度。".to_string(),
        );
    }
    if max_ambiguity_fraction > 0.30 {
        suggestions.push(
            "浮点模糊度离散度较大，仿真结果不能说成厘米固定解。".to_string(),
        );
    } else if max_ambiguity_fraction >= 0.05 {
        suggestions.push(
            "模糊度仍是浮点。所示精度是仿真形式精度，不是实测精度。".to_string(),
        );
    }
    if suggestions.is_empty() {
        suggestions.push(
            "仿真解已收敛。观测由同一模型生成，形式精度不是外符合实测。".to_string(),
        );
    }

    Ok(SingleReceiverResult {
        position_ecef: position,
        true_position_ecef: scene.receiver_truth_ecef,
        error_3d_m: error_3d,
        error_h_m: error_h,
        error_v_m: error_v,
        sigma_h_m: sigma_h,
        sigma_v_m: sigma_v,
        sigma_3d_m: sigma_3d,
        clock_bias_s: state[4],
        clock_drift_s_s: state[3],
        clock_drift_rate_s_s2: state[drift_rate_index],
        n_satellites: n_sats,
        n_epochs,
        converged,
        quality,
        fix_status,
        max_ambiguity_fraction,
        suggestions,
    })
}

/// Run the full simulated single-receiver pipeline.
pub fn run_single_receiver_pipeline(opts: &SingleReceiverOptions) -> Result<SingleReceiverResult> {
    let scene = generate_scene(opts)?;
    let observations = generate_observations(&scene, opts)?;
    solve_single_receiver(&scene, &observations, opts)
}
