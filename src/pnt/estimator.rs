//! Static float estimator. Only the scoring wrapper has access to simulated truth.
use super::*;
pub mod session;
mod wnbls;
use crate::core::coordinates::ecef_to_geodetic;
use anyhow::Context;
use nalgebra::{DMatrix, DVector, Matrix3};
pub use wnbls::{ClockProcess, CorrectedBatch, StaticFit};

pub(super) fn validate_broadcast(
    sats: &[Vec<SatelliteState>],
    times: &[f64],
    lambda: f64,
) -> Result<()> {
    validate_size(sats.len(), times.len())?;
    ensure!(lambda.is_finite() && lambda > 0., "invalid wavelength");
    ensure!(
        times.iter().all(|v| v.is_finite()) && times.windows(2).all(|w| w[1] > w[0]),
        "epochs must increase strictly"
    );
    let mut ids = std::collections::BTreeSet::new();
    for sat in sats {
        ensure!(
            sat.len() == times.len() && ids.insert(sat[0].id),
            "incomplete or duplicate broadcast track"
        );
        for (s, &t) in sat.iter().zip(times) {
            ensure!(
                s.id == sat[0].id
                    && s.time_s == t
                    && s.clock_bias_s.is_finite()
                    && s.clock_drift_s_s.is_finite()
                    && (1.0..1e8).contains(&s.position_ecef.norm())
                    && s.velocity_ecef.norm().is_finite(),
                "invalid or unsynchronized satellite state"
            );
        }
    }
    Ok(())
}

// Persistent biased tracks can take many more IRLS steps than isolated spikes.
const MAX_ITERATIONS: usize = 120;
const STEP_TOLERANCE: f64 = 1e-7;

struct Sample<'a> {
    sat: &'a SatelliteState,
    obs: &'a SingleObservation,
    arc: usize,
}

// The batch model assumes one observation per visible track and epoch.
// A gap breaks the ambiguity arc, even without a receiver lock flag.
struct Batch<'a> {
    epochs: Vec<Vec<Sample<'a>>>,
    arcs: usize,
    count: usize,
    lambda: f64,
}

impl<'a> Batch<'a> {
    fn new(
        sats: &'a [Vec<SatelliteState>],
        times: &[f64],
        lambda: f64,
        obs: &'a [SingleObservation],
    ) -> Result<Self> {
        validate_broadcast(sats, times, lambda)?;
        let mut grid = vec![vec![None; sats.len()]; times.len()];
        for o in obs {
            ensure!(
                o.epoch < times.len() && o.satellite < sats.len(),
                "observation index out of bounds"
            );
            ensure!(
                [
                    o.pseudorange_m,
                    o.carrier_phase_m,
                    o.doppler_m_s,
                    o.doppler_rate_m_s2
                ]
                .iter()
                .all(|v| v.is_finite()),
                "nonfinite observation"
            );
            ensure!(
                grid[o.epoch][o.satellite].replace(o).is_none(),
                "duplicate satellite/epoch"
            );
        }
        let mut active = vec![None; sats.len()];
        let mut arcs = 0;
        let mut epochs = Vec::new();
        for (e, row) in grid.into_iter().enumerate() {
            let mut samples = Vec::new();
            for (i, item) in row.into_iter().enumerate() {
                let Some(obs) = item else {
                    active[i] = None;
                    continue;
                };
                if obs.loss_of_lock {
                    active[i] = None;
                }
                let arc = *active[i].get_or_insert_with(|| {
                    arcs += 1;
                    arcs - 1
                });
                samples.push(Sample {
                    sat: &sats[i][e],
                    obs,
                    arc,
                });
            }
            ensure!(
                samples.len() >= 4,
                "epoch {e} has fewer than four observations"
            );
            epochs.push(samples);
        }
        ensure!(
            arcs + times.len() + 5 <= 1024,
            "too many ambiguity arcs for dense solver"
        );
        Ok(Self {
            epochs,
            arcs,
            count: obs.len(),
            lambda,
        })
    }

    // Project out the independent epoch clock by centering the rows. The
    // cold start now requires a 3x3 solve irrespective of the epoch count.
    fn candidate(&self, mut p: Vector3<f64>) -> Option<(f64, Vector3<f64>)> {
        let mut rows = Vec::new();
        for _ in 0..60 {
            let mut normal = Matrix3::zeros();
            let mut rhs = Vector3::zeros();
            let mut cost = 0.;
            for epoch in &self.epochs {
                rows.clear();
                let mut mean_u = Vector3::zeros();
                let mut mean_r = 0.;
                for m in epoch {
                    let delta = m.sat.position_ecef - p;
                    let range = delta.norm();
                    if !(1.0..1e8).contains(&range) {
                        return None;
                    }
                    let u = delta / range;
                    let r = range - C * m.sat.clock_bias_s - m.obs.pseudorange_m;
                    mean_u += u;
                    mean_r += r;
                    rows.push((u, r));
                }
                mean_u /= epoch.len() as f64;
                mean_r /= epoch.len() as f64;
                for &(u, r) in &rows {
                    let j = u - mean_u;
                    normal += j * j.transpose();
                    rhs += j * (r - mean_r);
                    cost += (r - mean_r).powi(2);
                }
            }
            let step = normal.cholesky()?.solve(&rhs);
            let length = step.norm();
            if !length.is_finite() {
                return None;
            }
            if length < 1e-4 {
                let rms = (cost / self.count as f64).sqrt();
                return ((EARTH_RADIUS_M - 1e5..EARTH_RADIUS_M + 2e6).contains(&p.norm())
                    && rms < 1e4)
                    .then_some((rms, p));
            }
            p += step * (1e7 / length).min(1.);
        }
        None
    }

    fn cold_start(&self) -> Option<Vector3<f64>> {
        let starts = std::iter::once(Vector3::zeros()).chain(
            self.epochs[0]
                .iter()
                .map(|m| m.sat.position_ecef.normalize() * EARTH_RADIUS_M),
        );
        starts
            .filter_map(|p| self.candidate(p))
            .min_by(|a, b| a.0.total_cmp(&b.0))
            .map(|(_, p)| p)
    }

    // In metres: xyz, drift (m/s), drift rate (m/s²), epoch clocks and
    // float phase offsets. Return seconds and cycles only at the API boundary.
    fn initial(&self, offset: Vector3<f64>) -> Result<DVector<f64>> {
        let guess = self.cold_start().context("pseudorange cold start failed")? + offset;
        let n = self.epochs.len();
        let mut x = DVector::zeros(5 + n + self.arcs);
        x.fixed_rows_mut::<3>(0).copy_from(&guess);
        let mut offsets = vec![Vec::new(); self.arcs];
        for (e, epoch) in self.epochs.iter().enumerate() {
            let mut clocks = Vec::new();
            for m in epoch {
                clocks.push(
                    m.obs.pseudorange_m - (m.sat.position_ecef - guess).norm()
                        + C * m.sat.clock_bias_s,
                );
                offsets[m.arc].push(m.obs.carrier_phase_m - m.obs.pseudorange_m);
            }
            x[5 + e] = median(&mut clocks);
        }
        for (i, arc) in offsets.iter_mut().enumerate() {
            x[5 + n + i] = median(arc);
        }
        Ok(x)
    }

    fn linearize(&self, x: &DVector<f64>, sigma: [f64; 4], robust: bool) -> Result<Normal> {
        let mut fit = Normal::new(x.len());
        let position = x.fixed_rows::<3>(0).into_owned();
        let t0 = self.epochs[0][0].sat.time_s;
        for (e, epoch) in self.epochs.iter().enumerate() {
            for m in epoch {
                let s = m.sat;
                let t = s.time_s - t0;
                let (r, u, rate, gd, acc, ga) = kinematics(s, position);
                ensure!((1.0..1e8).contains(&r), "invalid geometric range");
                let c = 5 + e;
                let a = 5 + self.epochs.len() + m.arc;
                let pr = r + x[c] - C * s.clock_bias_s;
                let residual = [
                    pr - m.obs.pseudorange_m,
                    pr + x[a] - m.obs.carrier_phase_m,
                    -rate - x[3] - t * x[4] + C * s.clock_drift_s_s - m.obs.doppler_m_s,
                    -acc - x[4] - m.obs.doppler_rate_m_s2,
                ];
                let mut z2 = 0.;
                for i in 0..4 {
                    z2 += (residual[i] / sigma[i]).powi(2);
                    fit.squares[i] += residual[i].powi(2);
                }
                ensure!(z2.is_finite(), "invalid normalized residual");
                let w = if robust && z2 > 9. {
                    fit.downweighted += 1;
                    3. / z2.sqrt()
                } else {
                    1.
                };
                let mut add = |i: usize, g: Vector3<f64>, extra: &[(usize, f64)]| {
                    fit.add(g, extra, residual[i], w / sigma[i].powi(2));
                };
                add(0, -u, &[(c, 1.)]);
                add(1, -u, &[(c, 1.), (a, 1.)]);
                add(2, gd, &[(3, -1.), (4, -t)]);
                add(3, ga, &[(4, -1.)]);
            }
        }
        Ok(fit)
    }

    fn estimate(&self, offset: Vector3<f64>, sigma: [f64; 4], robust: bool) -> Result<Estimate> {
        let mut x = self.initial(offset)?;
        for iterations in 1..=MAX_ITERATIONS {
            let fit = self.linearize(&x, sigma, robust)?;
            let (step, cov) = fit.solve()?;
            // Report the current linearization, never an inverse carried over
            // from a previous iterate or a regularized optimization matrix.
            if step.amax() < STEP_TOLERANCE {
                return Ok(Estimate {
                    x,
                    cov,
                    diagnostics: FitDiagnostics {
                        iterations,
                        observations: self.count,
                        arcs: self.arcs,
                        automatic_splits: 0,
                        sigma_scale: 1.,
                        phase_trend: None,
                        drift_warning: false,
                        degrees_of_freedom: 4 * self.count - fit.rhs.len(),
                        downweighted_blocks: fit.downweighted,
                        rms: fit.squares.map(|v| (v / self.count as f64).sqrt()),
                    },
                });
            }
            x += step;
        }
        anyhow::bail!("joint fit did not converge in {MAX_ITERATIONS} iterations")
    }
}

fn median(values: &mut [f64]) -> f64 {
    values.sort_by(f64::total_cmp);
    let n = values.len();
    (values[(n - 1) / 2] + values[n / 2]) / 2.
}

struct Estimate {
    x: DVector<f64>,
    cov: Matrix3<f64>,
    diagnostics: FitDiagnostics,
}

struct Normal {
    h: DMatrix<f64>,
    rhs: DVector<f64>,
    downweighted: usize,
    squares: [f64; 4],
}

impl Normal {
    fn new(n: usize) -> Self {
        Self {
            h: DMatrix::zeros(n, n),
            rhs: DVector::zeros(n),
            downweighted: 0,
            squares: [0.; 4],
        }
    }
    fn add(&mut self, g: Vector3<f64>, extra: &[(usize, f64)], residual: f64, w: f64) {
        let xyz = [(0, g.x), (1, g.y), (2, g.z)];
        let row = xyz.iter().chain(extra);
        for &(i, gi) in row.clone() {
            self.rhs[i] -= w * gi * residual;
            for &(j, gj) in row.clone() {
                if i >= j {
                    self.h[(i, j)] += w * gi * gj;
                }
            }
        }
    }

    fn solve(&self) -> Result<(DVector<f64>, Matrix3<f64>)> {
        let scale = self.h.diagonal().map(|v| 1. / v.sqrt());
        ensure!(
            scale.iter().all(|v| v.is_finite() && *v > 0.),
            "unobservable parameter"
        );
        let mut h = self.h.clone();
        for j in 0..h.ncols() {
            for i in j..h.nrows() {
                h[(i, j)] *= scale[i] * scale[j];
            }
        }
        let l = h.cholesky().context("rank-deficient geometry")?;
        ensure!(
            l.l_dirty().diagonal().iter().all(|v| *v > 1e-6),
            "ill-conditioned geometry"
        );
        let step = l
            .solve(&self.rhs.component_mul(&scale))
            .component_mul(&scale);
        ensure!(step.iter().all(|v| v.is_finite()), "nonfinite update");
        let mut cov = Matrix3::zeros();
        if step.amax() < STEP_TOLERANCE {
            // Only the first three inverse columns are required.
            let cols = l.solve(&DMatrix::identity(scale.len(), 3));
            for i in 0..3 {
                for j in 0..3 {
                    cov[(i, j)] = cols[(i, j)] * scale[i] * scale[j];
                }
            }
            ensure!(
                cov.iter().all(|x| x.is_finite()) && cov.cholesky().is_some(),
                "invalid covariance"
            );
        }
        Ok((step, cov))
    }
}

pub fn cold_start_position(
    scene: &SingleReceiverScene,
    observations: &[SingleObservation],
) -> Option<Vector3<f64>> {
    Batch::new(
        &scene.satellites,
        &scene.epoch_times_s,
        scene.wavelength_m,
        observations,
    )
    .ok()?
    .cold_start()
}

fn project_covariance(
    position: Vector3<f64>,
    cov: Matrix3<f64>,
) -> Result<(Matrix3<f64>, Matrix3<f64>, HorizontalEllipse)> {
    let (lat, lon, _) = ecef_to_geodetic(position.x, position.y, position.z);
    let rot = enu_rotation(lat, lon);
    let enu = rot * cov * rot.transpose();
    let (ee, nn, en) = (enu[(0, 0)], enu[(1, 1)], 0.5 * (enu[(0, 1)] + enu[(1, 0)]));
    let major = 0.5 * (ee + nn + (ee - nn).hypot(2. * en));
    let det = ee * nn - en * en;
    ensure!(det > 0. && enu[(2, 2)] > 0., "invalid ENU covariance");
    let horizontal = HorizontalEllipse {
        east_var_m2: ee,
        north_var_m2: nn,
        east_north_cov_m2: en,
        major95_m: (CHI2_95_2D * major).sqrt(),
        minor95_m: (CHI2_95_2D * det / major).sqrt(),
        angle_deg: (0.5 * (2. * en).atan2(ee - nn))
            .to_degrees()
            .rem_euclid(180.),
    };
    Ok((rot, enu, horizontal))
}

pub fn solve_single_receiver(
    scene: &SingleReceiverScene,
    observations: &ObservationSet,
    opts: &SingleReceiverOptions,
) -> Result<SingleReceiverResult> {
    opts.validate_fit()?;
    let mut data = Batch::new(
        &scene.satellites,
        &scene.epoch_times_s,
        scene.wavelength_m,
        &observations.observations,
    )?;
    let mut rng = StdRng::seed_from_u64(opts.seed ^ 0xDEAD_BEEF_CAFE_1234);
    let offset = Vector3::new(rng.gen::<f64>(), rng.gen::<f64>(), rng.gen::<f64>()).normalize()
        * opts.initial_position_error_m;
    let Estimate {
        x,
        cov,
        diagnostics,
    } = if let Some(clock) = opts.clock_process {
        data.estimate_clock_batch(offset, opts.sigmas(), opts.robust, clock)?
    } else {
        data.estimate(offset, opts.sigmas(), opts.robust)?
    };
    let position = x.fixed_rows::<3>(0).into_owned();
    let (rot, enu, horizontal) = project_covariance(position, cov)?;
    let HorizontalEllipse {
        east_var_m2: ee,
        north_var_m2: nn,
        east_north_cov_m2: en,
        ..
    } = horizontal;
    let det = ee * nn - en * en;
    let sigma_h = (ee + nn).sqrt();
    let n_epochs = data.epochs.len();
    let frac = x
        .iter()
        .skip(5 + n_epochs)
        .map(|m| {
            let n = m / data.lambda;
            (n - n.round()).abs()
        })
        .fold(0., f64::max);
    // Legacy labels are descriptive heuristics only, never an integer fix.
    let fix_status = if frac < 0.05 {
        "float-near-integer"
    } else if frac < 0.3 {
        "float"
    } else {
        "float-weak"
    };
    let quality = if diagnostics.drift_warning {
        "相位趋势异常"
    } else if sigma_h < 0.02 {
        "优"
    } else if sigma_h < 0.2 {
        "良"
    } else {
        "差"
    };

    // Simulation scoring begins here. Biases, ambiguity truth and receiver
    // truth are absent from Batch, including cold starts and weights.
    let error = rot * (position - scene.receiver_truth_ecef);
    let nees = (nn * error.x.powi(2) - 2. * en * error.x * error.y + ee * error.y.powi(2)) / det;
    ensure!(
        nees.is_finite() && error.norm().is_finite(),
        "invalid scoring truth"
    );
    Ok(SingleReceiverResult {
        position_ecef: position,
        true_position_ecef: scene.receiver_truth_ecef,
        error_3d_m: error.norm(),
        error_h_m: error.x.hypot(error.y),
        error_v_m: error.z.abs(),
        sigma_h_m: sigma_h,
        sigma_v_m: enu[(2, 2)].sqrt(),
        sigma_3d_m: cov.trace().sqrt(),
        horizontal,
        error_enu_m: error,
        horizontal_nees: nees,
        diagnostics,
        clock_bias_s: x[5] / C,
        clock_drift_s_s: x[3] / C,
        clock_drift_rate_s_s2: x[4] / C,
        n_satellites: scene.satellites.len(),
        n_epochs,
        converged: true,
        quality: quality.into(),
        fix_status: fix_status.into(),
        max_ambiguity_fraction: frac,
        suggestions: if opts.clock_process.is_some() {
            vec!["弧段偏差浮点解。钟差以参考弧段为基准，不能用于绝对授时。".into()]
        } else {
            vec!["合成观测，浮点解。形式协方差取决于噪声假设，需用独立数据验证覆盖率。".into()]
        },
    })
}

pub(super) fn validate_complete(scene: &SingleReceiverScene, obs: &ObservationSet) -> Result<()> {
    let batch = Batch::new(
        &scene.satellites,
        &scene.epoch_times_s,
        scene.wavelength_m,
        &obs.observations,
    )?;
    ensure!(
        batch.count == scene.satellites.len() * batch.epochs.len(),
        "synthetic harness requires complete samples"
    );
    Ok(())
}
