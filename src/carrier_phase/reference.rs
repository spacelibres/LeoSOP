//! Shared reference satellite. Inputs are pre-reference independent variances.
//! Q = diag(v_i) + v_ref 11ᵀ. No general correlated covariance is assumed.
use super::CycleCandidates;
use anyhow::{ensure, Result};

/// The noise of a common reference is a single nuisance parameter t in cycles.
/// For residuals d, minimize t²/v_ref + sum((d_i-t)²/v_i) directly to avoid
/// subtracting nearly equal quadratic forms.
struct Profile {
    weights: Vec<f64>,
    reference_weight: f64,
    total: f64,
    residual: Vec<f64>,
}

impl Profile {
    fn score(&self, changes: &[i8]) -> Result<f64> {
        let d = |i: usize| self.residual[i] - f64::from(changes[i]);
        let t = self
            .weights
            .iter()
            .enumerate()
            .map(|(i, w)| w * d(i))
            .sum::<f64>()
            / self.total;
        let mut score = self.reference_weight * t * t;
        for (i, w) in self.weights.iter().enumerate() {
            let e = d(i) - t;
            score += w * e * e;
        }
        ensure!(
            score.is_finite() && (score > 0. || (0..changes.len()).all(|i| d(i) == 0.)),
            "reference score out of range"
        );
        Ok(score)
    }
}

/// Return the first two distinct integer vectors, including tied scores.
/// This search only applies to channels sharing a single reference.
pub fn rank_shared_cycles(
    x: &[f64],
    variance: &[f64],
    reference_variance: f64,
) -> Result<CycleCandidates> {
    let n = x.len();
    ensure!(
        n == variance.len() && (1..=64).contains(&n),
        "expected 1–64 target channels and one pre-reference variance per target"
    );
    ensure!(
        x.iter().all(|x| x.abs() < (1_u64 << 52) as f64),
        "invalid or unresolved cycles"
    );
    ensure!(
        variance
            .iter()
            .chain([&reference_variance])
            .all(|v| v.is_finite() && *v > 0.),
        "independent target and reference variances must be positive"
    );
    let weights: Vec<_> = variance.iter().map(|v| v.recip()).collect();
    let reference_weight = reference_variance.recip();
    let total = reference_weight + weights.iter().sum::<f64>();
    ensure!(
        total.is_finite() && total > 0.,
        "reference precision out of range"
    );
    let model = Profile {
        weights,
        reference_weight,
        total,
        residual: x.iter().map(|x| x - x.round()).collect(),
    };
    let mut order: Vec<_> = (0..n).collect();
    order.sort_by(|&i, &j| model.residual[i].total_cmp(&model.residual[j]));

    // For |t|>1, moving t toward zero by one or two cycles and shifting
    // all labels in tandem gives TWO strictly cheaper distinct alternatives.
    // In [-1,1] the rounding events are r_i-1/2 then r_i+1/2, each group
    // sorted by r_i. Even simultaneous events retain both bordering cells.
    let mut offsets = vec![1_i8; n];
    let mut best = (f64::INFINITY, Vec::new());
    let mut second = (f64::INFINITY, Vec::new());
    let mut visit = |v: &[i8]| -> Result<()> {
        if v == best.1 || v == second.1 {
            return Ok(());
        }
        let score = model.score(v)?;
        if score < best.0 {
            second = std::mem::replace(&mut best, (score, v.to_vec()));
        } else if score < second.0 {
            second = (score, v.to_vec());
        }
        Ok(())
    };
    for step in 0..=2 * n {
        if step > 0 {
            offsets[order[(step - 1) % n]] -= 1;
        }
        // At fixed t the model separates. The runner-up is reachable by
        // one adjacent step (phase_vector_bound and phase_vector_witness).
        visit(&offsets)?;
        for i in 0..n {
            offsets[i] -= 1;
            visit(&offsets)?;
            offsets[i] += 2;
            visit(&offsets)?;
            offsets[i] -= 1;
        }
    }
    let labels = |v: &[i8]| {
        x.iter()
            .zip(v)
            .map(|(x, d)| x.round() as i64 + i64::from(*d))
            .collect()
    };
    ensure!(
        second.0.is_finite() && second.0 > 0.,
        "missing second candidate"
    );
    let ratio = if best.0 == 0. {
        None
    } else {
        let r = second.0 / best.0;
        ensure!(r.is_finite(), "reference ratio overflow");
        // A numerically unresolved split must not pass a near-one threshold.
        Some(if r - 1. <= 64. * n as f64 * f64::EPSILON {
            1.
        } else {
            r
        })
    };
    Ok(CycleCandidates {
        best: labels(&best.1),
        second: labels(&second.1),
        best_score: best.0,
        second_score: second.0,
        ratio,
    })
}
