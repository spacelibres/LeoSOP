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

use anyhow::{ensure, Result};
use nalgebra::{Rotation3, Unit, Vector3};
use rand::rngs::StdRng;
use rand::{Rng, SeedableRng};
use rand_distr::{Distribution, Normal};

mod estimator;
pub use estimator::session;
pub use estimator::{
    cold_start_position, solve_single_receiver, ClockProcess, CorrectedBatch, StaticFit,
};
pub mod data_audit;
pub mod experiment;
pub mod phase_counter;
pub mod pilot;

use crate::core::coordinates::{enu_rotation, geodetic_to_ecef};
use crate::core::{
    C, EARTH_MU, EARTH_RADIUS_M, EARTH_ROTATION_RATE, KU_WAVELENGTH_M, LEO_ALTITUDE_M,
};

/// One self-contained broadcast state (what Code 5 would carry).
#[derive(Clone, Debug, serde::Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
pub struct SatelliteState {
    pub id: usize,
    pub time_s: f64,
    #[serde(with = "xyz")]
    pub position_ecef: Vector3<f64>,
    #[serde(with = "xyz")]
    pub velocity_ecef: Vector3<f64>,
    pub clock_bias_s: f64,
    pub clock_drift_s_s: f64,
}

mod xyz {
    use super::Vector3;
    use serde::{Deserialize, Deserializer, Serialize, Serializer};
    pub fn serialize<S: Serializer>(v: &Vector3<f64>, s: S) -> Result<S::Ok, S::Error> {
        [v.x, v.y, v.z].serialize(s)
    }
    pub fn deserialize<'de, D: Deserializer<'de>>(d: D) -> Result<Vector3<f64>, D::Error> {
        <[f64; 3]>::deserialize(d).map(Vector3::from)
    }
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
#[derive(Clone, Debug, serde::Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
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
    /// Huber re-weighting of each standardized four-channel block.
    pub robust: bool,
    /// Estimate a stochastic two-state clock plus relative range biases per arc.
    pub clock_process: Option<ClockProcess>,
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
            clock_process: None,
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
    /// Square root of the horizontal covariance trace (DRMS).
    pub sigma_h_m: f64,
    pub horizontal: HorizontalEllipse,
    pub error_enu_m: Vector3<f64>,
    pub horizontal_nees: f64,
    pub diagnostics: FitDiagnostics,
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

/// 95th percentile of chi squared with two degrees of freedom, -2 ln(0.05).
pub const CHI2_95_2D: f64 = 5.991_464_547_107_982;

#[derive(Debug, Clone, serde::Serialize)]
pub struct HorizontalEllipse {
    pub east_var_m2: f64,
    pub north_var_m2: f64,
    pub east_north_cov_m2: f64,
    pub major95_m: f64,
    pub minor95_m: f64,
    /// Counterclockwise from east towards north, modulo 180 degrees.
    pub angle_deg: f64,
}

#[derive(Debug, Clone, serde::Serialize)]
pub struct FitDiagnostics {
    pub iterations: usize,
    pub observations: usize,
    pub arcs: usize,
    /// Continuity breaks inferred without receiver flags.
    pub automatic_splits: usize,
    /// Multiplier on the four observation standard deviations.
    pub sigma_scale: f64,
    /// Largest absolute standardized phase trend. Absent for the baseline.
    pub phase_trend: Option<f64>,
    pub drift_warning: bool,
    pub degrees_of_freedom: usize,
    pub downweighted_blocks: usize,
    /// Unweighted post-fit residual RMS, in the four native units.
    pub rms: [f64; 4],
}

impl SingleReceiverOptions {
    fn sigmas(&self) -> [f64; 4] {
        [
            self.sigma_pseudorange_m,
            self.sigma_carrier_m,
            self.sigma_doppler_m_s,
            self.sigma_doppler_rate_m_s2,
        ]
    }
    fn validate_fit(&self) -> Result<()> {
        ensure!(
            self.sigmas().iter().all(|&x| x.is_finite() && x > 0.),
            "noise standard deviations must be positive and finite"
        );
        ensure!(
            self.initial_position_error_m.is_finite() && self.initial_position_error_m >= 0.,
            "invalid initial offset"
        );
        Ok(())
    }
    pub fn validate(&self) -> Result<()> {
        self.validate_fit()?;
        validate_size(self.n_satellites, self.n_epochs)?;
        ensure!(
            (-90.0..=90.0).contains(&self.rover_lat)
                && (-180.0..=180.0).contains(&self.rover_lon)
                && (-10000.0..=100000.0).contains(&self.rover_alt),
            "invalid ground station coordinates"
        );
        ensure!(
            self.epoch_interval_s > 0.
                && (self.epoch_interval_s * self.n_epochs as f64).is_finite(),
            "invalid epoch interval"
        );
        if let Some(slip) = self.cycle_slip {
            ensure!(
                slip.satellite < self.n_satellites && (1..self.n_epochs).contains(&slip.epoch),
                "invalid cycle slip index"
            );
        }
        Ok(())
    }
}

fn validate_size(sats: usize, epochs: usize) -> Result<()> {
    ensure!(
        (4..=128).contains(&sats) && (2..=900).contains(&epochs) && sats + epochs <= 1019,
        "batch requires 4–128 satellites and 2–900 epochs (at most 1024 parameters)"
    );
    Ok(())
}

/// Instantaneous, static ECEF observer. Two-body gravity in a rotating frame.
/// The simulation and fit deliberately share this idealized force model.
fn kinematics(
    s: &SatelliteState,
    receiver: Vector3<f64>,
) -> (f64, Vector3<f64>, f64, Vector3<f64>, f64, Vector3<f64>) {
    let d = s.position_ecef - receiver;
    let r = d.norm();
    let u = d / r;
    let v = s.velocity_ecef;
    let rate = u.dot(&v);
    let w = Vector3::z() * EARTH_ROTATION_RATE;
    let a = -s.position_ecef * (EARTH_MU / s.position_ecef.norm().powi(3))
        - 2. * w.cross(&v)
        - w.cross(&w.cross(&s.position_ecef));
    let transverse = v - u * rate;
    let curvature = transverse.norm_squared() / r;
    let acceleration = curvature + u.dot(&a);
    // Gradients of -range rate and -range acceleration w.r.t. receiver position.
    let grad_d = transverse / r;
    let grad_a = (a - u * acceleration - 2. * rate * grad_d) / r;
    (r, u, rate, grad_d, acceleration, grad_a)
}

/// Build a synthetic constellation and a static receiver.
pub fn generate_scene(opts: &SingleReceiverOptions) -> Result<SingleReceiverScene> {
    opts.validate()?;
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
        // Intersect the ray from the WGS84 site with the circular orbit shell.
        let direction = enu.transpose() * direction_enu;
        let along = receiver.dot(&direction);
        let range = (along * along + orbit_radius.powi(2) - receiver.norm_squared()).sqrt() - along;
        let position0 = receiver + direction * range;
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
            let inertial = rotation * position0;
            let earth = Rotation3::from_axis_angle(&Vector3::z_axis(), -EARTH_ROTATION_RATE * t);
            let position = earth * inertial;
            let velocity = earth * (normal.cross(&inertial) * omega)
                - EARTH_ROTATION_RATE * Vector3::z().cross(&position);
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
    opts.validate_fit()?;
    estimator::validate_broadcast(&scene.satellites, &scene.epoch_times_s, scene.wavelength_m)?;
    ensure!(
        scene.receiver_truth_ecef.iter().all(|v| v.is_finite()),
        "invalid simulation truth"
    );
    if let Some(slip) = opts.cycle_slip {
        ensure!(
            slip.satellite < scene.satellites.len()
                && (1..scene.epoch_times_s.len()).contains(&slip.epoch),
            "invalid cycle slip"
        );
    }
    let mut rng = StdRng::seed_from_u64(opts.seed ^ 0x5A5A_1234_9E37_79B9);
    let normal = Normal::new(0.0, 1.0).unwrap();
    let receiver_clock_bias = rng.gen_range(-5.0e-6..5.0e-6);
    let receiver_clock_drift = rng.gen_range(-1.0e-9..1.0e-9);
    let receiver_clock_drift_rate = rng.gen_range(-1.0e-12..1.0e-12);

    let n_sats = scene.satellites.len();
    let true_ambiguities: Vec<i64> = (0..n_sats).map(|_| rng.gen_range(0i64..2000i64)).collect();

    let mut observations = Vec::with_capacity(n_sats * scene.epoch_times_s.len());
    for (epoch, &t) in scene.epoch_times_s.iter().enumerate() {
        let elapsed = t - scene.epoch_times_s[0];
        let receiver_clock = receiver_clock_bias
            + elapsed * (receiver_clock_drift + 0.5 * elapsed * receiver_clock_drift_rate);
        for (sat, states) in scene.satellites.iter().enumerate() {
            let state = &states[epoch];
            let (range, _, range_rate, _, range_acceleration, _) =
                kinematics(state, scene.receiver_truth_ecef);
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
                - C * (receiver_clock_drift + receiver_clock_drift_rate * elapsed
                    - state.clock_drift_s_s)
                + normal.sample(&mut rng) * opts.sigma_doppler_m_s;

            let doppler_rate = -range_acceleration - C * receiver_clock_drift_rate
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

/// Run the full simulated single-receiver pipeline.
pub fn run_single_receiver_pipeline(opts: &SingleReceiverOptions) -> Result<SingleReceiverResult> {
    let scene = generate_scene(opts)?;
    let observations = generate_observations(&scene, opts)?;
    solve_single_receiver(&scene, &observations, opts)
}
