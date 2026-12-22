//! Reproducible static receiver experiments shared by native and browser clients.
use super::*;
use crate::core::coordinates::{ecef_to_geodetic, elevation_azimuth};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
#[cfg_attr(feature = "mcp", derive(schemars::JsonSchema))]
#[cfg_attr(feature = "native", derive(clap::ValueEnum))]
pub enum Scenario {
    Nominal,
    /// One +1000 m pseudorange error in the first sample.
    Spike,
    /// One unmodelled, time-constant N(0, 0.25² m²) path bias per satellite.
    Bias,
    /// All four channels have three times the assumed standard deviation.
    Noise,
    /// Unflagged seven-cycle phase slip and independent 30 m code step.
    Jump,
    /// Per-track range ramp, 5 mm/s standard deviation, with consistent Doppler.
    Drift,
    /// Stochastic common oscillator plus unknown constant track delays.
    Wander,
    /// Superpose offsets, stochastic clock, code and carrier steps and range ramps.
    Combined,
}

#[derive(Clone, Copy, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
#[cfg_attr(feature = "mcp", derive(schemars::JsonSchema))]
#[cfg_attr(feature = "native", derive(clap::Args))]
pub struct Experiment {
    #[cfg_attr(feature = "native", arg(long, default_value_t = 8))]
    pub n_sats: usize,
    #[cfg_attr(feature = "native", arg(long, default_value_t = 80))]
    pub n_epochs: usize,
    #[cfg_attr(feature = "native", arg(long, default_value_t = 42))]
    pub seed: u32,
    #[cfg_attr(feature = "native", arg(long, default_value_t = 100))]
    pub trials: usize,
    #[cfg_attr(
        feature = "native",
        arg(long, default_value_t = 59.92, allow_hyphen_values = true)
    )]
    pub lat: f64,
    #[cfg_attr(
        feature = "native",
        arg(long, default_value_t = 10.79, allow_hyphen_values = true)
    )]
    pub lon: f64,
    #[cfg_attr(
        feature = "native",
        arg(long, default_value_t = 50., allow_hyphen_values = true)
    )]
    pub alt: f64,
    #[cfg_attr(feature = "native", arg(long, default_value = "nominal", value_enum))]
    pub scenario: Scenario,
    /// Disable Huber weights for a matched WLS comparison.
    #[cfg_attr(feature = "native", arg(long))]
    pub wls: bool,
    /// Fit per-arc biases and a stochastic two-state clock with jump detection.
    #[serde(default)]
    #[cfg_attr(feature = "native", arg(long))]
    pub wnbls: bool,
    /// Also estimate a constant relative range rate on each arc.
    #[serde(default)]
    #[cfg_attr(feature = "native", arg(long, requires = "wnbls"))]
    pub arc_drift: bool,
}

#[derive(Serialize)]
pub struct Sample {
    pub seed: u32,
    pub error_enu_m: [f64; 3],
    pub error_h_m: f64,
    pub error_3d_m: f64,
    pub horizontal_nees: f64,
    pub covered: bool,
    pub ellipse: HorizontalEllipse,
    pub sigma_v_m: f64,
    pub lat_deg: f64,
    pub lon_deg: f64,
    pub alt_m: f64,
    pub clock_bias_ns: f64,
    pub max_ambiguity_fraction: f64,
    pub diagnostics: FitDiagnostics,
    /// First-epoch simulated sky positions, [elevation, azimuth] in degrees.
    pub sky_deg: Vec<[f64; 2]>,
}

#[derive(Serialize)]
pub struct Failure {
    seed: u32,
    reason: String,
}

#[derive(Serialize)]
pub struct Statistics {
    pub rmse_3d_m: f64,
    pub rmse_h_m: f64,
    pub median_h_m: f64,
    pub p95_h_m: f64,
    pub p95_3d_m: f64,
    pub within_1cm_3d: usize,
    pub drift_warnings: usize,
    pub mean_nees: f64,
    pub covered: usize,
    pub coverage: f64,
    pub wilson95: [f64; 2],
}

#[derive(Serialize)]
pub struct Report {
    pub version: &'static str,
    pub source: &'static str,
    pub config: Experiment,
    pub epoch_interval_s: f64,
    pub initial_offset_m: f64,
    pub assumed_sigma: [f64; 4],
    pub threshold: f64,
    pub clock_process: Option<ClockProcess>,
    pub solved: usize,
    pub statistics: Option<Statistics>,
    pub failures: Vec<Failure>,
    pub samples: Vec<Sample>,
}

fn observe(
    opts: &SingleReceiverOptions,
    scenario: Scenario,
) -> Result<(SingleReceiverScene, ObservationSet)> {
    let scene = generate_scene(opts)?;
    let mut generator = opts.clone();
    if matches!(scenario, Scenario::Noise) {
        generator.sigma_pseudorange_m *= 3.;
        generator.sigma_carrier_m *= 3.;
        generator.sigma_doppler_m_s *= 3.;
        generator.sigma_doppler_rate_m_s2 *= 3.;
    }
    let mut data = generate_observations(&scene, &generator)?;
    if matches!(scenario, Scenario::Spike) {
        data.observations[0].pseudorange_m += 1000.;
    }
    if matches!(scenario, Scenario::Jump | Scenario::Combined) {
        for o in &mut data.observations {
            if o.satellite == 0 && o.epoch >= opts.n_epochs / 2 {
                o.carrier_phase_m += 7. * scene.wavelength_m;
            }
            if o.satellite == 1 && o.epoch >= (opts.n_epochs / 3).max(1) {
                o.pseudorange_m += 30.;
            }
        }
    }
    if matches!(scenario, Scenario::Drift | Scenario::Combined) {
        let mut rng = StdRng::seed_from_u64(opts.seed ^ 0xA123_7165_CBEA_8A51);
        let rates: Vec<f64> = (0..opts.n_satellites)
            .map(|_| rng.sample::<f64, _>(rand_distr::StandardNormal) * 0.005)
            .collect();
        for o in &mut data.observations {
            let rate = rates[o.satellite];
            let delay = rate * scene.epoch_times_s[o.epoch];
            o.pseudorange_m += delay;
            o.carrier_phase_m += delay;
            o.doppler_m_s -= rate;
        }
    }
    if matches!(
        scenario,
        Scenario::Bias | Scenario::Wander | Scenario::Combined
    ) {
        let mut rng = StdRng::seed_from_u64(opts.seed ^ 0xA17B_1993_B1A5_F00D);
        let biases: Vec<_> = (0..opts.n_satellites)
            .map(|_| rng.sample::<f64, _>(rand_distr::StandardNormal) * 0.25)
            .collect();
        for o in &mut data.observations {
            o.pseudorange_m += biases[o.satellite];
            o.carrier_phase_m += biases[o.satellite];
        }
    }
    if matches!(scenario, Scenario::Wander | Scenario::Combined) {
        // Simulate integrated white frequency noise and random-walk drift
        // using their full 2x2 covariance, independently of the solver.
        let mut rng = StdRng::seed_from_u64(opts.seed ^ 0x01EC_D18F_2C3E_55AC);
        let dt = opts.epoch_interval_s;
        let q = ClockProcess::default();
        let sd_b = (q.bias_psd_m2_s * dt + q.drift_psd_m2_s3 * dt.powi(3) / 3.).sqrt();
        let cross = q.drift_psd_m2_s3 * dt.powi(2) / (2. * sd_b);
        let sd_d = (q.drift_psd_m2_s3 * dt - cross * cross).sqrt();
        let (mut b, mut d) = (0., 0.);
        for row in data
            .observations
            .chunks_exact_mut(opts.n_satellites)
            .skip(1)
        {
            let u = rng.sample::<f64, _>(rand_distr::StandardNormal);
            b += dt * d + sd_b * u;
            d += cross * u + sd_d * rng.sample::<f64, _>(rand_distr::StandardNormal);
            for o in row {
                o.pseudorange_m += b;
                o.carrier_phase_m += b;
                o.doppler_m_s -= d;
            }
        }
    }
    Ok((scene, data))
}

fn score(
    scene: &SingleReceiverScene,
    data: &ObservationSet,
    opts: &SingleReceiverOptions,
) -> Result<Sample> {
    let r = solve_single_receiver(scene, data, opts)?;
    let p = r.position_ecef;
    let (lat_deg, lon_deg, alt_m) = ecef_to_geodetic(p.x, p.y, p.z);
    let sky_deg = scene
        .satellites
        .iter()
        .map(|sat| {
            let (el, az) = elevation_azimuth(
                &scene.receiver_truth_ecef,
                &sat[0].position_ecef,
                opts.rover_lat,
                opts.rover_lon,
            );
            [el, az]
        })
        .collect();
    Ok(Sample {
        seed: opts.seed as u32,
        error_enu_m: r.error_enu_m.into(),
        error_h_m: r.error_h_m,
        error_3d_m: r.error_3d_m,
        horizontal_nees: r.horizontal_nees,
        covered: r.horizontal_nees <= CHI2_95_2D,
        ellipse: r.horizontal,
        sigma_v_m: r.sigma_v_m,
        lat_deg,
        lon_deg,
        alt_m,
        clock_bias_ns: r.clock_bias_s * 1e9,
        max_ambiguity_fraction: r.max_ambiguity_fraction,
        diagnostics: r.diagnostics,
        sky_deg,
    })
}

fn wilson(k: usize, n: usize) -> [f64; 2] {
    let z = 1.959963984540054;
    let n = n as f64;
    let p = k as f64 / n;
    let center = p + z * z / (2. * n);
    let half = z * ((p * (1. - p) + z * z / (4. * n)) / n).sqrt();
    let d = 1. + z * z / n;
    [
        ((center - half) / d).max(0.).min(p),
        ((center + half) / d).min(1.).max(p),
    ]
}

fn statistics(samples: &[Sample]) -> Option<Statistics> {
    if samples.is_empty() {
        return None;
    }
    let n = samples.len() as f64;
    let mut h: Vec<_> = samples.iter().map(|r| r.error_h_m).collect();
    h.sort_by(f64::total_cmp);
    let mut spatial: Vec<_> = samples.iter().map(|r| r.error_3d_m).collect();
    spatial.sort_by(f64::total_cmp);
    let covered = samples.iter().filter(|r| r.covered).count();
    Some(Statistics {
        rmse_3d_m: (samples.iter().map(|r| r.error_3d_m.powi(2)).sum::<f64>() / n).sqrt(),
        rmse_h_m: (h.iter().map(|v| v * v).sum::<f64>() / n).sqrt(),
        median_h_m: (h[h.len() / 2] + h[(h.len() - 1) / 2]) / 2.,
        p95_h_m: h[(95 * h.len()).div_ceil(100) - 1],
        p95_3d_m: spatial[(95 * spatial.len()).div_ceil(100) - 1],
        within_1cm_3d: spatial.partition_point(|&x| x <= 0.01),
        drift_warnings: samples
            .iter()
            .filter(|s| s.diagnostics.drift_warning)
            .count(),
        mean_nees: samples.iter().map(|r| r.horizontal_nees).sum::<f64>() / n,
        covered,
        coverage: covered as f64 / n,
        wilson95: wilson(covered, h.len()),
    })
}

pub fn run(config: Experiment) -> Result<Report> {
    let [report] = run_methods(config, [config.method()])?;
    Ok(report)
}

/// The four methods exposed by the instrument. Each trial shares a single
/// immutable scene and measurement set, even when one of the fits fails.
pub fn compare(config: Experiment) -> Result<[Report; 4]> {
    run_methods(
        config,
        [
            Method {
                robust: true,
                clock: Some(ClockProcess::default()),
            },
            Method {
                robust: true,
                clock: Some(ClockProcess {
                    arc_drift: true,
                    ..Default::default()
                }),
            },
            Method {
                robust: true,
                clock: None,
            },
            Method {
                robust: false,
                clock: None,
            },
        ],
    )
}

#[derive(Clone, Copy)]
struct Method {
    robust: bool,
    clock: Option<ClockProcess>,
}

impl Experiment {
    fn method(self) -> Method {
        Method {
            robust: !self.wls,
            clock: self.wnbls.then_some(ClockProcess {
                arc_drift: self.arc_drift,
                ..Default::default()
            }),
        }
    }
}

fn run_methods<const N: usize>(config: Experiment, methods: [Method; N]) -> Result<[Report; N]> {
    ensure!(
        (1..=10000).contains(&config.trials),
        "trials must be in 1..=10000"
    );
    ensure!(
        config.seed.checked_add(config.trials as u32 - 1).is_some(),
        "seed range overflows u32"
    );
    ensure!(
        config.wnbls || !config.arc_drift,
        "arc_drift requires wnbls"
    );
    let mut opts = SingleReceiverOptions {
        n_satellites: config.n_sats,
        n_epochs: config.n_epochs,
        rover_lat: config.lat,
        rover_lon: config.lon,
        rover_alt: config.alt,
        ..Default::default()
    };
    opts.validate()?;
    let mut reports = methods.map(|method| Report {
        version: env!("CARGO_PKG_VERSION"),
        source: "synthetic",
        config: Experiment {
            wls: !method.robust,
            wnbls: method.clock.is_some(),
            arc_drift: method.clock.is_some_and(|clock| clock.arc_drift),
            ..config
        },
        epoch_interval_s: opts.epoch_interval_s,
        initial_offset_m: opts.initial_position_error_m,
        assumed_sigma: opts.sigmas(),
        threshold: CHI2_95_2D,
        clock_process: method.clock,
        solved: 0,
        statistics: None,
        failures: Vec::new(),
        samples: Vec::new(),
    });
    for i in 0..config.trials as u32 {
        let seed = config.seed + i;
        opts.seed = u64::from(seed);
        let observations = observe(&opts, config.scenario);
        for (report, method) in reports.iter_mut().zip(methods) {
            let fit = SingleReceiverOptions {
                robust: method.robust,
                clock_process: method.clock,
                ..opts.clone()
            };
            let result = match &observations {
                Ok((scene, data)) => score(scene, data, &fit).map_err(|e| e.to_string()),
                Err(e) => Err(e.to_string()),
            };
            match result {
                Ok(sample) => report.samples.push(sample),
                Err(reason) => report.failures.push(Failure { seed, reason }),
            }
        }
    }
    for report in &mut reports {
        report.solved = report.samples.len();
        report.statistics = statistics(&report.samples);
    }
    Ok(reports)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn paired_reports_match_standalone_fits_including_failures() {
        let mut config = Experiment {
            n_sats: 8,
            n_epochs: 40,
            seed: 71,
            trials: 3,
            lat: -21.,
            lon: 31.,
            alt: 275.,
            scenario: Scenario::Combined,
            wnbls: false,
            arc_drift: false,
            wls: false,
        };
        for (sats, epochs) in [(8, 40), (4, 2)] {
            config.n_sats = sats;
            config.n_epochs = epochs;
            let reports = compare(config).unwrap();
            for report in reports {
                assert_eq!(report.solved + report.failures.len(), config.trials);
                let single = run(report.config).unwrap();
                assert_eq!(
                    serde_json::to_value(report).unwrap(),
                    serde_json::to_value(single).unwrap()
                );
            }
        }
        config.seed = u32::MAX;
        assert!(compare(config).is_err());
    }

    #[test]
    fn no_solutions_has_no_statistics() {
        assert!(statistics(&[]).is_none());
    }
    #[test]
    fn wilson_endpoints_solve_score_equation() {
        for n in [1, 2, 11, 100, 1009] {
            for k in 0..=n {
                for p in wilson(k, n) {
                    let x = n as f64;
                    let lhs = (x * p - k as f64).powi(2);
                    let rhs = x * 1.959963984540054_f64.powi(2) * p * (1. - p);
                    assert!((lhs - rhs).abs() < 1e-10, "k={k} n={n} p={p}");
                }
            }
        }
    }

    #[test]
    fn wilson_handles_extremes() {
        assert_eq!(wilson(0, 10)[0], 0.);
        assert_eq!(wilson(10, 10)[1], 1.);
        assert!((wilson(0, 10)[1] - 0.2775328).abs() < 1e-6);
    }
}
