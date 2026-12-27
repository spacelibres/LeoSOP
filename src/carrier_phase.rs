//! Carrier-phase ambiguity resolution for Ku-band LEO-PNT.
//!

use anyhow::{ensure, Result};
use nalgebra::DMatrix;
use rand::rngs::StdRng;
use rand::{Rng, SeedableRng};
use rand_distr::StandardNormal;
use serde::{Deserialize, Serialize};

pub mod origin;
pub mod reference;
#[cfg(feature = "replay")]
pub mod replay;

pub const C_LIGHT: f64 = 299_792_458.0;
pub const KU_FREQ_HZ: f64 = 11.325e9;
pub const LAMBDA_KU: f64 = C_LIGHT / KU_FREQ_HZ; // ~26.5 mm

#[derive(Debug, Clone)]
pub struct AmbiguityState {
    pub float_ambiguities: Vec<f64>,
    pub covariance: DMatrix<f64>,
    pub fixed_ambiguities: Option<Vec<i64>>,
    pub n_ambiguities: usize,
    pub ratio_test: f64,
    pub success: bool,
    pub n_fixed: usize,
    pub satellite_pairs: Vec<(usize, usize)>,
}

/// Single-difference carrier phases (reference satellite removed).
pub fn compute_dd_carrier_phase(carrier_phases_cycles: &[f64], ref_sat_index: usize) -> Vec<f64> {
    let reference = carrier_phases_cycles[ref_sat_index];
    carrier_phases_cycles
        .iter()
        .enumerate()
        .filter(|(i, _)| *i != ref_sat_index)
        .map(|(_, v)| v - reference)
        .collect()
}

/// Float solution under independent differences. Invalid data return an
/// empty solution rather than silently pairing only a prefix.
pub fn float_solution(
    dd_phases: &[f64],
    dd_ranges_m: &[f64],
    phase_sigma_cycles: f64,
) -> (Vec<f64>, DMatrix<f64>) {
    let n = dd_phases.len();
    if n != dd_ranges_m.len()
        || !phase_sigma_cycles.is_finite()
        || phase_sigma_cycles <= 0.
        || !dd_phases.iter().chain(dd_ranges_m).all(|v| v.is_finite())
    {
        return (vec![], DMatrix::zeros(0, 0));
    }
    let float_n: Vec<f64> = (0..n)
        .map(|i| dd_phases[i] - dd_ranges_m[i] / LAMBDA_KU)
        .collect();
    let q = DMatrix::identity(n, n) * (2.0 * phase_sigma_cycles * phase_sigma_cycles);
    (float_n, q)
}

/// Integer decorrelation (Gram-Schmidt style Z-transform).
pub fn lambda_decorrelation(q: &DMatrix<f64>) -> (DMatrix<f64>, DMatrix<f64>) {
    let n = q.nrows();
    let mut z = DMatrix::<f64>::identity(n, n);

    let chol = match q.clone().cholesky() {
        Some(c) => c,
        None => return (z, q.clone()),
    };
    let mut l = chol.l();

    for i in (1..n).rev() {
        for j in (0..i).rev() {
            let denom = l[(j, j)];
            if denom.abs() < 1e-30 {
                continue;
            }
            let mu = (l[(i, j)] / denom).round();
            if mu != 0.0 {
                for k in 0..=j {
                    l[(i, k)] -= mu * l[(j, k)];
                }
                for k in 0..n {
                    z[(i, k)] -= mu * z[(j, k)];
                }
            }
        }
    }

    let q_z = &z * q * z.transpose();
    (z, q_z)
}

/// Two distinct integer candidates for independent carrier channels.
/// Scores are sums of squared residuals divided by variance (dimensionless).
#[derive(Debug, Serialize)]
pub struct CycleCandidates {
    pub best: Vec<i64>,
    pub second: Vec<i64>,
    pub best_score: f64,
    pub second_score: f64,
    /// None only for zero best score. Never replace a tie with a worse candidate.
    pub ratio: Option<f64>,
}

impl CycleCandidates {
    fn passes(&self, threshold: f64) -> bool {
        threshold.is_finite()
            && threshold > 1.
            && self.second_score > self.best_score
            && self.ratio.is_none_or(|r| r >= threshold)
    }

    // Existing Rust and WASM simulation interfaces carry a finite scalar.
    fn legacy_ratio(&self) -> f64 {
        self.ratio.unwrap_or(f64::MAX)
    }
}

/// Positive diagonal covariance only. For a rounded residual r, changing
/// the integer toward the float costs (1 - 2|r|)/variance. All other
/// changes cost at least this much and the per-channel costs add.
/// See LeoSOP.phase_vector_bound and LeoSOP.phase_vector_witness.
pub fn rank_independent_cycles(
    float_cycles: &[f64],
    variance_cycles2: &[f64],
) -> Result<CycleCandidates> {
    ensure!(
        !float_cycles.is_empty() && float_cycles.len() == variance_cycles2.len(),
        "expected one positive variance per carrier channel"
    );
    let mut best = Vec::with_capacity(float_cycles.len());
    let mut best_score = 0.;
    let mut gap = f64::INFINITY;
    let mut change = (0, 0);
    for (i, (&x, &variance)) in float_cycles.iter().zip(variance_cycles2).enumerate() {
        // Above this range even half-cycle steps become unrepresentable.
        ensure!(
            x.abs() < (1_u64 << 52) as f64,
            "invalid or unresolved cycle count at channel {i}"
        );
        ensure!(
            variance.is_finite() && variance > 0.,
            "invalid variance at channel {i}"
        );
        let n = x.round();
        let r = x - n;
        let cost = r * r / variance;
        let extra = (1. - 2. * r.abs()) / variance;
        ensure!(
            cost.is_finite()
                && (cost > 0. || r == 0.)
                && extra.is_finite()
                && (extra > 0. || r.abs() == 0.5),
            "cycle score out of range at channel {i}"
        );
        best_score += cost;
        best.push(n as i64);
        if extra < gap {
            gap = extra;
            change = (i, if r >= 0. { 1 } else { -1 });
        }
    }
    let mut second = best.clone();
    second[change.0] += change.1;
    let second_score = best_score + gap;
    ensure!(
        second_score.is_finite() && second_score > 0.,
        "invalid second score"
    );
    let ratio = if best_score == 0. {
        None
    } else {
        let r = second_score / best_score;
        ensure!(r.is_finite(), "cycle ratio overflow");
        Some(r)
    };
    Ok(CycleCandidates {
        best,
        second,
        best_score,
        second_score,
        ratio,
    })
}

/// Caller-supplied independent estimate of one ambiguity in the same cycle datum.
/// The bound must be a hard absolute bound, not a standard deviation.
#[derive(Debug, Clone, Copy, Deserialize)]
#[cfg_attr(feature = "mcp", derive(schemars::JsonSchema))]
#[serde(deny_unknown_fields)]
pub struct CycleAnchor {
    pub center_cycles: f64,
    pub max_error_cycles: f64,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AnchorStatus {
    Missing,
    Conflict,
    Consistent,
}

#[derive(Debug, Serialize)]
pub struct PhaseAudit {
    pub candidates: CycleCandidates,
    pub ratio_passed: bool,
    pub anchor_status: AnchorStatus,
    pub conflicting_channels: Vec<usize>,
    /// Conditional on independent references and valid error bounds. No field claim.
    pub anchored_candidate: Option<Vec<i64>>,
    pub local_reset: Option<origin::OriginReport>,
    /// This software never authenticates the physical absolute phase origin.
    pub absolute_integer_origin_verified: bool,
}

/// Check a candidate against independent references. Consistency does not
/// establish the provenance of the references or the validity of their bounds.
pub fn audit_phase(
    float_cycles: &[f64],
    variance_cycles2: &[f64],
    ratio_threshold: f64,
    anchors: Option<&[CycleAnchor]>,
) -> Result<PhaseAudit> {
    audit_phase_model(
        float_cycles,
        variance_cycles2,
        None,
        ratio_threshold,
        anchors,
    )
}

/// Variances are always the independent terms. With a shared reference,
/// its variance contributes once to every diagonal AND off-diagonal.
pub fn audit_phase_model(
    float_cycles: &[f64],
    variance_cycles2: &[f64],
    reference_variance_cycles2: Option<f64>,
    ratio_threshold: f64,
    anchors: Option<&[CycleAnchor]>,
) -> Result<PhaseAudit> {
    audit_observation(
        float_cycles,
        variance_cycles2,
        reference_variance_cycles2,
        ratio_threshold,
        anchors,
        None,
    )
}

/// A supplied counter record is an additional veto. It cannot substitute
/// for independent physical bounds on the propagation ambiguities.
pub fn audit_observation(
    float_cycles: &[f64],
    variance_cycles2: &[f64],
    reference_variance_cycles2: Option<f64>,
    ratio_threshold: f64,
    anchors: Option<&[CycleAnchor]>,
    origin: Option<&origin::OriginEvidence>,
) -> Result<PhaseAudit> {
    ensure!(
        ratio_threshold.is_finite() && ratio_threshold > 1.,
        "ratio threshold must exceed one"
    );
    let candidates = match reference_variance_cycles2 {
        Some(v) => reference::rank_shared_cycles(float_cycles, variance_cycles2, v)?,
        None => rank_independent_cycles(float_cycles, variance_cycles2)?,
    };
    let ratio_passed = candidates.passes(ratio_threshold);
    let mut conflicting_channels = Vec::new();
    let anchor_status = if let Some(anchors) = anchors {
        ensure!(
            anchors.len() == float_cycles.len(),
            "provide one independent anchor per channel"
        );
        for (i, (a, &n)) in anchors.iter().zip(&candidates.best).enumerate() {
            ensure!(
                a.center_cycles.is_finite() && (0.0..0.5).contains(&a.max_error_cycles),
                "anchor {i} needs a finite center and a hard bound in [0, 0.5) cycles"
            );
            if (n as f64 - a.center_cycles).abs() > a.max_error_cycles {
                conflicting_channels.push(i);
            }
        }
        if conflicting_channels.is_empty() {
            AnchorStatus::Consistent
        } else {
            AnchorStatus::Conflict
        }
    } else {
        AnchorStatus::Missing
    };
    let local_reset = origin
        .map(|e| origin::check_origin(e, float_cycles.len(), reference_variance_cycles2.is_some()))
        .transpose()?;
    let anchored_candidate = (ratio_passed
        && matches!(anchor_status, AnchorStatus::Consistent)
        && local_reset
            .as_ref()
            .is_none_or(|r| r.local_reset_consistent))
    .then(|| candidates.best.clone());
    Ok(PhaseAudit {
        candidates,
        ratio_passed,
        anchor_status,
        conflicting_channels,
        anchored_candidate,
        local_reset,
        absolute_integer_origin_verified: false,
    })
}

/// Legacy two-candidate interface. A correlated covariance is outside this
/// model. Unsupported or invalid input returns no candidates and ratio zero.
pub fn lambda_search(
    float_n: &[f64],
    q_n: &DMatrix<f64>,
    n_candidates: usize,
) -> (Vec<i64>, Vec<i64>, f64) {
    let n = float_n.len();
    if n_candidates != 2
        || q_n.shape() != (n, n)
        || (0..n).any(|i| (0..n).any(|j| i != j && q_n[(i, j)] != 0.))
    {
        return (vec![], vec![], 0.);
    }
    match rank_independent_cycles(float_n, q_n.diagonal().as_slice()) {
        Ok(c) => {
            let ratio = c.legacy_ratio();
            (c.best, c.second, ratio)
        }
        Err(_) => (vec![], vec![], 0.),
    }
}

/// Relative candidate acceptance only. This compatibility interface has
/// no independent origin information. Use audit_phase for the separate gate.
pub fn resolve_ambiguities(
    dd_phases: &[f64],
    dd_ranges_m: &[f64],
    phase_sigma_cycles: f64,
    ratio_threshold: f64,
    satellite_pairs: Option<Vec<(usize, usize)>>,
) -> AmbiguityState {
    let n = dd_phases.len();
    let (float_n, q_n) = float_solution(dd_phases, dd_ranges_m, phase_sigma_cycles);
    let ranked = rank_independent_cycles(&float_n, q_n.diagonal().as_slice()).ok();
    let ratio = ranked.as_ref().map_or(0., CycleCandidates::legacy_ratio);
    let fixed_ambiguities = ranked
        .filter(|c| {
            c.passes(ratio_threshold) && satellite_pairs.as_ref().is_none_or(|p| p.len() == n)
        })
        .map(|c| c.best);
    let success = fixed_ambiguities.is_some();
    let n_fixed = fixed_ambiguities.as_ref().map_or(0, Vec::len);

    AmbiguityState {
        float_ambiguities: float_n,
        covariance: q_n,
        fixed_ambiguities,
        n_ambiguities: n,
        ratio_test: ratio,
        success,
        n_fixed,
        satellite_pairs: satellite_pairs.unwrap_or_else(|| (0..n).map(|i| (0, i + 1)).collect()),
    }
}

/// Apply resolved ambiguities: corrected range = (phi - N) * lambda.
pub fn apply_ambiguity_correction(dd_phases: &[f64], ambiguities: &[i64]) -> Vec<f64> {
    dd_phases
        .iter()
        .zip(ambiguities.iter())
        .map(|(p, n)| (p - *n as f64) * LAMBDA_KU)
        .collect()
}

/// Multi-epoch float solution by stacking observations.
pub fn multi_epoch_float(
    dd_phases_epochs: &[Vec<f64>],
    dd_ranges_epochs: &[Vec<f64>],
    phase_sigma_cycles: f64,
) -> (Vec<f64>, DMatrix<f64>) {
    let n_epochs = dd_phases_epochs.len();
    if n_epochs == 0
        || n_epochs != dd_ranges_epochs.len()
        || !phase_sigma_cycles.is_finite()
        || phase_sigma_cycles <= 0.
    {
        return (Vec::new(), DMatrix::zeros(0, 0));
    }
    let m = dd_phases_epochs[0].len();

    let mut sums = vec![0.0f64; m];
    for k in 0..n_epochs {
        if dd_phases_epochs[k].len() != m || dd_ranges_epochs[k].len() != m {
            return (vec![], DMatrix::zeros(0, 0));
        }
        for d in 0..m {
            sums[d] += dd_phases_epochs[k][d] - dd_ranges_epochs[k][d] / LAMBDA_KU;
            if !sums[d].is_finite() {
                return (vec![], DMatrix::zeros(0, 0));
            }
        }
    }
    let float_n: Vec<f64> = sums.iter().map(|s| s / n_epochs as f64).collect();
    let q =
        DMatrix::identity(m, m) * (2.0 * phase_sigma_cycles * phase_sigma_cycles / n_epochs as f64);
    (float_n, q)
}

pub struct AmbiguitySimulation {
    pub n_sats: usize,
    pub n_epochs: usize,
    pub n_dd: usize,
    pub true_ambiguities: Vec<i64>,
    pub single_success: bool,
    pub single_correct: bool,
    pub single_ratio: f64,
    pub single_n_fixed: usize,
    pub multi_success: bool,
    pub multi_correct: bool,
    pub multi_ratio: f64,
    pub multi_float_residual_rms: f64,
    pub wavelength_mm: f64,
}

/// Simulate ambiguity resolution with a known integer truth.
pub fn simulate_ambiguity_resolution(
    n_sats: usize,
    n_epochs: usize,
    phase_sigma_cycles: f64,
    seed: u64,
) -> Result<AmbiguitySimulation> {
    let mut rng = StdRng::seed_from_u64(seed);
    let n_dd = n_sats.saturating_sub(1);
    if n_dd == 0 {
        anyhow::bail!("need at least 2 satellites");
    }
    ensure!(
        n_epochs > 0 && phase_sigma_cycles > 0. && phase_sigma_cycles.is_finite(),
        "need a positive epoch count and positive finite phase noise"
    );

    let true_n: Vec<i64> = (0..n_dd).map(|_| rng.gen_range(-1000i64..1000)).collect();
    let base_ranges: Vec<f64> = (0..n_dd).map(|_| rng.gen_range(1e3..1e5)).collect();

    let mut dd_phases_all: Vec<Vec<f64>> = Vec::with_capacity(n_epochs);
    let mut dd_ranges_all: Vec<Vec<f64>> = Vec::with_capacity(n_epochs);

    for epoch in 0..n_epochs {
        let mut phases = Vec::with_capacity(n_dd);
        let mut ranges = Vec::with_capacity(n_dd);
        for d in 0..n_dd {
            let range_change = 100.0 * epoch as f64 * rng.sample::<f64, _>(StandardNormal);
            let r = base_ranges[d] + range_change;
            let phase = r / LAMBDA_KU
                + true_n[d] as f64
                + rng.sample::<f64, _>(StandardNormal)
                    * phase_sigma_cycles
                    * std::f64::consts::SQRT_2;
            ranges.push(r);
            phases.push(phase);
        }
        dd_phases_all.push(phases);
        dd_ranges_all.push(ranges);
    }

    let last = n_epochs - 1;
    let single = resolve_ambiguities(
        &dd_phases_all[last],
        &dd_ranges_all[last],
        phase_sigma_cycles,
        3.0,
        None,
    );
    let single_correct = single
        .fixed_ambiguities
        .as_ref()
        .map(|v| v == &true_n)
        .unwrap_or(false);

    let (float_n, q_n) = multi_epoch_float(&dd_phases_all, &dd_ranges_all, phase_sigma_cycles);
    let ranked = rank_independent_cycles(&float_n, q_n.diagonal().as_slice())?;
    let ratio = ranked.legacy_ratio();
    let multi_success = ranked.passes(3.0);
    let multi_correct = multi_success && ranked.best == true_n;
    let residual_rms = (float_n
        .iter()
        .zip(true_n.iter())
        .map(|(f, n)| (f - *n as f64).powi(2))
        .sum::<f64>()
        / n_dd as f64)
        .sqrt();

    Ok(AmbiguitySimulation {
        n_sats,
        n_epochs,
        n_dd,
        true_ambiguities: true_n,
        single_success: single.success,
        single_correct,
        single_ratio: single.ratio_test,
        single_n_fixed: single.n_fixed,
        multi_success,
        multi_correct,
        multi_ratio: ratio,
        multi_float_residual_rms: residual_rms,
        wavelength_mm: LAMBDA_KU * 1000.0,
    })
}
