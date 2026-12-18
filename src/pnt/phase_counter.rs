//! Continuous carrier-phase counter.
//!
//! The pilot harness measures wrapped phase independently at each epoch. This
//! module carries the phase across a high-rate synthetic grid: predict with
//! Doppler, then choose the integer cycle nearest to the wrapped measurement.
//! It validates the counter algorithm; it does not yet consume the pilot IQ at
//! the high rate.

use anyhow::Result;
use rand::rngs::StdRng;
use rand::SeedableRng;
use rand_distr::{Distribution, Normal};

use crate::core::C;
use crate::pnt::{ObservationSet, SingleReceiverScene};

#[derive(Debug, Clone)]
pub struct PhaseCounterOptions {
    pub sample_interval_s: f64,
    pub phase_noise_m: f64,
}

impl Default for PhaseCounterOptions {
    fn default() -> Self {
        Self {
            sample_interval_s: 1.0e-3,
            phase_noise_m: 1.0e-3,
        }
    }
}

#[derive(Debug, Clone)]
pub struct PhaseCounterResult {
    /// Tracked phase at the epoch times, indexed as [satellite][epoch].
    pub tracked_phase_m: Vec<Vec<f64>>,
    /// Maximum deviation from the truth after removing the common integer offset.
    pub max_error_m: f64,
    pub samples: usize,
}

fn wrap(value: f64, lambda: f64) -> f64 {
    let mut out = value % lambda;
    if out > lambda / 2.0 {
        out -= lambda;
    }
    if out < -lambda / 2.0 {
        out += lambda;
    }
    out
}

/// Track phase on a high-rate grid using Doppler prediction and wrapped phase.
pub fn track_phase(
    scene: &SingleReceiverScene,
    observations: &ObservationSet,
    opts: &PhaseCounterOptions,
) -> Result<PhaseCounterResult> {
    super::estimator::validate_complete(scene, observations)?;
    let lambda = scene.wavelength_m;
    let n_epochs = scene.epoch_times_s.len();
    let n_sats = scene.satellites.len();
    anyhow::ensure!(
        opts.sample_interval_s.is_finite()
            && opts.sample_interval_s > 0.
            && opts.phase_noise_m.is_finite()
            && opts.phase_noise_m >= 0.,
        "invalid phase counter sampling"
    );
    let dt = scene.epoch_times_s[1] - scene.epoch_times_s[0];
    anyhow::ensure!(
        scene
            .epoch_times_s
            .windows(2)
            .all(|w| (w[1] - w[0] - dt).abs() <= dt * 1e-8)
            && dt / opts.sample_interval_s <= 1e7 / n_epochs as f64,
        "phase counter needs a uniform bounded grid"
    );
    let substeps = (dt / opts.sample_interval_s).round().max(1.0) as usize;
    let sample_dt = dt / substeps as f64;
    let total = (n_epochs - 1) * substeps + 1;
    let mut rng = StdRng::seed_from_u64(0x51A7_C0DE_2026);
    let normal = Normal::new(0.0, 1.0).unwrap();

    let mut tracked = vec![vec![0.0; n_epochs]; n_sats];
    let mut max_error = 0.0f64;

    for sat in 0..n_sats {
        let states = &scene.satellites[sat];
        let mut doppler_at_epochs = vec![0.0; n_epochs];
        for obs in &observations.observations {
            if obs.satellite == sat {
                doppler_at_epochs[obs.epoch] = obs.doppler_m_s;
            }
        }

        let mut phase_est = 0.0;
        let mut previous_doppler = doppler_at_epochs[0];
        let mut truth_at_epochs = Vec::with_capacity(n_epochs);
        let mut tracked_at_epochs = Vec::with_capacity(n_epochs);

        for sample in 0..total {
            let t_rel = sample as f64 * sample_dt;
            let e0 = ((t_rel / dt).floor() as usize).min(n_epochs - 1);
            let e1 = (e0 + 1).min(n_epochs - 1);
            let frac = if e0 == e1 {
                0.0
            } else {
                (t_rel - e0 as f64 * dt) / dt
            };
            let position =
                states[e0].position_ecef * (1.0 - frac) + states[e1].position_ecef * frac;
            let sat_clock = states[e0].clock_bias_s * (1.0 - frac) + states[e1].clock_bias_s * frac;
            let range = (position - scene.receiver_truth_ecef).norm();
            let receiver_clock = observations.receiver_clock_bias_s
                + observations.receiver_clock_drift_s_s * t_rel
                + 0.5 * observations.receiver_clock_drift_rate_s_s2 * t_rel * t_rel;
            let truth = range + C * (receiver_clock - sat_clock);
            let measured = wrap(truth + normal.sample(&mut rng) * opts.phase_noise_m, lambda);

            if sample == 0 {
                phase_est = measured;
            } else {
                let predicted = phase_est - previous_doppler * sample_dt;
                let cycles = ((predicted - measured) / lambda).round();
                phase_est = measured + cycles * lambda;
            }
            previous_doppler = doppler_at_epochs[e0] * (1.0 - frac) + doppler_at_epochs[e1] * frac;

            if sample % substeps == 0 {
                let epoch = sample / substeps;
                truth_at_epochs.push(truth);
                tracked_at_epochs.push(phase_est);
                tracked[sat][epoch] = phase_est;
            }
        }

        let mut offsets: Vec<f64> = tracked_at_epochs
            .iter()
            .zip(truth_at_epochs.iter())
            .map(|(tracked, truth)| tracked - truth)
            .collect();
        offsets.sort_by(|a, b| a.total_cmp(b));
        let offset = offsets[offsets.len() / 2];
        for (tracked, truth) in tracked_at_epochs.iter().zip(truth_at_epochs.iter()) {
            max_error = max_error.max((tracked - truth - offset).abs());
        }
    }

    Ok(PhaseCounterResult {
        tracked_phase_m: tracked,
        max_error_m: max_error,
        samples: total,
    })
}
