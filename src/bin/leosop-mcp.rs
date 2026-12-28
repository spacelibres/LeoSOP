//! Local, read-only MCP adapter. stdout belongs exclusively to the SDK.
use std::sync::Arc;

use anyhow::{ensure, Result};
use chrono::DateTime;
use leosop::{
    carrier_phase::{audit_observation, origin::OriginEvidence, CycleAnchor},
    clock::radial,
    core::coordinates::valid_station,
    orbit::{passes::find_visible_satellites_from_entries, tle::parse_tle_text},
    pnt::experiment::{self, Experiment, Report},
    receiver::downlink::{Mode, Monitor},
};
use rmcp::{
    handler::server::wrapper::Parameters,
    model::{CallToolResult, Implementation, ServerCapabilities, ServerConfig},
    tool, tool_handler, tool_router, ServerHandler, ServiceExt,
};
use schemars::JsonSchema;
use serde::Deserialize;
use serde_json::{json, Value};
use tokio::sync::Semaphore;

const VERSION: &str = env!("CARGO_PKG_VERSION");
const CATALOG: &str = include_str!("../../data/tle/starlink_gp_20261217.tle");
const EPOCH_MS: i64 = 1_797_458_401_999;

#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
struct Visibility {
    /// WGS84 latitude in degrees.
    lat: f64,
    /// WGS84 longitude in degrees, east positive.
    lon: f64,
    /// WGS84 ellipsoid height in metres.
    alt: f64,
    /// Seconds after the archived display epoch, 0 through 4800.
    #[schemars(range(min = 0, max = 4800))]
    elapsed_s: u32,
}

#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
struct Empty {}

#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
struct DownlinkQuery {
    /// video (mixed schedule), all (8 simultaneous synthetic slots), qin (original arrival order).
    mode: String,
    /// Milliseconds from playback start. 0–31868 mixed or 0–7606 Qin.
    elapsed_ms: Option<i32>,
    /// Alternative to elapsed_ms. One-based absolute snapshot number, including any pre-roll.
    snapshot: Option<usize>,
    /// Simulated eastward spacing (metres).
    baseline_m: f64,
    /// B minus A timing offset in nanoseconds.
    skew_ns: f64,
    /// B common register offset, whole cycles.
    turns: i32,
    /// Optional attenuation bitmask (CH01 is bit 0), mixed modes only.
    weak: Option<u8>,
}

#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
struct AlgorithmQuery {
    /// Omit for the catalogue, or select one exact family ID such as clock.
    family: Option<String>,
}

#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
struct PhaseQuery {
    /// Float ambiguities in cycles, ordered by target.
    #[schemars(length(min = 1, max = 64))]
    float_cycles: Vec<f64>,
    /// Positive independent target variances in cycles squared, excluding any shared term.
    #[schemars(length(min = 1, max = 64))]
    variance_cycles2: Vec<f64>,
    /// Single shared reference variance in cycles squared, before differencing.
    reference_variance_cycles2: Option<f64>,
    /// Optional independent paired reset command and raw latch history.
    origin: Option<OriginEvidence>,
    /// Dimensionless second/best score threshold, strictly greater than one.
    ratio_threshold: f64,
    /// Optional independent ambiguity estimates with hard absolute bounds below half a cycle.
    anchors: Option<Vec<CycleAnchor>>,
}

#[derive(Clone)]
struct LeoSop(Arc<Semaphore>);

fn error(message: &str) -> CallToolResult {
    CallToolResult::structured_error(json!({"error": message}))
}

impl LeoSop {
    // Keep stdio responsive during a fit. A cancelled RPC cannot free the
    // permit while its blocking job is still using the CPU.
    async fn compute(
        &self,
        work: impl FnOnce() -> Result<Value> + Send + 'static,
    ) -> CallToolResult {
        let Ok(permit) = self.0.clone().try_acquire_owned() else {
            return error("A computation is running. Retry after it finishes.");
        };
        match tokio::task::spawn_blocking(move || {
            let _permit = permit;
            work()
        })
        .await
        {
            Ok(Ok(value)) => CallToolResult::structured(value),
            Ok(Err(e)) => error(&e.to_string()),
            Err(_) => error("Computation did not complete"),
        }
    }
}

fn summary(report: Report) -> Value {
    json!({
        "version": report.version, "source": report.source, "config": report.config,
        "solved": report.solved, "failed": report.failures.len(),
        "statistics": report.statistics, "epoch_interval_s": report.epoch_interval_s,
        "first_failure": report.failures.first(),
        "first_solution": report.samples.first()
    })
}

fn check_budget(config: &Experiment) -> Result<()> {
    ensure!((4..=24).contains(&config.n_sats) && (2..=900).contains(&config.n_epochs)
        && (1..=100).contains(&config.trials)
        && config.n_sats * config.n_epochs * config.trials <= 256_000,
        "MCP requires 4–24 satellites, 2–900 epochs, 1–100 trials and at most 256000 satellite-epochs");
    Ok(())
}

#[tool_router]
impl LeoSop {
    #[tool(
        description = "Replay eight downlink slots or the Qin 1009-frame archive. Output includes a synthetic station pair, not a field fix. No file access.",
        annotations(read_only_hint = true, open_world_hint = false)
    )]
    async fn leosop_downlink(&self, Parameters(q): Parameters<DownlinkQuery>) -> CallToolResult {
        self.compute(move || {
            let mode: Mode = serde_json::from_value(json!(q.mode))?;
            let monitor = Monitor::new(mode, q.weak.unwrap_or(0))?;
            let view = match (q.elapsed_ms, q.snapshot) {
                (Some(ms), None) => monitor.view(ms, q.baseline_m, q.skew_ns, q.turns, false)?,
                (None, Some(index)) => {
                    monitor.snapshot(index, q.baseline_m, q.skew_ns, q.turns, false)?
                }
                _ => anyhow::bail!("provide exactly one of elapsed_ms or snapshot"),
            };
            Ok(serde_json::to_value(view)?)
        })
        .await
    }
    #[tool(
        description = "Audit 1–64 cycle estimates with independent target variances and optional single shared reference variance. Check optional reset logs and independent cycle bounds. No field certification.",
        annotations(read_only_hint = true, open_world_hint = false)
    )]
    fn leosop_phase_check(&self, Parameters(q): Parameters<PhaseQuery>) -> CallToolResult {
        if !(1..=64).contains(&q.float_cycles.len()) {
            return error("MCP requires 1–64 carrier channels");
        }
        match audit_observation(
            &q.float_cycles,
            &q.variance_cycles2,
            q.reference_variance_cycles2,
            q.ratio_threshold,
            q.anchors.as_deref(),
            q.origin.as_ref(),
        ) {
            Ok(audit) => CallToolResult::structured(json!({
                "version": VERSION,
                "source": "caller_supplied",
                "model": if q.reference_variance_cycles2.is_some() {"shared_reference"} else {"independent_cycles"},
                "reference_variance_cycles2": q.reference_variance_cycles2,
                "ratio_threshold": q.ratio_threshold,
                "algorithm_family": "phase",
                "audit": audit,
                "limits": "Local reset is not absolute range. Hardware independence, phase predictions and anchor bounds require external evidence."
            })),
            Err(e) => error(&e.to_string()),
        }
    }

    #[tool(
        description = "Estimate one satellite radial correction and a clock per beam from 1–256 synchronous, station-corrected links. Optional independent radius correction. GPS ns text, metres and dimensionless projections. Independent measurement errors assumed.",
        annotations(read_only_hint = true, open_world_hint = false)
    )]
    fn leosop_orbit_clock(&self, Parameters(epoch): Parameters<radial::Epoch>) -> CallToolResult {
        if epoch.links.len() > 256 {
            return error("MCP requires 1–256 links");
        }
        match radial::fit(&epoch) {
            Ok(fit) => CallToolResult::structured(json!({
                "version":VERSION,"source":"caller_supplied","algorithm_family":"clock","fit":fit,
                "limits":"One linearized epoch, independent errors, y = projection * radial_m - clock_m. No field truth or onboard to transmit clock transfer."
            })),
            Err(e) => error(&e.to_string()),
        }
    }

    #[tool(
        description = "Run a seeded synthetic LeoSOP experiment at WGS84 lat/lon (degrees), alt (ellipsoid metres). Return aggregate statistics, first solution and first failure. Limit 256000 satellite-epochs across up to 100 trials.",
        annotations(read_only_hint = true, open_world_hint = false)
    )]
    async fn leosop_experiment(
        &self,
        Parameters(config): Parameters<Experiment>,
    ) -> CallToolResult {
        self.compute(move || {
            check_budget(&config)?;
            ensure!(!config.wls || !config.wnbls, "Select either WLS or WNBLS");
            Ok(summary(experiment::run(config)?))
        })
        .await
    }

    #[tool(
        description = "Compare four fits on the same synthetic observations at WGS84 lat/lon (degrees), alt (metres). Method flags are superseded by the paired methods. Same limits as leosop_experiment.",
        annotations(read_only_hint = true, open_world_hint = false)
    )]
    async fn leosop_compare(&self, Parameters(config): Parameters<Experiment>) -> CallToolResult {
        self.compute(move || {
            check_budget(&config)?;
            Ok(json!({"source":"synthetic","reports":experiment::compare(config)?.map(summary)}))
        })
        .await
    }

    #[tool(
        description = "Archived Starlink SGP4 geometry from 2026-12-16T22:00:01.999Z. Count satellites at least 10 degrees up and return the highest 12. Historical geometry only.",
        annotations(read_only_hint = true, open_world_hint = false)
    )]
    async fn leosop_visibility(&self, Parameters(v): Parameters<Visibility>) -> CallToolResult {
        self.compute(move || {
            ensure!(valid_station(v.lat, v.lon, v.alt), "Invalid WGS84 station");
            ensure!(v.elapsed_s <= 4800, "elapsed_s must be in 0..=4800");
            let time = DateTime::from_timestamp_millis(EPOCH_MS + i64::from(v.elapsed_s) * 1000)
                .ok_or_else(|| anyhow::anyhow!("Invalid catalog epoch"))?;
            let entries = parse_tle_text(CATALOG);
            let visible =
                find_visible_satellites_from_entries(&entries, v.lat, v.lon, v.alt, time, 10.0);
            let top: Vec<_> = visible.iter().take(12).map(|s| json!({
                "satellite":s.name,"norad_id":s.norad_id,"elevation_deg":s.elevation_deg,
                "azimuth_deg":s.azimuth_deg,"range_m":s.range_m,"range_rate_m_s":s.range_rate_ms
            })).collect();
            Ok(
                json!({"source":"archived_tle_sgp4","catalog":"starlink_gp_20261217.tle",
                "utc":time,"catalog_size":entries.len(),"minimum_elevation_deg":10,
                "count":visible.len(),"highest":top}),
            )
        })
        .await
    }

    #[tool(
        description = "List algorithm families or select one by ID for Rust paths, papers, projects, Lean statements and gaps. Bundled metadata only. Never infers field accuracy or a live CI result.",
        annotations(read_only_hint = true, open_world_hint = false)
    )]
    fn leosop_algorithms(&self, Parameters(query): Parameters<AlgorithmQuery>) -> CallToolResult {
        match leosop::science::query(query.family.as_deref()) {
            Ok(result) => CallToolResult::structured(result),
            Err(e) => error(&e.to_string()),
        }
    }

    #[tool(
        description = "Read bundled Qin timing and StarLoc observation audits. These archived summaries do not certify a centimetre field fix.",
        annotations(read_only_hint = true, open_world_hint = false)
    )]
    fn leosop_evidence(&self, Parameters(_): Parameters<Empty>) -> CallToolResult {
        let records = [
            (
                "docs/qin-timing.json",
                include_str!("../../docs/qin-timing.json"),
            ),
            (
                "docs/starloc-complete78.json",
                include_str!("../../docs/starloc-complete78.json"),
            ),
        ];
        let mut evidence = json!({"source":"archived_audit","version":VERSION});
        for (name, raw) in records {
            let Ok(report) = serde_json::from_str::<Value>(raw) else {
                return error("Invalid bundled audit");
            };
            evidence[name] = report;
        }
        CallToolResult::structured(evidence)
    }
}

#[tool_handler]
impl ServerHandler for LeoSop {
    fn get_info(&self) -> ServerConfig {
        ServerConfig::new(ServerCapabilities::builder().enable_tools().build())
            .with_server_info(Implementation::new("leosop", VERSION))
            .with_instructions("Keep simulations, historical geometry and field evidence separate. Aggregate centimetre rates use all attempts.")
    }
}

#[tokio::main(flavor = "current_thread")]
async fn main() -> Result<()> {
    let service = LeoSop(Arc::new(Semaphore::new(1)))
        .serve(rmcp::transport::stdio())
        .await?;
    service.waiting().await?;
    Ok(())
}
