//! Common-receiver track assembly and transmit-time geometry for a static site.
//! Measurements and products use named signals and integer offsets from GPST.
//! A broadcast state tag does not provide a transmission time or satellite clock.
use super::*;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Kind {
    Recorded,
    Synthetic,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Session {
    kind: Kind,
    receiver_id: String,
    timebase: String,
    origin_gps_s: u32,
    epoch_ns: Vec<i64>,
    carrier_hz: f64,
    sigma: [f64; 4],
    clock: ClockProcess,
    robust: bool,
    tracks: Vec<Track>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Track {
    receiver_id: String,
    timebase: String,
    satellite_id: usize,
    signal_id: String,
    observations: Vec<Observation>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Observation {
    rx_ns: i64,
    code_m: f64,
    phase_cycles: f64,
    doppler_hz: f64,
    doppler_rate_hz_s: f64,
    // Additive errors in measurement sign order, in SI range units.
    path_errors: [f64; 4],
    loss_of_lock: bool,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Products {
    origin_gps_s: u32,
    source: String,
    tracks: Vec<Product>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Product {
    satellite_id: usize,
    signal_id: String,
    knots: Vec<Knot>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Knot {
    offset_ns: i64,
    ecef_m: [f64; 3],
    velocity_m_s: [f64; 3],
    clock_s: f64,
    drift_s_s: f64,
    // Both endpoints must belong to one continuous clock/trajectory.
    segment: u32,
}

#[derive(Serialize)]
pub struct Report {
    version: &'static str,
    kind: Kind,
    receiver_id: String,
    origin_gps_s: u32,
    product_source: String,
    satellites: Vec<usize>,
    observations_per_epoch: Vec<usize>,
    outer_iterations: usize,
    min_flight_ms: f64,
    max_flight_ms: f64,
    max_rotation_range_change_m: f64,
    fit: StaticFit,
    score: Option<Score>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Survey {
    receiver_id: String,
    origin_gps_s: u32,
    source: String,
    ecef_m: [f64; 3],
    sigma_3d_m: f64,
}

#[derive(Serialize)]
struct Score {
    survey_source: String,
    survey_sigma_3d_m: f64,
    error_enu_m: [f64; 3],
    error_3d_m: f64,
}

impl Report {
    pub fn score(&mut self, survey: Survey) -> Result<()> {
        ensure!(
            survey.receiver_id == self.receiver_id && survey.origin_gps_s == self.origin_gps_s,
            "survey receiver or epoch does not match"
        );
        let truth = Vector3::from(survey.ecef_m);
        ensure!(
            !survey.source.trim().is_empty()
                && (6.2e6..6.6e6).contains(&truth.norm())
                && survey.sigma_3d_m.is_finite()
                && survey.sigma_3d_m >= 0.
                && (matches!(self.kind, Kind::Synthetic) || survey.sigma_3d_m > 0.),
            "invalid survey"
        );
        let (lat, lon, _) = ecef_to_geodetic(truth.x, truth.y, truth.z);
        let error = enu_rotation(lat, lon) * (Vector3::from(self.fit.position_ecef_m) - truth);
        self.score = Some(Score {
            survey_source: survey.source,
            survey_sigma_3d_m: survey.sigma_3d_m,
            error_enu_m: error.into(),
            error_3d_m: error.norm(),
        });
        Ok(())
    }
}

// Hermite polynomial and its first two time derivatives, in seconds.
// Evaluate the small displacement polynomial separately from the ECEF origin.
fn cubic(p0: f64, v0: f64, p1: f64, v1: f64, h: f64, t: f64) -> [f64; 3] {
    let secant = (p1 - p0) / h;
    let a = (3. * secant - 2. * v0 - v1) / h;
    let b = (v0 + v1 - 2. * secant) / (h * h);
    [
        p0 + t * (v0 + t * (a + t * b)),
        v0 + t * (2. * a + 3. * t * b),
        2. * a + 6. * t * b,
    ]
}

struct State {
    p: Vector3<f64>,
    v: Vector3<f64>,
    a: Vector3<f64>,
    clock: [f64; 3],
}

impl Product {
    fn validate(&self) -> Result<()> {
        ensure!(
            !self.signal_id.trim().is_empty() && self.knots.len() >= 2,
            "missing signal ID or product knots"
        );
        ensure!(
            self.knots
                .windows(2)
                .all(|k| k[0].offset_ns < k[1].offset_ns),
            "product time order or duplicate knot"
        );
        for k in &self.knots {
            ensure!(
                k.offset_ns.unsigned_abs() <= 1_000_000_000_000
                    && (6.37e6..1.0e7).contains(&Vector3::from(k.ecef_m).norm())
                    && Vector3::from(k.velocity_m_s).norm() < 15000.
                    && k.clock_s.is_finite()
                    && k.drift_s_s.is_finite(),
                "invalid LEO product state"
            );
        }
        Ok(())
    }

    fn at(&self, rx_ns: i64, tau: f64) -> Result<State> {
        let tx_ns = rx_ns as f64 - tau * 1e9;
        let knots = &self.knots;
        ensure!(
            tx_ns >= knots[0].offset_ns as f64 && tx_ns <= knots[knots.len() - 1].offset_ns as f64,
            "orbit/clock extrapolation refused for satellite {}",
            self.satellite_id
        );
        let i = knots
            .partition_point(|k| (k.offset_ns as f64) <= tx_ns)
            .min(knots.len() - 1);
        let (l, r) = (&knots[i - 1], &knots[i]);
        let h = (r.offset_ns - l.offset_ns) as f64 * 1e-9;
        ensure!(
            l.segment == r.segment && (1e-5..=1.).contains(&h),
            "product discontinuity or invalid spacing for satellite {}",
            self.satellite_id
        );
        let t = (rx_ns - l.offset_ns) as f64 * 1e-9 - tau;
        let axes: [[f64; 3]; 3] = std::array::from_fn(|j| {
            cubic(
                l.ecef_m[j],
                l.velocity_m_s[j],
                r.ecef_m[j],
                r.velocity_m_s[j],
                h,
                t,
            )
        });
        let component = |i: usize| Vector3::new(axes[0][i], axes[1][i], axes[2][i]);
        let clock = cubic(l.clock_s, l.drift_s_s, r.clock_s, r.drift_s_s, h, t);
        Ok(State {
            p: component(0),
            v: component(1),
            a: component(2),
            clock,
        })
    }

    // Even a reset entirely between two queries breaks the clock/phase datum.
    fn check_span(&self, first_tx_ns: f64, last_tx_ns: f64) -> Result<()> {
        let start = self
            .knots
            .partition_point(|k| k.offset_ns as f64 <= first_tx_ns);
        let end = self
            .knots
            .partition_point(|k| k.offset_ns as f64 <= last_tx_ns);
        ensure!(
            self.knots[start - 1..end]
                .windows(2)
                .all(|w| w[0].segment == w[1].segment),
            "product discontinuity between observations for satellite {}",
            self.satellite_id
        );
        Ok(())
    }
}

struct Link {
    state: SatelliteState,
    rate_correction: f64,
    tau: f64,
    rotation_change: f64,
}

fn rotated(v: Vector3<f64>, tau: f64) -> Vector3<f64> {
    let (s, c) = (EARTH_ROTATION_RATE * tau).sin_cos();
    Vector3::new(c * v.x + s * v.y, -s * v.x + c * v.y, v.z)
}

// Solve c*tau=|R(-omega*tau)*s(t-tau)-x|; differentiate the implicit
// light-time equation twice. The target receiver is static in ECEF.
fn link(product: &Product, rx_ns: i64, time_s: f64, x: Vector3<f64>, seed: f64) -> Result<Link> {
    let mut tau = seed;
    let omega = Vector3::z() * EARTH_ROTATION_RATE;
    for _ in 0..10 {
        let at = product.at(rx_ns, tau)?;
        let p = rotated(at.p, tau);
        let delta = p - x;
        let r = delta.norm();
        ensure!((1.0..1e7).contains(&r), "invalid slant range");
        let next = r / C;
        if (next - tau).abs() > 1e-14 {
            tau = next;
            continue;
        }
        let u = delta / r;
        let v = rotated(at.v, tau);
        let b = -v - omega.cross(&p);
        let denom = C - u.dot(&b);
        let tau_dot = u.dot(&v) / denom;
        let tx_dot = 1. - tau_dot;
        let vel = v + tau_dot * b;
        let second = rotated(at.a, tau) * tx_dot.powi(2)
            - 2. * omega.cross(&v) * (tau_dot * tx_dot)
            + omega.cross(&omega.cross(&p)) * tau_dot.powi(2);
        let tau_ddot = (u.dot(&second) + (vel.norm_squared() - (C * tau_dot).powi(2)) / r) / denom;
        let clock_ddot = at.clock[2] * tx_dot.powi(2) - at.clock[1] * tau_ddot;
        let state = SatelliteState {
            id: product.satellite_id,
            time_s,
            position_ecef: p,
            velocity_ecef: vel,
            clock_bias_s: at.clock[0],
            clock_drift_s_s: at.clock[1] * tx_dot,
        };
        // The batch model computes two-body acceleration internally. Translate
        // the rate measurement to that convention at this outer iterate.
        let approx = kinematics(&state, x).4;
        let rate_correction = C * (tau_ddot - clock_ddot) - approx;
        return Ok(Link {
            state,
            rate_correction,
            tau,
            rotation_change: r - (at.p - x).norm(),
        });
    }
    anyhow::bail!("light-time iteration failed")
}

impl Session {
    pub fn solve(&self, products: &Products) -> Result<Report> {
        validate_size(self.tracks.len(), self.epoch_ns.len())?;
        ensure!(
            self.origin_gps_s == products.origin_gps_s && !products.source.trim().is_empty(),
            "product time origin or source missing/mismatched"
        );
        ensure!(
            !self.receiver_id.trim().is_empty()
                && !self.timebase.trim().is_empty()
                && (1e9..=100e9).contains(&self.carrier_hz),
            "missing receiver, clock or carrier"
        );
        ensure!(
            self.epoch_ns
                .iter()
                .all(|t| t.unsigned_abs() <= 1_000_000_000_000)
                && self
                    .epoch_ns
                    .windows(2)
                    .all(|w| (10_000..=500_000_000).contains(&(w[1] - w[0]))),
            "invalid receive epochs"
        );
        let lambda = C / self.carrier_hz;
        let times: Vec<_> = self
            .epoch_ns
            .iter()
            .map(|t| (t - self.epoch_ns[0]) as f64 * 1e-9)
            .collect();
        let mut table = BTreeMap::new();
        for p in &products.tracks {
            p.validate()?;
            ensure!(
                table
                    .insert((p.satellite_id, p.signal_id.as_str()), p)
                    .is_none(),
                "duplicate correction product"
            );
        }
        let mut ids = BTreeSet::new();
        let mut orbits = Vec::new();
        let mut counts = vec![0; times.len()];
        let mut grid = vec![vec![None; times.len()]; self.tracks.len()];
        for (i, track) in self.tracks.iter().enumerate() {
            ensure!(
                track.receiver_id == self.receiver_id && track.timebase == self.timebase,
                "mixed receiver or timebase"
            );
            ensure!(
                ids.insert(track.satellite_id),
                "duplicate satellite, including another channel"
            );
            ensure!(!track.observations.is_empty(), "empty observation track");
            let product = table
                .get(&(track.satellite_id, track.signal_id.as_str()))
                .context("missing matching satellite and signal product")?;
            orbits.push(*product);
            for m in &track.observations {
                let k = self
                    .epoch_ns
                    .binary_search(&m.rx_ns)
                    .map_err(|_| anyhow::anyhow!("observation off common epoch grid"))?;
                let [p, l, d, a] = m.path_errors;
                let o = SingleObservation {
                    satellite: i,
                    epoch: k,
                    pseudorange_m: m.code_m - p,
                    carrier_phase_m: m.phase_cycles * lambda - l,
                    doppler_m_s: m.doppler_hz * lambda - d,
                    doppler_rate_m_s2: m.doppler_rate_hz_s * lambda - a,
                    loss_of_lock: m.loss_of_lock,
                };
                ensure!(
                    (1.0..1e7).contains(&o.pseudorange_m),
                    "invalid absolute code range for LEO cold start"
                );
                ensure!(grid[i][k].replace(o).is_none(), "duplicate satellite/epoch");
                counts[k] += 1;
            }
        }
        for (k, &count) in counts.iter().enumerate() {
            ensure!(
                count >= 4,
                "epoch {k} has {count} distinct satellites, need four"
            );
        }

        // Initial position uses code range flight times only. All later
        // iterations compute flight times geometrically, never from truth.
        let mut x = None;
        for outer in 0..=6 {
            let mut satellites = Vec::with_capacity(self.tracks.len());
            let mut obs = Vec::new();
            let (mut min_ms, mut max_ms, mut rotation) = (f64::INFINITY, 0_f64, 0_f64);
            for (i, product) in orbits.iter().enumerate() {
                let mut states = Vec::with_capacity(times.len());
                let (mut first_tx, mut last_tx) = (f64::INFINITY, f64::NEG_INFINITY);
                for (k, &t) in times.iter().enumerate() {
                    let ns = self.epoch_ns[k];
                    let row = grid[i][k].as_ref();
                    let seed = row.map_or(0., |o| o.pseudorange_m / C);
                    if let (Some(pos), Some(m)) = (x, row) {
                        let value = link(product, ns, t, pos, seed)?;
                        let tx_ns = ns as f64 - value.tau * 1e9;
                        first_tx = first_tx.min(tx_ns);
                        last_tx = last_tx.max(tx_ns);
                        let mut corrected = m.clone();
                        corrected.doppler_rate_m_s2 += value.rate_correction;
                        min_ms = min_ms.min(value.tau * 1000.);
                        max_ms = max_ms.max(value.tau * 1000.);
                        rotation = rotation.max(value.rotation_change.abs());
                        states.push(value.state);
                        obs.push(corrected);
                    } else {
                        // Complete state grid for Batch validation. Missing
                        // measurements never add equations or bridge an arc.
                        let state = product.at(ns, seed)?;
                        states.push(SatelliteState {
                            id: product.satellite_id,
                            time_s: t,
                            position_ecef: rotated(state.p, seed),
                            velocity_ecef: rotated(state.v, seed),
                            clock_bias_s: state.clock[0],
                            clock_drift_s_s: state.clock[1],
                        });
                        if let Some(m) = row {
                            obs.push(m.clone());
                        }
                    }
                }
                if x.is_some() {
                    product.check_span(first_tx, last_tx)?;
                }
                satellites.push(states);
            }
            if x.is_none() {
                x = Some(
                    Batch::new(&satellites, &times, lambda, &obs)?
                        .cold_start()
                        .context("session code cold start failed")?,
                );
                continue;
            }
            let input = CorrectedBatch {
                epoch_times_s: times.clone(),
                wavelength_m: lambda,
                satellites,
                observations: obs,
                sigma: self.sigma,
                clock: self.clock,
                robust: self.robust,
            };
            let fit = input.solve()?;
            let position = Vector3::from(fit.position_ecef_m);
            if (position - x.unwrap()).norm() < 1e-5 {
                return Ok(Report {
                    version: env!("CARGO_PKG_VERSION"),
                    kind: self.kind,
                    receiver_id: self.receiver_id.clone(),
                    origin_gps_s: self.origin_gps_s,
                    product_source: products.source.clone(),
                    satellites: ids.into_iter().collect(),
                    observations_per_epoch: counts,
                    outer_iterations: outer,
                    min_flight_ms: min_ms,
                    max_flight_ms: max_ms,
                    max_rotation_range_change_m: rotation,
                    fit,
                    score: None,
                });
            }
            x = Some(position);
        }
        anyhow::bail!("session outer iteration did not converge")
    }
}

#[derive(Serialize)]
pub struct OrbitCheck {
    satellite_id: u16,
    repeated_states: usize,
    tested: usize,
    rms_3d_m: f64,
    max_3d_m: f64,
}

#[derive(Deserialize)]
struct Replay {
    attempts: Vec<ReplayRow>,
}
#[derive(Deserialize)]
struct ReplayRow {
    state: Option<crate::code5::Code5Message>,
    rejected: Option<String>,
}

/// Interpolation consistency on decoded states, never absolute orbit accuracy.
pub fn check_orbit(trace: Option<&[u8]>) -> Result<Vec<OrbitCheck>> {
    let mut tracks = BTreeMap::<u16, Vec<_>>::new();
    let mut add = |id: u16, s: u32, ns: u32, p: [f64; 3], v: [f32; 3]| -> Result<()> {
        ensure!(ns < 1_000_000_000, "bad state time");
        tracks
            .entry(id)
            .or_default()
            .push((s as i64 * 1_000_000_000 + ns as i64, p, v));
        Ok(())
    };
    if let Some(bytes) = trace {
        for r in serde_json::from_slice::<Replay>(bytes)?.attempts {
            ensure!(
                r.state.is_some() != r.rejected.is_some(),
                "ambiguous capture result"
            );
            if let Some(m) = r.state {
                add(
                    m.satellite_id,
                    m.gps_second,
                    m.gps_nano,
                    m.ecef_m,
                    m.velocity_mps,
                )?;
            }
        }
    } else {
        for m in crate::receiver::receive_all_real_frames()? {
            add(
                m.satellite_id,
                m.gps_second,
                m.gps_nano,
                m.ecef_m,
                m.velocity_mps,
            )?;
        }
    }
    let mut checks = Vec::new();
    for (id, mut rows) in tracks {
        rows.sort_by_key(|m| m.0);
        let count = rows.len();
        // A single broadcast state can be reused in multiple RF frames.
        // Collapse only identical time/position/velocity tuples.
        rows.dedup();
        ensure!(
            rows.windows(2).all(|w| w[1].0 > w[0].0),
            "conflicting states at the same time"
        );
        let mut errors = Vec::new();
        for w in rows.windows(3) {
            let [l, m, r] = w else { unreachable!() };
            let h = (r.0 - l.0) as f64 * 1e-9;
            if h > 1. {
                continue;
            }
            let t = (m.0 - l.0) as f64 * 1e-9;
            let e2 = (0..3)
                .map(|j| {
                    let pred = cubic(l.1[j], l.2[j] as f64, r.1[j], r.2[j] as f64, h, t);
                    (pred[0] - m.1[j]).powi(2)
                })
                .sum::<f64>();
            ensure!(e2.is_finite(), "nonfinite broadcast state");
            errors.push(e2);
        }
        if !errors.is_empty() {
            checks.push(OrbitCheck {
                satellite_id: id,
                repeated_states: count - rows.len(),
                tested: errors.len(),
                rms_3d_m: (errors.iter().sum::<f64>() / errors.len() as f64).sqrt(),
                max_3d_m: errors.into_iter().fold(0., f64::max).sqrt(),
            });
        }
    }
    ensure!(
        !checks.is_empty(),
        "need at least three nearby states of the same satellite"
    );
    Ok(checks)
}
