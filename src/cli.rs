//! CLI entry point.
//!

use std::path::PathBuf;

use anyhow::{bail, Context, Result};
use clap::{Parser, Subcommand};
use nalgebra::Vector3;
use rand::rngs::StdRng;
use rand::{Rng, SeedableRng};
use rand_distr::StandardNormal;

use crate::clock::estimator::{
    estimate_ensemble_clock, fit_satellite_clock, simulate_constellation_clocks,
    ConstellationClockState,
};
use crate::core::coordinates::{ecef_to_geodetic, geodetic_to_ecef};
use crate::core::{C, EARTH_RADIUS_M, KU_BAND_CENTER_HZ, LEO_ALTITUDE_M};
use crate::kalman::run_ekf_simulation;
use crate::monte_carlo::{sweep_baseline, sweep_n_satellites, sweep_snr};
use crate::orbit::display_catalog::write_display_catalog;
use crate::orbit::doppler::predict_doppler;
use crate::orbit::passes::{find_visible_satellites, predict_passes};
use crate::orbit::scene::generate_scene_full;
use crate::orbit::tle::{extract_norad_id, fetch_tle_celestrak, get_latest_tle, parse_tle_file};
use crate::pipeline::{run_e2e_pipeline, PipelineOptions};
use crate::pnt::data_audit::{audit_captures, readiness_summary};
use crate::pnt::{run_single_receiver_pipeline, SingleReceiverOptions};
use crate::receiver::legacy::{read_npy_complex64, track_legacy_adaptive, track_legacy_frames};
use crate::receiver::pss::{acquire_pss_250, read_ci16};
use crate::receiver::{receive_all_real_frames, receive_iq, receive_iq_autonomous};
use crate::tdoa::correlator::simulate_tdoa_with_rng;
use crate::tdoa::solver::solve_position_tdoa;

#[derive(Parser)]
#[command(name = "leosop", version, about = "LeoSOP")]
struct Cli {
    #[command(subcommand)]
    command: Commands,
}

#[derive(Subcommand)]
enum Commands {
    /// Run reproducible simulated trials and write a JSON report to stdout.
    Experiment(crate::pnt::experiment::Experiment),
    /// Fit a corrected static batch (JSON) without a truth position.
    FitBatch { input: PathBuf },
    /// Extract a per-frame acquisition trace. Never infers an absolute range from CFO.
    CaptureIq(crate::receiver::capture::Capture),
    /// Decode Qin soft symbols prepared by scripts/replay-qin.py.
    ReplayQin { input: PathBuf },
    /// Jointly fit calibrated common-clock channels and a timed orbit/clock product.
    SolveSession {
        observations: PathBuf,
        products: PathBuf,
        /// Optional independent surveyed antenna coordinates, used only after fitting.
        #[arg(long)]
        survey: Option<PathBuf>,
    },
    /// Leave one broadcast state out, then interpolate it from its neighbours.
    CheckOrbit {
        /// JSON trace from capture-iq. Omit to replay the bundled Code 5 workbook.
        #[arg(long)]
        trace: Option<PathBuf>,
    },
    /// Show system constants and configuration.
    Info,
    /// Download the latest active-satellite TLE set from CelesTrak.
    #[command(name = "fetch-tle")]
    FetchTle {
        #[arg(long)]
        output_dir: Option<PathBuf>,
    },
    /// Show currently visible LEO satellites.
    Visible {
        #[arg(long)]
        lat: f64,
        #[arg(long)]
        lon: f64,
        #[arg(long, default_value_t = 0.0)]
        alt: f64,
        #[arg(long = "min-elev", default_value_t = 10.0)]
        min_elev: f64,
    },
    /// Predict LEO satellite passes.
    Passes {
        #[arg(long)]
        lat: f64,
        #[arg(long)]
        lon: f64,
        #[arg(long, default_value_t = 0.0)]
        alt: f64,
        #[arg(long, default_value_t = 6.0)]
        hours: f64,
        #[arg(long = "min-elev", default_value_t = 10.0)]
        min_elev: f64,
    },
    /// Predict Doppler shift for a satellite pass.
    Doppler {
        #[arg(long)]
        lat: f64,
        #[arg(long)]
        lon: f64,
        #[arg(long, default_value_t = 0.0)]
        alt: f64,
        #[arg(long, default_value_t = 600.0)]
        duration: f64,
        #[arg(long = "norad-id")]
        norad_id: Option<i32>,
    },
    /// Simulate TDOA positioning (software-only test).
    #[command(name = "sim-tdoa")]
    SimTdoa {
        #[arg(long)]
        lat: f64,
        #[arg(long)]
        lon: f64,
        #[arg(long, default_value_t = 0.0)]
        alt: f64,
        #[arg(long = "ref-lat")]
        ref_lat: f64,
        #[arg(long = "ref-lon")]
        ref_lon: f64,
        #[arg(long = "ref-alt", default_value_t = 0.0)]
        ref_alt: f64,
        #[arg(long = "n-sats", default_value_t = 8)]
        n_sats: usize,
        #[arg(long = "noise-ns", default_value_t = 5.0)]
        noise_ns: f64,
    },
    /// Simulate EKF positioning convergence.
    #[command(name = "sim-ekf")]
    SimEkf {
        #[arg(long = "n-sats", default_value_t = 10)]
        n_sats: usize,
        #[arg(long = "n-epochs", default_value_t = 60)]
        n_epochs: usize,
        #[arg(long = "noise-ns", default_value_t = 5.0)]
        noise_ns: f64,
    },
    /// Simulate constellation clock estimation.
    #[command(name = "sim-clock")]
    SimClock {
        #[arg(long = "n-sats", default_value_t = 100)]
        n_sats: usize,
    },
    /// Run Monte Carlo position accuracy analysis.
    #[command(name = "monte-carlo")]
    MonteCarlo {
        #[arg(long, default_value = "snr")]
        sweep: String,
        #[arg(long = "n-trials", default_value_t = 50)]
        n_trials: usize,
    },
    /// Run end-to-end pipeline: IQ -> TDOA -> position.
    #[command(name = "sim-e2e")]
    SimE2e {
        #[arg(long = "n-sats", default_value_t = 8)]
        n_sats: usize,
        #[arg(long = "snr-db", default_value_t = 10.0)]
        snr_db: f64,
        #[arg(long, default_value_t = 42)]
        seed: u64,
    },
    /// Sample every TLE with SGP4 into the compact globe catalog.
    #[command(name = "starlink-display")]
    StarlinkDisplay {
        #[arg(long, default_value = "data/tle/starlink_gp_20261217.tle")]
        tle: std::path::PathBuf,
        /// Intervals per mean-motion revolution. The file stores one extra
        /// closing sample so the page can interpolate without a jump.
        #[arg(long, default_value_t = 120)]
        samples: usize,
        #[arg(long, default_value = "web/data/starlink-sgp4.bin")]
        out: std::path::PathBuf,
    },
    /// Generate the TLE/SGP4 + HPOP track JSON used by the 3D homepage.
    #[command(name = "orbit-scene")]
    OrbitScene {
        #[arg(long, default_value = "data/tle/starlink_scene_20261212.tle")]
        tle: std::path::PathBuf,
        #[arg(long, default_value_t = 12)]
        count: usize,
        #[arg(long, default_value_t = 180)]
        samples: usize,
        #[arg(long, default_value = "web/data/orbit-scene.json")]
        out: std::path::PathBuf,
    },
    /// Audit available captures against the absolute-PNT data requirements.
    #[command(name = "data-audit")]
    DataAudit,
    /// Track consecutive 480 MS/s legacy frames and decode each state.
    #[command(name = "track-legacy")]
    TrackLegacy {
        path: std::path::PathBuf,
        #[arg(long, default_value_t = 639992.0)]
        first_epoch: f64,
        #[arg(long, default_value_t = 640010.0)]
        period: f64,
        #[arg(long, default_value_t = 17)]
        frames: usize,
        #[arg(long, default_value_t = 45170.388)]
        cfo: f64,
        #[arg(long)]
        adaptive: bool,
    },
    /// Full receiver: PSS/SSS/FFT/H1/H2/MCS-5/state from a 250 MS/s capture.
    #[command(name = "receive-iq")]
    ReceiveIq {
        path: std::path::PathBuf,
        #[arg(long, default_value_t = 240000.13275198019)]
        epoch: f64,
        #[arg(long, default_value_t = 1.0000145419657736)]
        scale: f64,
        #[arg(long)]
        cfo: f64,
        #[arg(long)]
        autonomous: bool,
    },
    /// Acquire the Starlink PSS in a 250 MS/s CI16 capture.
    #[command(name = "receive-pss")]
    ReceivePss {
        path: std::path::PathBuf,
        #[arg(long, default_value_t = 238000.0)]
        epoch_start: f64,
        #[arg(long, default_value_t = 242000.0)]
        epoch_stop: f64,
        #[arg(long, default_value_t = 1.0)]
        step: f64,
        #[arg(long)]
        cfo: f64,
    },
    /// Replay the decoded-frame receiver workflow over the 31 real frames.
    #[command(name = "receive-frames")]
    ReceiveFrames {
        #[arg(long)]
        frame: Option<String>,
    },
    /// Simulate single-receiver autonomous PNT (no reference station).
    #[command(name = "sim-single")]
    SimSingle {
        #[arg(long = "n-sats", default_value_t = 8)]
        n_sats: usize,
        #[arg(long = "n-epochs", default_value_t = 80)]
        n_epochs: usize,
        #[arg(long, default_value_t = 42)]
        seed: u64,
    },
}

pub fn run() -> Result<()> {
    let cli = Cli::parse();
    match cli.command {
        Commands::Experiment(config) => {
            let report = crate::pnt::experiment::run(config)?;
            println!("{}", serde_json::to_string(&report)?);
            Ok(())
        }
        Commands::FitBatch { input } => {
            let batch: crate::pnt::CorrectedBatch =
                serde_json::from_reader(std::io::BufReader::new(std::fs::File::open(input)?))?;
            println!("{}", serde_json::to_string(&batch.solve()?)?);
            Ok(())
        }
        Commands::CaptureIq(input) => {
            println!("{}", serde_json::to_string(&input.run()?)?);
            Ok(())
        }
        Commands::ReplayQin { input } => {
            let reader = std::io::BufReader::new(std::fs::File::open(input)?);
            println!(
                "{}",
                serde_json::to_string(&crate::receiver::qin::replay(reader)?)?
            );
            Ok(())
        }
        Commands::SolveSession {
            observations,
            products,
            survey,
        } => {
            use crate::pnt::session::{Products, Session};
            let session: Session = serde_json::from_reader(std::io::BufReader::new(
                std::fs::File::open(observations)?,
            ))?;
            let products: Products =
                serde_json::from_reader(std::io::BufReader::new(std::fs::File::open(products)?))?;
            let mut report = session.solve(&products)?;
            if let Some(path) = survey {
                report.score(serde_json::from_reader(std::fs::File::open(path)?)?)?;
            }
            println!("{}", serde_json::to_string(&report)?);
            Ok(())
        }
        Commands::CheckOrbit { trace } => {
            let bytes = trace.map(std::fs::read).transpose()?;
            println!(
                "{}",
                serde_json::to_string(&crate::pnt::session::check_orbit(bytes.as_deref())?)?
            );
            Ok(())
        }
        Commands::Info => cmd_info(),
        Commands::FetchTle { output_dir } => cmd_fetch_tle(output_dir),
        Commands::Visible {
            lat,
            lon,
            alt,
            min_elev,
        } => cmd_visible(lat, lon, alt, min_elev),
        Commands::Passes {
            lat,
            lon,
            alt,
            hours,
            min_elev,
        } => cmd_passes(lat, lon, alt, hours, min_elev),
        Commands::Doppler {
            lat,
            lon,
            alt,
            duration,
            norad_id,
        } => cmd_doppler(lat, lon, alt, duration, norad_id),
        Commands::SimTdoa {
            lat,
            lon,
            alt,
            ref_lat,
            ref_lon,
            ref_alt,
            n_sats,
            noise_ns,
        } => cmd_sim_tdoa(lat, lon, alt, ref_lat, ref_lon, ref_alt, n_sats, noise_ns),
        Commands::SimEkf {
            n_sats,
            n_epochs,
            noise_ns,
        } => cmd_sim_ekf(n_sats, n_epochs, noise_ns),
        Commands::SimClock { n_sats } => cmd_sim_clock(n_sats),
        Commands::MonteCarlo { sweep, n_trials } => cmd_monte_carlo(&sweep, n_trials),
        Commands::SimE2e {
            n_sats,
            snr_db,
            seed,
        } => cmd_sim_e2e(n_sats, snr_db, seed),
        Commands::SimSingle {
            n_sats,
            n_epochs,
            seed,
        } => cmd_sim_single(n_sats, n_epochs, seed),
        Commands::ReceiveFrames { frame } => cmd_receive_frames(frame.as_deref()),
        Commands::StarlinkDisplay { tle, samples, out } => {
            cmd_starlink_display(&tle, samples, &out)
        }
        Commands::OrbitScene {
            tle,
            count,
            samples,
            out,
        } => cmd_orbit_scene(&tle, count, samples, &out),
        Commands::DataAudit => cmd_data_audit(),
        Commands::TrackLegacy {
            path,
            first_epoch,
            period,
            frames,
            cfo,
            adaptive,
        } => cmd_track_legacy(&path, first_epoch, period, frames, cfo, adaptive),
        Commands::ReceiveIq {
            path,
            epoch,
            scale,
            cfo,
            autonomous,
        } => cmd_receive_iq(&path, epoch, scale, cfo, autonomous),
        Commands::ReceivePss {
            path,
            epoch_start,
            epoch_stop,
            step,
            cfo,
        } => cmd_receive_pss(&path, epoch_start, epoch_stop, step, cfo),
    }
}

fn cmd_info() -> Result<()> {
    println!("LeoSOP System Info");
    println!("  Speed of light     : {:.0} m/s", C);
    println!("  LEO altitude  : {:.0} km", LEO_ALTITUDE_M / 1000.0);
    println!(
        "  Orbital velocity   : {:.0} m/s",
        crate::core::leo_velocity_ms()
    );
    println!(
        "  Orbital period     : {:.0} s",
        crate::core::leo_orbital_period_s()
    );
    println!("  Ku-band center     : {:.2} GHz", KU_BAND_CENTER_HZ / 1e9);
    println!(
        "  Ku wavelength      : {:.3} cm",
        crate::core::KU_WAVELENGTH_M * 100.0
    );
    Ok(())
}

fn cmd_fetch_tle(output_dir: Option<PathBuf>) -> Result<()> {
    let path = fetch_tle_celestrak(output_dir.as_deref())?;
    let entries = parse_tle_file(&path)?;
    println!("TLE saved to {}", path.display());
    println!("  {} satellites in catalog", entries.len());
    Ok(())
}

fn cmd_visible(lat: f64, lon: f64, alt: f64, min_elev: f64) -> Result<()> {
    let sats = find_visible_satellites(lat, lon, alt, None, min_elev, None)?;
    println!("Visible LEO satellites ({}):", sats.len());
    println!(
        "{:>7}  {:22}  {:>7}  {:>7}  {:>12}  {:>10}",
        "NORAD", "Name", "Elev", "Azim", "Range[km]", "Dopp[kHz]"
    );
    for s in sats.iter().take(50) {
        let doppler_hz = -s.range_rate_ms * KU_BAND_CENTER_HZ / C;
        println!(
            "{:>7}  {:22}  {:>6.1}°  {:>6.1}°  {:>12.0}  {:>10.1}",
            s.norad_id,
            s.name.trim(),
            s.elevation_deg,
            s.azimuth_deg,
            s.range_m / 1000.0,
            doppler_hz / 1000.0
        );
    }
    Ok(())
}

fn cmd_passes(lat: f64, lon: f64, alt: f64, hours: f64, min_elev: f64) -> Result<()> {
    let passes = predict_passes(lat, lon, alt, None, hours, min_elev, 10.0, None)?;
    println!("LEO passes ({} found, next {hours}h):", passes.len());
    for p in passes.iter().take(50) {
        println!(
            "  {}  rise {}  peak {} ({:.1}°)  set {}  {:.0}s",
            p.name.trim(),
            p.rise_time.format("%H:%M:%S"),
            p.peak_time.format("%H:%M:%S"),
            p.peak_elevation_deg,
            p.set_time.format("%H:%M:%S"),
            p.duration_s
        );
    }
    Ok(())
}

fn cmd_doppler(lat: f64, lon: f64, alt: f64, duration: f64, norad_id: Option<i32>) -> Result<()> {
    let path = get_latest_tle(None)
        .ok_or_else(|| anyhow::anyhow!("No TLE file. Run 'leosop fetch-tle'."))?;
    let entries = parse_tle_file(&path)?;

    let (name, l1, l2) = if let Some(id) = norad_id {
        let mut chosen = None;
        for (name, l1, l2) in entries {
            if extract_norad_id(&l1).unwrap_or(-1) == id {
                chosen = Some((name, l1, l2));
                break;
            }
        }
        chosen.ok_or_else(|| anyhow::anyhow!("NORAD ID {id} not found in TLE"))?
    } else {
        let sats = find_visible_satellites(lat, lon, alt, None, 10.0, Some(&path))?;
        let best = sats
            .first()
            .ok_or_else(|| anyhow::anyhow!("No visible satellites"))?;
        let mut chosen = None;
        for (name, l1, l2) in entries {
            if extract_norad_id(&l1).unwrap_or(-1) == best.norad_id {
                chosen = Some((name, l1, l2));
                break;
            }
        }
        let (name, l1, l2) = chosen.ok_or_else(|| anyhow::anyhow!("TLE entry not found"))?;
        println!(
            "Using highest satellite: {} (NORAD {})",
            name.trim(),
            best.norad_id
        );
        (name, l1, l2)
    };

    let pred = predict_doppler(
        &l1,
        &l2,
        lat,
        lon,
        alt,
        None,
        duration,
        0.1,
        KU_BAND_CENTER_HZ,
    )?;
    let max_doppler = pred
        .doppler_hz
        .iter()
        .cloned()
        .fold(0.0f64, |a, b| a.max(b.abs()));
    let min_range = pred.range_m.iter().cloned().fold(f64::INFINITY, f64::min);
    println!("Satellite: {}", name.trim());
    println!(
        "  Max Doppler: {:.0} Hz ({:.1} kHz)",
        max_doppler,
        max_doppler / 1000.0
    );
    println!("  Min range:   {:.0} km", min_range / 1000.0);
    Ok(())
}

fn random_geometry(n_sats: usize, center: &Vector3<f64>, rng: &mut StdRng) -> Vec<Vector3<f64>> {
    let r_orbit = EARTH_RADIUS_M + LEO_ALTITUDE_M;
    let mut out = Vec::with_capacity(n_sats);
    for _ in 0..n_sats {
        let theta: f64 = rng.gen_range(0.0..2.0 * std::f64::consts::PI);
        let phi: f64 = rng.gen_range(-0.3..0.3);
        out.push(
            *center
                + Vector3::new(
                    r_orbit * phi.cos() * theta.cos(),
                    r_orbit * phi.cos() * theta.sin(),
                    r_orbit * phi.sin(),
                ),
        );
    }
    out
}

fn cmd_sim_tdoa(
    lat: f64,
    lon: f64,
    alt: f64,
    ref_lat: f64,
    ref_lon: f64,
    ref_alt: f64,
    n_sats: usize,
    noise_ns: f64,
) -> Result<()> {
    let rover = geodetic_to_ecef(lat, lon, alt);
    let reference = geodetic_to_ecef(ref_lat, ref_lon, ref_alt);
    let mut rng = StdRng::seed_from_u64(42);
    let sats = random_geometry(n_sats, &rover, &mut rng);

    let tdoa: Vec<f64> = sats
        .iter()
        .map(|s| simulate_tdoa_with_rng(&rover, &reference, s, noise_ns * 1e-9, 1e-9, &mut rng))
        .collect();

    let sol = solve_position_tdoa(&sats, &reference, &tdoa, Some(&reference), None)?;
    let (slat, slon, salt) = ecef_to_geodetic(
        sol.position_ecef.x,
        sol.position_ecef.y,
        sol.position_ecef.z,
    );
    let error = (sol.position_ecef - rover).norm();

    println!("TDOA Simulation");
    println!("  Rover:     {lat:.6}°N {lon:.6}°E {alt:.0}m");
    println!("  Reference: {ref_lat:.6}°N {ref_lon:.6}°E {ref_alt:.0}m");
    println!("  Baseline:  {:.0} m", (rover - reference).norm());
    println!();
    println!("Solved position: {slat:.6}°N {slon:.6}°E {salt:.1}m");
    println!("3D error:        {error:.2} m");
    println!("RMS residual:    {:.2} m", sol.rms_m);
    println!("GDOP/PDOP:       {:.2} / {:.2}", sol.gdop, sol.pdop);
    println!("Clock bias:      {:.2} ns", sol.clock_bias_s * 1e9);
    println!("Converged:       {}", sol.converged);
    Ok(())
}

fn cmd_sim_ekf(n_sats: usize, n_epochs: usize, noise_ns: f64) -> Result<()> {
    let rover = geodetic_to_ecef(59.92, 10.75, 30.0);
    let reference = geodetic_to_ecef(59.95, 10.80, 45.0);
    let mut rng = StdRng::seed_from_u64(42);

    let mut sat_series = Vec::with_capacity(n_epochs);
    let mut tdoa_series = Vec::with_capacity(n_epochs);

    for _ in 0..n_epochs {
        let sats = random_geometry(n_sats, &rover, &mut rng);
        let mut tdoa = Vec::with_capacity(n_sats);
        for s in &sats {
            let range_rover = (s - rover).norm();
            let range_ref = (s - reference).norm();
            let noise: f64 = rng.sample::<f64, _>(StandardNormal) * noise_ns * 1e-9 * C;
            tdoa.push(range_rover - range_ref + noise);
        }
        sat_series.push(sats);
        tdoa_series.push(tdoa);
    }

    let states = run_ekf_simulation(rover, reference, &sat_series, &tdoa_series, 1.0, 3.0, 42)?;
    let final_err = (states.last().unwrap().position_ecef() - rover).norm();
    println!("EKF convergence simulation");
    println!("  Epochs:       {n_epochs}");
    println!("  Satellites:   {n_sats}");
    println!(
        "  Initial err:  {:.2} m",
        (states[0].position_ecef() - rover).norm()
    );
    println!("  Final err:    {final_err:.2} m");
    Ok(())
}

fn cmd_sim_clock(n_sats: usize) -> Result<()> {
    let (times, offsets) = simulate_constellation_clocks(n_sats, 7200.0, 10.0, 20e-9, 5700.0, 42);
    let t_now = *times.last().unwrap();

    let mut state = ConstellationClockState::default();
    for (i, off) in offsets.iter().enumerate() {
        let clk = fit_satellite_clock(i as i32, &times, off, 5700.0);
        state.clocks.insert(i as i32, clk);
    }
    let (offset, sigma) = estimate_ensemble_clock(&state, t_now);

    println!("Constellation clock estimation");
    println!("  Satellites:      {n_sats}");
    println!("  Ensemble offset: {offset:.3e} s");
    println!(
        "  Ensemble sigma:  {sigma:.3e} s ({:.3} cm)",
        sigma * C * 100.0
    );
    Ok(())
}

fn cmd_monte_carlo(sweep: &str, n_trials: usize) -> Result<()> {
    let result = match sweep {
        "snr" => sweep_snr(10, (-5.0, 30.0), 15, n_trials, 42),
        "sats" => sweep_n_satellites((4, 30), 5.0, n_trials, 42),
        "baseline" => sweep_baseline(10, 5.0, (1.0, 200.0), 15, n_trials, 42),
        other => bail!("unknown sweep '{other}' (use snr|sats|baseline)"),
    };

    let best_3d = result
        .error_3d_mean
        .iter()
        .cloned()
        .fold(f64::INFINITY, f64::min);
    let best_h = result
        .error_h_mean
        .iter()
        .cloned()
        .fold(f64::INFINITY, f64::min);
    let best_v = result
        .error_v_mean
        .iter()
        .cloned()
        .fold(f64::INFINITY, f64::min);
    let worst_conv = result
        .convergence_rate
        .iter()
        .cloned()
        .fold(f64::INFINITY, f64::min);

    println!("Monte Carlo: {}", result.parameter_name);
    println!("  Trials per point: {n_trials}");
    println!("  Best 3D error:    {best_3d:.2} m");
    println!("  Best horizontal:  {best_h:.2} m");
    println!("  Best vertical:    {best_v:.2} m");
    println!("  Min convergence:  {:.1}%", worst_conv * 100.0);
    Ok(())
}

fn cmd_sim_e2e(n_sats: usize, snr_db: f64, seed: u64) -> Result<()> {
    let opts = PipelineOptions {
        n_satellites: n_sats,
        snr_db,
        seed,
        ..Default::default()
    };
    let res = run_e2e_pipeline(&opts)?;
    let (lat, lon, alt) = ecef_to_geodetic(
        res.position_ecef.x,
        res.position_ecef.y,
        res.position_ecef.z,
    );
    println!("End-to-End Pipeline Result (Rust)");
    println!("  Solved:     {lat:.6}°N {lon:.6}°E {alt:.1}m");
    println!("  3D error:   {:.2} m", res.error_3d_m);
    println!("  East error: {:.2} m", res.error_enu_m.x);
    println!("  North err:  {:.2} m", res.error_enu_m.y);
    println!("  Up error:   {:.2} m", res.error_enu_m.z);
    println!("  TDOA RMS:   {:.2} ns", res.tdoa_rms_ns);
    println!("  Solver RMS: {:.2} m", res.solver_rms_m);
    println!("  GDOP:       {:.2}", res.gdop);
    println!(
        "  Satellites: {}/{} used",
        res.n_satellites_used, res.n_satellites
    );
    println!(
        "  Legacy 3 × horizontal DRMS: {:.2} m (heuristic)",
        res.accuracy_95_m
    );
    println!(
        "              {:.2} m horizontal DRMS / {:.2} m vertical 1σ",
        res.accuracy_h_m, res.accuracy_v_m
    );
    println!("  Variance factor: {:.2}", res.variance_factor);
    println!("  Clock bias: {:.1} ns", res.clock_bias_s * 1e9);
    println!("  Quality:    {}", res.quality);
    for note in &res.suggestions {
        println!("    - {note}");
    }
    println!("  Converged:  {}", res.converged);
    Ok(())
}

fn cmd_sim_single(n_sats: usize, n_epochs: usize, seed: u64) -> Result<()> {
    let opts = SingleReceiverOptions {
        n_satellites: n_sats,
        n_epochs,
        seed,
        ..Default::default()
    };
    let res = run_single_receiver_pipeline(&opts)?;
    let (lat, lon, alt) = ecef_to_geodetic(
        res.position_ecef.x,
        res.position_ecef.y,
        res.position_ecef.z,
    );
    println!("Synthetic single-receiver fit (float, no field accuracy claim)");
    println!("  Solved:      lat {lat:.9}° lon {lon:.9}° h {alt:.3}m");
    println!("  3D error:    {:.4} m", res.error_3d_m);
    println!("  Horizontal:  {:.4} m", res.error_h_m);
    println!("  Vertical:    {:.4} m", res.error_v_m);
    println!(
        "  DRMS / σU:   {:.4} / {:.4} m",
        res.sigma_h_m, res.sigma_v_m
    );
    println!("  Clock bias:  {:.1} ns", res.clock_bias_s * 1e9);
    println!("  Clock drift: {:.3} ppb", res.clock_drift_s_s * 1e9);
    println!(
        "  Ambiguity:   max fractional {:.3}",
        res.max_ambiguity_fraction
    );
    println!("  Fix status:  {}", res.fix_status);
    println!(
        "  Satellites:  {} / epochs {}",
        res.n_satellites, res.n_epochs
    );
    println!(
        "  Formal 95% ellipse: a={:.6} b={:.6} m, {:.2} deg from E toward N",
        res.horizontal.major95_m, res.horizontal.minor95_m, res.horizontal.angle_deg
    );
    println!(
        "  Horizontal NEES: {:.4} (nominal threshold {:.4})",
        res.horizontal_nees,
        crate::pnt::CHI2_95_2D
    );
    println!("  Fit: {:?}", res.diagnostics);
    println!("  Converged:   {}", res.converged);
    for note in &res.suggestions {
        println!("    - {note}");
    }
    Ok(())
}

fn cmd_receive_frames(frame_id: Option<&str>) -> Result<()> {
    let frames = receive_all_real_frames()?;
    let selected: Vec<_> = frames
        .iter()
        .filter(|frame| frame_id.map_or(true, |id| frame.frame_id == id))
        .collect();
    if selected.is_empty() {
        anyhow::bail!("no frame matched {:?}", frame_id);
    }
    for frame in &selected {
        println!(
            "{} sat={} q={} {:.9} {:.9} {:.3}m",
            frame.frame_id, frame.satellite_id, frame.q, frame.lat_deg, frame.lon_deg, frame.alt_m
        );
        for stage in &frame.stages {
            println!(
                "  [{}] {}: {}",
                if stage.ok { "ok" } else { "!!" },
                stage.name,
                stage.detail
            );
        }
    }
    println!(
        "frames={} codewords={}",
        selected.len(),
        selected.iter().map(|f| f.q).sum::<u32>()
    );
    Ok(())
}

fn cmd_receive_pss(
    path: &std::path::Path,
    epoch_start: f64,
    epoch_stop: f64,
    step: f64,
    cfo: f64,
) -> Result<()> {
    let max_samples = ((epoch_stop * 250.0 / 480.0) as usize).saturating_add(8_000);
    let iq = read_ci16(path, max_samples)?;
    let result = acquire_pss_250(&iq, epoch_start, epoch_stop, step, cfo)
        .ok_or_else(|| anyhow::anyhow!("no PSS correlation found"))?;
    println!(
        "PSS epoch={:.3} (480 MS/s) score={:.4} cfo={:.3} Hz samples={}",
        result.0,
        result.1,
        cfo,
        iq.len()
    );
    Ok(())
}

fn cmd_receive_iq(
    path: &std::path::Path,
    epoch: f64,
    scale: f64,
    cfo: f64,
    autonomous: bool,
) -> Result<()> {
    let last_480 = epoch + (301.0 * 2112.0 + 64.0 + 2048.0) * scale;
    let max_samples = ((last_480 * 250.0 / 480.0) as usize).saturating_add(8_000);
    let iq = read_ci16(path, max_samples)?;
    let result = if autonomous {
        receive_iq_autonomous(&iq, epoch, cfo)?
    } else {
        receive_iq(&iq, epoch, scale, cfo)?
    };
    println!(
        "H1 {:08X} {:08X}  H2 {:08X?}  Q={} slots={} dir={}",
        result.h1_words[0],
        result.h1_words[1],
        result.h2_words,
        result.q,
        result.slots,
        result.directory_len
    );
    println!(
        "sat={} {:.9}N {:.9}E {:.3}m  gps={}.{:09}",
        result.message.satellite_id,
        result.lat_deg,
        result.lon_deg,
        result.alt_m,
        result.message.gps_second,
        result.message.gps_nano
    );
    Ok(())
}

fn cmd_track_legacy(
    path: &std::path::Path,
    first_epoch: f64,
    period: f64,
    frames: usize,
    cfo: f64,
    adaptive: bool,
) -> Result<()> {
    let last_480 =
        first_epoch + (frames.saturating_sub(1)) as f64 * period + (301.0 * 2112.0 + 64.0 + 2048.0);
    let max_samples = (last_480 as usize).saturating_add(8_000);
    let iq = read_npy_complex64(path, max_samples)?;
    if adaptive {
        let report = track_legacy_adaptive(&iq, first_epoch, cfo, frames)?;
        for frame in &report.frames {
            println!(
                "frame {:02} epoch {:.3} score {:.4} cfo {:.2} H1 {:08X} {:08X} q={} sat={} {:.9} {:.9} {:.1}m",
                frame.frame,
                frame.epoch_480,
                frame.pss_score,
                frame.cfo_hz,
                frame.state.h1_words[0],
                frame.state.h1_words[1],
                frame.state.q,
                frame.state.message.satellite_id,
                frame.state.lat_deg,
                frame.state.lon_deg,
                frame.state.alt_m
            );
        }
        println!(
            "decoded {}/{} frames, period {:.3}, failures {:?}",
            report.frames.len(),
            frames,
            report.period_480,
            report.failures
        );
        return Ok(());
    }
    let results = track_legacy_frames(&iq, first_epoch, period, frames, cfo)?;
    for (index, frame) in results.iter().enumerate() {
        println!(
            "frame {:02} H1 {:08X} {:08X} q={} sat={} {:.9} {:.9} {:.1}m",
            index,
            frame.h1_words[0],
            frame.h1_words[1],
            frame.q,
            frame.message.satellite_id,
            frame.lat_deg,
            frame.lon_deg,
            frame.alt_m
        );
    }
    println!("decoded {} consecutive frames", results.len());
    Ok(())
}

fn cmd_data_audit() -> Result<()> {
    println!("Capture inventory (reported metadata, no runtime IQ probe)");
    let file = crate::code5::load_real_frames()?;
    let replay = receive_all_real_frames()?;
    let ids = file
        .frames
        .iter()
        .map(|f| f.sat_id)
        .collect::<std::collections::BTreeSet<_>>();
    let captures = audit_captures();
    let capture = captures
        .iter()
        .find(|c| c.name.contains("workbook"))
        .ok_or_else(|| anyhow::anyhow!("missing workbook metadata"))?;
    anyhow::ensure!(
        replay.len() == capture.frames && ids.len() == capture.satellites,
        "workbook disagrees with inventory"
    );
    println!(
        "Decoded workbook replay: {} frames, {} distinct IDs, source SHA256 {}",
        replay.len(),
        ids.len(),
        file.source_sha256
    );
    for capture in captures {
        println!(
            "{} | frames={} sats={} simultaneous={} timing_verified={} same_timebase={} receiver_truth={} raw_iq={} precise_orbit_clock={} calibrated_ranges={} ready={}",
            capture.name,
            capture.frames,
            capture.satellites,
            capture.simultaneous_satellites,
            capture.timing_metadata,
            capture.same_timebase,
            capture.receiver_truth,
            capture.raw_iq,
            capture.precise_orbit_clock,
            capture.calibrated_ranges,
            capture.absolute_pnt_ready()
        );
        println!("  {}", capture.notes);
    }
    println!("Original inventory: {}", readiness_summary());
    let qin: serde_json::Value = serde_json::from_str(include_str!("../docs/qin-replay.json"))?;
    let angle: serde_json::Value = serde_json::from_str(include_str!("../docs/starangle.json"))?;
    let field: serde_json::Value = serde_json::from_str(include_str!("../docs/field-audit.json"))?;
    let stats = &angle["summary"];
    println!("Archived field results (not a live RF scan):");
    println!("Qin: {} accepted, {} distinct broadcast states. UT course IQ: {} accepted, {} shared states.",
        qin["accepted"], qin["distinct_states"], field["course"]["accepted"], field["course"]["identical_qin_states"]);
    println!("StarLoc: {} sessions. Grigg: {} images with at least four IDs. Neither supplies calibrated ranges.",
        field["starloc"]["records"].as_array().context("missing StarLoc results")?.len(), field["grigg"]["images_with_four_or_more"]);
    let sl: serde_json::Value = serde_json::from_str(include_str!("../docs/starloc.json"))?;
    let s = &sl["summary"];
    println!("StarLoc single array, simultaneous site count {}, at most {} labels per sample. Fixed TLE median horizontal GNSS discrepancy {} m. No independent centimetre truth.",
        s["simultaneous_sites"], s["max_simultaneous"], s["models"]["fixed"]["median_m"]);
    println!("StarAngle: {} multi-satellite windows (4+ IDs, 1 s bins), {}/{} within 1 cm. Site-assisted labels, TLE and fixed height, no blind 3D validation.",
        stats["multi_windows"], stats["all"]["within_1cm"], stats["all"]["attempts"]);
    let m: serde_json::Value = serde_json::from_str(include_str!("../docs/misko-results.json"))?;
    let ds = &m["ds30_fitted_c"]["all"];
    println!("DS24: {} unique CFO measurements. Conditional nonlinear horizontal errors {} and {} m. No matched precise satellite clocks.",
        m["unique_cfo"], m["ds24"]["DS24-0087"]["models"]["nonlinear_orbit"]["horizontal_error_m"],
        m["ds24"]["DS24-0095"]["models"]["nonlinear_orbit"]["horizontal_error_m"]);
    println!("DS30: {} paired recordings. ALGO08v3 and successor within 1 km on {} and {}. Published scores only.",
        ds["attempts"], ds["installed"]["within_km"], ds["successor"]["within_km"]);
    Ok(())
}

fn cmd_starlink_display(
    tle: &std::path::Path,
    samples: usize,
    out: &std::path::Path,
) -> Result<()> {
    let stats = write_display_catalog(tle, out, samples)?;
    println!(
        "wrote {} satellites ({} skipped) to {}",
        stats.written,
        stats.skipped,
        out.display()
    );
    println!(
        "SGP4 TEME, {} points, display epoch {}, TLE epochs {} .. {}",
        stats.points,
        stats.epoch.to_rfc3339(),
        stats.epoch_min.to_rfc3339(),
        stats.epoch_max.to_rfc3339()
    );
    Ok(())
}

fn cmd_orbit_scene(
    tle: &std::path::Path,
    count: usize,
    samples: usize,
    out: &std::path::Path,
) -> Result<()> {
    let scene = generate_scene_full(tle, count, samples)?;
    if let Some(parent) = out.parent() {
        std::fs::create_dir_all(parent)?;
    }
    std::fs::write(out, serde_json::to_vec_pretty(&scene)?)?;
    println!(
        "wrote {} satellites to {} (TLE epoch {}, {} points)",
        scene.satellites.len(),
        out.display(),
        scene.tle_epoch,
        scene.points_per_orbit
    );
    Ok(())
}
