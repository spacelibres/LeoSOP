//! Stochastic clock batch. Inspired by Morgan et al. arXiv:2611.13655 §VII.
//! Simultaneous tracks here have separate unknown range offsets. The clock
//! process is common to all of them. No independent beam corrections are assumed.
use super::*;
use nalgebra::{Matrix2, Vector2};
use serde::{Deserialize, Serialize};

/// Continuous process noise intensities in range units. The default values
/// are design assumptions for simulation, not a measured oscillator spectrum.
#[derive(Debug, Clone, Copy, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ClockProcess {
    pub bias_psd_m2_s: f64,
    pub drift_psd_m2_s3: f64,
    /// Add one relative delay slope per non-reference arc.
    #[serde(default)]
    pub arc_drift: bool,
}
impl Default for ClockProcess {
    fn default() -> Self {
        Self {
            bias_psd_m2_s: 1e-6,
            drift_psd_m2_s3: 2.5e-7,
            arc_drift: false,
        }
    }
}
impl ClockProcess {
    fn check(self) -> Result<()> {
        ensure!(
            [self.bias_psd_m2_s, self.drift_psd_m2_s3]
                .iter()
                .all(|v| v.is_finite() && *v > 0.),
            "invalid clock spectral density"
        );
        Ok(())
    }
    // Independent conditional bias and drift innovations after whitening.
    fn variances(self, dt: f64) -> [f64; 2] {
        [
            self.bias_psd_m2_s * dt + self.drift_psd_m2_s3 * dt.powi(3) / 12.,
            self.drift_psd_m2_s3 * dt,
        ]
    }
}

/// Preprocessed measurements in the model's common receive-time ECEF frame.
/// The caller supplies consistent orbit, clock and propagation corrections.
#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CorrectedBatch {
    pub epoch_times_s: Vec<f64>,
    pub wavelength_m: f64,
    pub satellites: Vec<Vec<SatelliteState>>,
    pub observations: Vec<SingleObservation>,
    pub sigma: [f64; 4],
    pub clock: ClockProcess,
    pub robust: bool,
}

#[derive(Debug, Serialize)]
pub struct StaticFit {
    pub position_ecef_m: [f64; 3],
    pub horizontal: HorizontalEllipse,
    pub sigma_up_m: f64,
    pub relative_clock_bias_s: f64,
    pub reference_satellite_id: usize,
    pub reference_arc_start_epoch: usize,
    pub clock_drift_s_s: f64,
    pub relative_drift: bool,
    pub diagnostics: FitDiagnostics,
}

impl CorrectedBatch {
    pub fn solve(&self) -> Result<StaticFit> {
        let mut data = Batch::new(
            &self.satellites,
            &self.epoch_times_s,
            self.wavelength_m,
            &self.observations,
        )?;
        let Estimate {
            x,
            cov,
            diagnostics,
        } = data.estimate_clock_batch(Vector3::zeros(), self.sigma, self.robust, self.clock)?;
        let pos = x.fixed_rows::<3>(0).into_owned();
        let (_, enu, horizontal) = project_covariance(pos, cov)?;
        let reference = data
            .epochs
            .iter()
            .flatten()
            .find(|m| m.arc == 0)
            .context("no clock reference")?;
        Ok(StaticFit {
            position_ecef_m: pos.into(),
            horizontal,
            sigma_up_m: enu[(2, 2)].sqrt(),
            relative_clock_bias_s: x[5] / C,
            reference_satellite_id: reference.sat.id,
            reference_arc_start_epoch: reference.obs.epoch,
            clock_drift_s_s: x[3] / C,
            relative_drift: self.clock.arc_drift,
            diagnostics,
        })
    }
}

// Cubic Hermite integral of D = -dL/dt. Test *increments*, not proximity
// to an integer. This resets both code and phase offsets without fixing cycles.
fn innovations(prev: &Sample, now: &Sample, sigma: [f64; 4], clock: ClockProcess) -> [f64; 2] {
    let dt = now.sat.time_s - prev.sat.time_s;
    let (a, b) = (prev.obs, now.obs);
    let integral = 0.5 * dt * (a.doppler_m_s + b.doppler_m_s)
        + dt.powi(2) * (a.doppler_rate_m_s2 - b.doppler_rate_m_s2) / 12.;
    let shared = clock.variances(dt)[0]
        + (dt * sigma[2]).powi(2) / 2.
        + (dt.powi(2) * sigma[3]).powi(2) / 72.;
    let jumps = [
        b.pseudorange_m - a.pseudorange_m + integral,
        b.carrier_phase_m - a.carrier_phase_m + integral,
    ];
    std::array::from_fn(|i| jumps[i] / (2. * sigma[i].powi(2) + shared).sqrt())
}

// Per-epoch diagonal and upper off-diagonal blocks of the clock information
// matrix, its coupling to global parameters, and the local right hand side.
#[derive(Clone)]
struct ClockBlock {
    diag: Matrix2<f64>,
    next: Matrix2<f64>,
    cross: DMatrix<f64>,
    rhs: Vector2<f64>,
}

impl ClockBlock {
    fn empty(n: usize) -> Self {
        Self {
            diag: Matrix2::zeros(),
            next: Matrix2::zeros(),
            cross: DMatrix::zeros(2, n),
            rhs: Vector2::zeros(),
        }
    }
    fn observe(&mut self, j: Vector2<f64>, residual: f64, w: f64) {
        self.diag += j * j.transpose() * w;
        self.rhs -= j * (w * residual);
    }
}

struct System {
    global: Normal,
    epochs: Vec<ClockBlock>,
}

impl System {
    // Whiten the two-state clock process exactly. Subtract dt/2 times
    // the drift innovation from the ordinary bias innovation. This removes
    // Q_bd = q_d dt^2/2 while retaining the constant acceleration g.
    fn link(
        &mut self,
        k: usize,
        dt: f64,
        clock: ClockProcess,
        prev: Vector2<f64>,
        curr: Vector2<f64>,
        g: f64,
    ) {
        let [vb, vd] = clock.variances(dt);
        let left = [Vector2::new(-1., -dt / 2.), Vector2::new(0., -1.)];
        let right = [Vector2::new(1., -dt / 2.), Vector2::new(0., 1.)];
        let weights = [1. / vb, 1. / vd];
        let (past, future) = self.epochs.split_at_mut(k);
        let (a, b) = (&mut past[k - 1], &mut future[0]);
        for i in 0..2 {
            let (l, r, w) = (left[i], right[i], weights[i]);
            let dg = if i == 1 { -dt } else { 0. };
            let residual = l.dot(&prev) + r.dot(&curr) + dg * g;
            a.observe(l, residual, w);
            b.observe(r, residual, w);
            a.next += l * r.transpose() * w;
            if i == 1 {
                self.global.add(Vector3::zeros(), &[(3, dg)], residual, w);
                a.cross[(1, 3)] -= w * dg;
                b.cross[(1, 3)] += w * dg;
            }
        }
    }

    // Eliminate 2x2 blocks along the Markov chain. Keep the full Schur
    // complement to marginalize clock uncertainty in the reported ellipse.
    fn solve(mut self) -> Result<(DVector<f64>, Matrix3<f64>)> {
        let n = self.global.rhs.len();
        for k in 0..self.epochs.len() {
            let (past, future) = self.epochs.split_at_mut(k + 1);
            let current = &mut past[k];
            let inv = current
                .diag
                .cholesky()
                .context("singular clock trajectory")?
                .inverse();
            let z = inv * current.rhs;
            let upper = inv * current.next;
            let coupling = inv * &current.cross;
            for i in 0..n {
                let col = current.cross.column(i);
                self.global.rhs[i] -= col.dot(&z);
                for j in 0..=i {
                    self.global.h[(i, j)] -= col.dot(&coupling.column(j));
                }
            }
            if let Some(next) = future.first_mut() {
                next.diag -= current.next.transpose() * upper;
                next.rhs -= current.next.transpose() * z;
                next.cross -= current.next.transpose() * &coupling;
            }
            current.rhs = z;
            current.next = upper;
            current.cross.copy_from(&coupling);
        }
        let (global, cov) = self.global.solve()?;
        let mut step = DVector::zeros(n + 2 * self.epochs.len());
        step.rows_mut(0, n).copy_from(&global);
        let mut next = Vector2::zeros();
        for (k, current) in self.epochs.iter().enumerate().rev() {
            next = current.rhs - current.next * next - &current.cross * &global;
            step.fixed_rows_mut::<2>(n + 2 * k).copy_from(&next);
        }
        ensure!(step.iter().all(|v| v.is_finite()), "invalid clock update");
        Ok((step, cov))
    }
}

impl Batch<'_> {
    fn global_size(&self, clock: ClockProcess) -> usize {
        3 + 2 * self.arcs + if clock.arc_drift { self.arcs - 1 } else { 0 }
    }

    // [phase, constant range, linear range]. Only the latter two have a
    // clock gauge. Both are zero on the reference arc. D is negative rate.
    fn range_parameters(
        &self,
        m: &Sample,
        x: &DVector<f64>,
        clock: ClockProcess,
    ) -> (f64, f64, [(usize, f64); 3], usize) {
        let t = m.sat.time_s - self.epochs[0][0].sat.time_s;
        let b = 3 + self.arcs + m.arc;
        let v = b + self.arcs - 1;
        let terms = [(4 + m.arc, 1.), (b, 1.), (v, t)];
        if m.arc == 0 {
            (0., 0., terms, 1)
        } else if clock.arc_drift {
            (x[b] + t * x[v], x[v], terms, 3)
        } else {
            (x[b], 0., terms, 2)
        }
    }

    // Under a common observation scale error the median absolute normalized
    // innovation estimates 0.67449 sigma. Never reduce declared uncertainties.
    fn noise_scale(&self, sigma: [f64; 4], clock: ClockProcess) -> Result<f64> {
        let mut values = Vec::with_capacity(2 * self.count);
        for pair in self.epochs.windows(2) {
            let (prev, curr) = (&pair[0], &pair[1]);
            let dt = curr[0].sat.time_s - prev[0].sat.time_s;
            ensure!(
                (1e-5..=0.500000001).contains(&dt),
                "clock batch requires 10 us to 0.5 s spacing"
            );
            for m in curr {
                if let Ok(i) = prev.binary_search_by_key(&m.obs.satellite, |v| v.obs.satellite) {
                    if prev[i].arc == m.arc {
                        values.extend(innovations(&prev[i], m, sigma, clock).map(f64::abs));
                    }
                }
            }
        }
        if values.len() < 64 {
            return Ok(1.);
        }
        let scale = median(&mut values) / 0.6744897501960817;
        ensure!(scale.is_finite(), "invalid increment scale");
        Ok(scale.max(1.))
    }

    // Project phase residuals onto a centered time ramp separately by arc.
    // This is a diagnostic only, never evidence of integrity on its own.
    fn phase_trend(&self, x: &DVector<f64>, sigma_l: f64, clock: ClockProcess) -> f64 {
        let n = self.global_size(clock);
        let pos = x.fixed_rows::<3>(0).into_owned();
        let mut arcs = vec![[0.; 5]; self.arcs];
        for (k, epoch) in self.epochs.iter().enumerate() {
            for m in epoch {
                let (bias, _, _, _) = self.range_parameters(m, x, clock);
                let phase = (m.sat.position_ecef - pos).norm() + x[n + 2 * k]
                    - C * m.sat.clock_bias_s
                    + bias
                    + x[4 + m.arc];
                let [count, mean_t, mean_y, tt, ty] = &mut arcs[m.arc];
                let t = m.sat.time_s - self.epochs[0][0].sat.time_s;
                let y = phase - m.obs.carrier_phase_m;
                *count += 1.;
                let dt = t - *mean_t;
                *mean_t += dt / *count;
                *mean_y += (y - *mean_y) / *count;
                *tt += dt * (t - *mean_t);
                *ty += dt * (y - *mean_y);
            }
        }
        arcs.iter()
            .filter(|a| a[3] > 0.)
            .map(|a| a[4].abs() / (sigma_l * a[3].sqrt()))
            .fold(0., f64::max)
    }

    fn segment(&mut self, sigma: [f64; 4], clock: ClockProcess) -> Result<usize> {
        let original = self.arcs;
        let mut mapping: Vec<usize> = (0..original).collect();
        for k in 1..self.epochs.len() {
            let (past, future) = self.epochs.split_at_mut(k);
            let prev = &past[k - 1];
            let curr = &mut future[0];
            for m in curr {
                let arc = m.arc;
                if let Ok(i) = prev.binary_search_by_key(&m.obs.satellite, |v| v.obs.satellite) {
                    if prev[i].arc == mapping[arc]
                        && innovations(&prev[i], m, sigma, clock)
                            .iter()
                            .any(|v| v.abs() > 6.)
                    {
                        mapping[arc] = self.arcs;
                        self.arcs += 1;
                    }
                }
                m.arc = mapping[arc];
            }
        }
        ensure!(
            self.arcs <= 128,
            "more than 128 arcs: check lock, clock and units"
        );
        // One gauge freedom b_k + h, B_a - h. Reference the longest arc.
        let mut lengths = vec![0; self.arcs];
        for m in self.epochs.iter().flatten() {
            lengths[m.arc] += 1;
        }
        let reference = (0..self.arcs).max_by_key(|&i| lengths[i]).unwrap();
        for m in self.epochs.iter_mut().flatten() {
            if m.arc == reference {
                m.arc = 0;
            } else if m.arc == 0 {
                m.arc = reference;
            }
        }
        Ok(self.arcs - original)
    }

    fn build_system(
        &self,
        x: &DVector<f64>,
        sigma: [f64; 4],
        robust: bool,
        clock: ClockProcess,
    ) -> Result<System> {
        // Global parameters: position, g, float L-P offsets, arc biases
        // excluding the reference. Local parameters: (bias, drift) per epoch.
        let n = self.global_size(clock);
        let pos = x.fixed_rows::<3>(0).into_owned();
        let mut sys = System {
            global: Normal::new(n),
            epochs: vec![ClockBlock::empty(n); self.epochs.len()],
        };
        for (k, epoch) in self.epochs.iter().enumerate() {
            let local = x.fixed_rows::<2>(n + 2 * k).into_owned();
            if k > 0 {
                let dt = epoch[0].sat.time_s - self.epochs[k - 1][0].sat.time_s;
                sys.link(
                    k,
                    dt,
                    clock,
                    x.fixed_rows::<2>(n + 2 * k - 2).into_owned(),
                    local,
                    x[3],
                );
            }
            let block = &mut sys.epochs[k];
            for m in epoch {
                let s = m.sat;
                let a = 4 + m.arc;
                let (bias, drift, terms, end) = self.range_parameters(m, x, clock);
                let (r, u, rate, gd, acc, ga) = kinematics(s, pos);
                ensure!((1.0..1e8).contains(&r), "invalid geometric range");
                let pr = r + local.x - C * s.clock_bias_s + bias;
                let residual = [
                    pr - m.obs.pseudorange_m,
                    pr + x[a] - m.obs.carrier_phase_m,
                    -rate - local.y - drift + C * s.clock_drift_s_s - m.obs.doppler_m_s,
                    -acc - x[3] - m.obs.doppler_rate_m_s2,
                ];
                let mut z2 = 0.;
                for i in 0..4 {
                    sys.global.squares[i] += residual[i].powi(2);
                    z2 += (residual[i] / sigma[i]).powi(2);
                }
                ensure!(z2.is_finite(), "invalid observation residual");
                let weight = if robust && z2 > 9. {
                    sys.global.downweighted += 1;
                    3. / z2.sqrt()
                } else {
                    1.
                };
                let mut row =
                    |i: usize, grad: Vector3<f64>, extra: &[(usize, f64)], j: Vector2<f64>| {
                        let w = weight / sigma[i].powi(2);
                        sys.global.add(grad, extra, residual[i], w);
                        block.observe(j, residual[i], w);
                        let xyz = [(0, grad.x), (1, grad.y), (2, grad.z)];
                        for &(col, v) in xyz.iter().chain(extra) {
                            block.cross[(0, col)] += j.x * w * v;
                            block.cross[(1, col)] += j.y * w * v;
                        }
                    };
                row(0, -u, &terms[1..end], Vector2::x());
                row(1, -u, &terms[..end], Vector2::x());
                let slope = [(terms[2].0, -1.)];
                row(2, gd, &slope[..usize::from(end == 3)], -Vector2::y());
                row(3, ga, &[(3, -1.)], Vector2::zeros());
            }
        }
        Ok(sys)
    }

    pub(super) fn estimate_clock_batch(
        &mut self,
        offset: Vector3<f64>,
        sigma: [f64; 4],
        robust: bool,
        clock: ClockProcess,
    ) -> Result<Estimate> {
        clock.check()?;
        ensure!(
            sigma.iter().all(|v| v.is_finite() && *v > 0.),
            "invalid observation sigma"
        );
        let sigma_scale = self.noise_scale(sigma, clock)?;
        let sigma = sigma.map(|s| s * sigma_scale);
        let automatic_splits = self.segment(sigma, clock)?;
        let epochs = self.epochs.len();
        let n = self.global_size(clock);
        let mut legacy = self.initial(offset)?;
        let mut x = DVector::zeros(n + 2 * epochs);
        x.rows_mut(0, 3).copy_from(&legacy.rows(0, 3));
        x.rows_mut(4, self.arcs)
            .copy_from(&legacy.rows(5 + epochs, self.arcs));
        for k in 0..epochs {
            x[n + 2 * k] = legacy[5 + k];
        }
        for iterations in 1..=MAX_ITERATIONS {
            let sys = self.build_system(&x, sigma, robust, clock)?;
            let mut diagnostics = FitDiagnostics {
                iterations,
                observations: self.count,
                arcs: self.arcs,
                automatic_splits,
                sigma_scale,
                phase_trend: None,
                drift_warning: false,
                degrees_of_freedom: 4 * self.count + 2 * (epochs - 1) - x.len(),
                downweighted_blocks: sys.global.downweighted,
                rms: sys.global.squares.map(|v| (v / self.count as f64).sqrt()),
            };
            let (step, cov) = sys.solve()?;
            if step.amax() < STEP_TOLERANCE {
                let trend = self.phase_trend(&x, sigma[1], clock);
                ensure!(trend.is_finite(), "invalid phase trend");
                diagnostics.phase_trend = Some(trend);
                diagnostics.drift_warning = trend > 6.;
                legacy.rows_mut(0, 3).copy_from(&x.rows(0, 3));
                legacy[3] = x[n + 1];
                legacy[4] = x[3];
                for k in 0..epochs {
                    legacy[5 + k] = x[n + 2 * k];
                }
                legacy
                    .rows_mut(5 + epochs, self.arcs)
                    .copy_from(&x.rows(4, self.arcs));
                return Ok(Estimate {
                    x: legacy,
                    cov,
                    diagnostics,
                });
            }
            x += step;
        }
        anyhow::bail!("clock batch did not converge in {MAX_ITERATIONS} iterations")
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use nalgebra::Matrix2x5;

    // LeoSOP.doppler_cubic and startup_integer_gauge. At t=2 the primitive
    // of 1 + 2t + 3t² + 4t³ is 30. A common phase origin is invisible,
    // while changing just the second observation must move the innovation.
    #[test]
    fn cubic_increment_and_prelock_integer() {
        let state = |time_s| SatelliteState {
            id: 0,
            time_s,
            position_ecef: Vector3::zeros(),
            velocity_ecef: Vector3::zeros(),
            clock_bias_s: 0.,
            clock_drift_s_s: 0.,
        };
        let prev = state(0.);
        let next = state(2.);
        let observation =
            |epoch, carrier_phase_m, doppler_m_s, doppler_rate_m_s2| SingleObservation {
                epoch,
                satellite: 0,
                pseudorange_m: if epoch == 0 { 100. } else { 70. },
                carrier_phase_m,
                doppler_m_s,
                doppler_rate_m_s2,
                loss_of_lock: false,
            };
        let check = |origin: f64, jump: f64| {
            let a = observation(0, 100. + origin, 1., 2.);
            let b = observation(1, 70. + origin + jump, 49., 62.);
            innovations(
                &Sample {
                    sat: &prev,
                    obs: &a,
                    arc: 0,
                },
                &Sample {
                    sat: &next,
                    obs: &b,
                    arc: 0,
                },
                [1.; 4],
                ClockProcess::default(),
            )
        };
        for cycles in [-200, 0, 127] {
            let origin = f64::from(cycles) * 0.025;
            let [code, phase] = check(origin, 0.);
            assert!(code.abs() < 1e-13 && phase.abs() < 1e-13);
            assert!(check(origin, 0.025)[1] > 0.01);
        }
    }

    #[test]
    fn conditional_process_matches_full_inverse_at_irregular_steps() {
        let clock = ClockProcess::default();
        for dt in [0.012_f64, 0.1, 0.273, 0.5] {
            let mut sys = System {
                global: Normal::new(4),
                epochs: vec![ClockBlock::empty(4); 2],
            };
            let a = Vector2::new(0.7, -0.02);
            let b = Vector2::new(0.69, -0.021);
            sys.link(1, dt, clock, a, b, 0.0002);
            let q = clock.drift_psd_m2_s3;
            let cov = Matrix2::new(
                clock.bias_psd_m2_s * dt + q * dt.powi(3) / 3.,
                q * dt * dt / 2.,
                q * dt * dt / 2.,
                q * dt,
            );
            let j = Matrix2x5::from_row_slice(&[
                -1.,
                -dt,
                1.,
                0.,
                -0.5 * dt * dt,
                0.,
                -1.,
                0.,
                1.,
                -dt,
            ]);
            let h = j.transpose() * cov.try_inverse().unwrap() * j;
            let v = nalgebra::SVector::<f64, 5>::new(a.x, a.y, b.x, b.y, 0.0002);
            let rhs = -h * v;
            assert!((h.fixed_view::<2, 2>(0, 0) - sys.epochs[0].diag).amax() < 1e-6);
            assert!((h.fixed_view::<2, 2>(0, 2) - sys.epochs[0].next).amax() < 1e-6);
            assert!((rhs.fixed_rows::<2>(2) - sys.epochs[1].rhs).amax() < 1e-6);
            assert!((rhs[4] - sys.global.rhs[3]).abs() < 1e-6);
        }
    }

    #[test]
    fn block_marginal_covariance_matches_full_dense_system() {
        let opts = SingleReceiverOptions {
            n_epochs: 13,
            ..Default::default()
        };
        let scene = generate_scene(&opts).unwrap();
        let obs = generate_observations(&scene, &opts).unwrap();
        let mut batch = Batch::new(
            &scene.satellites,
            &scene.epoch_times_s,
            scene.wavelength_m,
            &obs.observations,
        )
        .unwrap();
        let clock = ClockProcess::default();
        batch.segment(opts.sigmas(), clock).unwrap();
        let n = batch.global_size(clock);
        let m = n + 2 * opts.n_epochs;
        let mut sys = batch
            .build_system(&DVector::zeros(m), opts.sigmas(), false, clock)
            .unwrap();
        // Force a zero update, since the production solver forms covariance only on convergence.
        sys.global.rhs.fill(0.);
        let mut full = DMatrix::zeros(m, m);
        full.view_mut((0, 0), (n, n)).copy_from(&sys.global.h);
        for (k, block) in sys.epochs.iter_mut().enumerate() {
            block.rhs.fill(0.);
            let i = n + 2 * k;
            full.view_mut((i, 0), (2, n)).copy_from(&block.cross);
            full.view_mut((i, i), (2, 2)).copy_from(&block.diag);
            if i + 2 < m {
                full.view_mut((i + 2, i), (2, 2))
                    .copy_from(&block.next.transpose());
            }
        }
        let dense = full.cholesky().unwrap().inverse();
        let cov = sys.solve().unwrap().1;
        assert!((dense.fixed_view::<3, 3>(0, 0) - cov).norm() / cov.norm() < 1e-5);
    }
}
