//! Phase-2 pilot IQ harness.
//!
//! This module closes the loop from a synthetic multi-tone pilot waveform back
//! to carrier phase and Doppler measurements. It is deliberately a pilot-tone
//! model, not the Starlink OFDM/Code 5 waveform: the goal is to exercise the
//! measurement extraction and the estimator, not to claim a real decoder.

use anyhow::Result;
use num_complex::Complex;
use rand::rngs::StdRng;
use rand::SeedableRng;
use rand_distr::{Distribution, Normal};
use rustfft::FftPlanner;

use crate::pnt::{ObservationSet, SingleObservation, SingleReceiverOptions, SingleReceiverScene};

#[derive(Debug, Clone)]
pub struct PilotIqOptions {
    pub sample_rate_hz: f64,
    pub duration_s: f64,
    pub snr_db: f64,
    pub tone_base_hz: f64,
    pub tone_spacing_hz: f64,
}

impl Default for PilotIqOptions {
    fn default() -> Self {
        Self {
            sample_rate_hz: 10.0e6,
            duration_s: 1.0e-3,
            snr_db: 25.0,
            tone_base_hz: 3.0e5,
            tone_spacing_hz: 5.0e5,
        }
    }
}

fn wrap_pi(mut value: f64) -> f64 {
    while value > std::f64::consts::PI {
        value -= 2.0 * std::f64::consts::PI;
    }
    while value < -std::f64::consts::PI {
        value += 2.0 * std::f64::consts::PI;
    }
    value
}

/// Replace synthetic phase/Doppler with values extracted from a pilot waveform.
pub fn extract_observations(
    scene: &SingleReceiverScene,
    observations: &ObservationSet,
    opts: &SingleReceiverOptions,
    iq: &PilotIqOptions,
) -> Result<ObservationSet> {
    super::estimator::validate_complete(scene, observations)?;
    let lambda = scene.wavelength_m;
    anyhow::ensure!(
        iq.sample_rate_hz > 0.
            && iq.duration_s > 0.
            && iq.snr_db.is_finite()
            && iq.tone_base_hz > 1.8e5
            && iq.tone_spacing_hz > 3.6e5
            && iq.tone_base_hz + iq.tone_spacing_hz * (scene.satellites.len() - 1) as f64 + 1.8e5
                < iq.sample_rate_hz,
        "invalid sampling or overlapping pilot search windows"
    );
    let n = (iq.duration_s * iq.sample_rate_hz).round() as usize;
    anyhow::ensure!(
        (256..=4_194_304).contains(&n),
        "pilot window needs 256 to 4194304 samples"
    );
    let nfft = n.next_power_of_two();
    let mut planner = FftPlanner::<f64>::new();
    let fft = planner.plan_fft_forward(nfft);
    let mut rng = StdRng::seed_from_u64(opts.seed ^ 0xC0DE_5EED_2026);
    let normal = Normal::new(0.0, 1.0).unwrap();
    let noise_sigma = 10.0f64.powf(-iq.snr_db / 20.0);

    let mut extracted = Vec::with_capacity(observations.observations.len());
    let n_epochs = observations
        .observations
        .iter()
        .map(|o| o.epoch)
        .max()
        .unwrap_or(0)
        + 1;
    let mut by_epoch: Vec<Vec<&SingleObservation>> = vec![Vec::new(); n_epochs];
    for obs in &observations.observations {
        by_epoch[obs.epoch].push(obs);
    }

    for epoch_obs in by_epoch {
        let mut signal = vec![Complex::new(0.0, 0.0); n];
        for obs in &epoch_obs {
            let tone = iq.tone_base_hz + iq.tone_spacing_hz * obs.satellite as f64;
            let fd = obs.doppler_m_s / lambda;
            let phase = -2.0 * std::f64::consts::PI * (obs.carrier_phase_m / lambda);
            for (index, sample) in signal.iter_mut().enumerate() {
                let t = index as f64 / iq.sample_rate_hz;
                let angle = phase + 2.0 * std::f64::consts::PI * (tone + fd) * t;
                *sample += Complex::from_polar(1.0, angle);
            }
        }
        for sample in signal.iter_mut() {
            *sample += Complex::new(
                normal.sample(&mut rng) * noise_sigma,
                normal.sample(&mut rng) * noise_sigma,
            );
        }

        let mut buffer = vec![Complex::new(0.0, 0.0); nfft];
        buffer[..n].copy_from_slice(&signal);
        fft.process(&mut buffer);
        let magnitude: Vec<f64> = buffer.iter().map(|z| z.norm()).collect();

        for obs in epoch_obs {
            let tone = iq.tone_base_hz + iq.tone_spacing_hz * obs.satellite as f64;
            let expected = tone * nfft as f64 / iq.sample_rate_hz;
            let search = (1.8e5 * nfft as f64 / iq.sample_rate_hz).ceil() as isize;
            let lo = (expected as isize - search).max(1) as usize;
            let hi = (expected as isize + search).min(nfft as isize - 2) as usize;
            anyhow::ensure!(
                lo <= hi && lo > 0 && hi + 1 < nfft,
                "empty pilot search window"
            );
            let mut peak = lo;
            for index in lo..=hi {
                if magnitude[index] > magnitude[peak] {
                    peak = index;
                }
            }
            let y0 = magnitude[peak - 1];
            let y1 = magnitude[peak];
            let y2 = magnitude[peak + 1];
            let denom = y0 - 2.0 * y1 + y2;
            let delta = if denom.abs() > 1e-30 {
                (0.5 * (y0 - y2) / denom).clamp(-0.5, 0.5)
            } else {
                0.0
            };
            let f_est = (peak as f64 + delta) * iq.sample_rate_hz / nfft as f64;
            let bin_freq = peak as f64 * iq.sample_rate_hz / nfft as f64;
            let phase = buffer[peak].arg()
                - std::f64::consts::PI * (f_est - bin_freq) * (n - 1) as f64 / iq.sample_rate_hz;
            let phase = wrap_pi(phase);
            let phase_m = -wrap_pi(phase) / (2.0 * std::f64::consts::PI) * lambda;
            let doppler_hz = f_est - tone;

            extracted.push(SingleObservation {
                satellite: obs.satellite,
                epoch: obs.epoch,
                pseudorange_m: obs.pseudorange_m,
                carrier_phase_m: phase_m,
                doppler_m_s: doppler_hz * lambda,
                doppler_rate_m_s2: obs.doppler_rate_m_s2,
                loss_of_lock: obs.loss_of_lock,
            });
        }
    }

    Ok(ObservationSet {
        observations: extracted,
        true_ambiguities_cycles: observations.true_ambiguities_cycles.clone(),
        receiver_clock_bias_s: observations.receiver_clock_bias_s,
        receiver_clock_drift_s_s: observations.receiver_clock_drift_s_s,
        receiver_clock_drift_rate_s_s2: observations.receiver_clock_drift_rate_s_s2,
    })
}
