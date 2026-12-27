//! Local counter datum, one station and epoch per record. An external
//! controller, a separate register logger and an independent phase prediction
//! must agree. Identifier separation alone cannot verify physical wiring.
use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Debug, Clone, Deserialize, Serialize, PartialEq, Eq, PartialOrd, Ord)]
#[cfg_attr(feature = "mcp", derive(schemars::JsonSchema))]
#[serde(deny_unknown_fields)]
pub struct Channel {
    pub satellite: String,
    pub beam: String,
    pub main_arc: String,
    pub witness_arc: String,
}

#[derive(Debug, Deserialize)]
#[cfg_attr(feature = "mcp", derive(schemars::JsonSchema))]
#[serde(deny_unknown_fields)]
pub struct Command {
    pub channel: Channel,
    pub issued_gps_ns: String,
    pub edge_gps_ns: String,
    pub main_preset_turns: i32,
    pub witness_preset_turns: i32,
}

#[derive(Debug, Deserialize)]
#[cfg_attr(feature = "mcp", derive(schemars::JsonSchema))]
#[serde(deny_unknown_fields)]
pub struct Latch {
    pub gps_ns: String,
    pub main_locked: bool,
    pub witness_locked: bool,
    pub main_turns: i64,
    pub witness_turns: i64,
    pub main_fraction: f64,
    pub witness_fraction: f64,
    /// Independent cumulative phase change from the reset edge, in cycles.
    pub predicted_change_cycles: f64,
    /// Hard total discrepancy bound for each chain, strictly below 0.5.
    pub max_error_cycles: f64,
}

#[derive(Debug, Deserialize)]
#[cfg_attr(feature = "mcp", derive(schemars::JsonSchema))]
#[serde(deny_unknown_fields)]
pub struct ChannelLog {
    pub channel: Channel,
    pub samples: Vec<Latch>,
}

#[derive(Debug, Deserialize)]
#[cfg_attr(feature = "mcp", derive(schemars::JsonSchema))]
#[serde(deny_unknown_fields)]
pub struct OriginRecord {
    pub station: String,
    pub controller_id: String,
    pub recorder_id: String,
    pub receiver_id: String,
    pub witness_id: String,
    pub timebase_id: String,
    pub predictor_id: String,
    pub epoch_gps_ns: String,
    pub cadence_ns: u32,
    /// Commands and logs use the target order, then the common reference if present.
    pub commands: Vec<Command>,
    pub logs: Vec<ChannelLog>,
}

#[derive(Debug, Deserialize)]
#[cfg_attr(feature = "mcp", derive(schemars::JsonSchema))]
#[serde(deny_unknown_fields)]
pub struct OriginEvidence {
    /// Identities from the measurement stream, independent of the logger.
    pub station: String,
    pub epoch_gps_ns: String,
    pub targets: Vec<Channel>,
    pub reference: Option<Channel>,
    pub record: OriginRecord,
}

#[derive(Debug, Serialize)]
pub struct ChannelCheck {
    pub channel: Channel,
    pub edge_gps_ns: String,
    pub samples: usize,
    pub preset_matched: bool,
    pub first_failed_index: Option<usize>,
    pub max_discrepancy_cycles: f64,
}

#[derive(Debug, Serialize)]
pub struct OriginReport {
    pub station: String,
    pub epoch_gps_ns: String,
    pub channels: Vec<ChannelCheck>,
    pub local_reset_consistent: bool,
    pub absolute_integer_origin_verified: bool,
}

fn time(s: &str) -> Result<u64> {
    let t = s
        .parse::<u64>()
        .context("GPS nanoseconds must be unsigned decimal strings")?;
    ensure!(t.to_string() == s, "non-canonical GPS timestamp");
    Ok(t)
}

fn identifier(id: &str) -> bool {
    !id.trim().is_empty() && id.trim() == id && id.len() <= 128
}

// Difference the integer register first. Conversion of large absolute
// registers to floating point before differencing can hide a one-cycle jump.
fn change(now: i64, initial: i64, frac: f64, origin: f64) -> Result<f64> {
    let turns = i128::from(now) - i128::from(initial);
    ensure!(
        turns.abs() < (1_i128 << 40),
        "counter change outside supported range"
    );
    Ok(turns as f64 + (frac - origin))
}

pub fn check_origin(
    evidence: &OriginEvidence,
    targets: usize,
    shared: bool,
) -> Result<OriginReport> {
    let record = &evidence.record;
    ensure!(
        record.station == evidence.station
            && record.epoch_gps_ns == evidence.epoch_gps_ns
            && evidence.targets.len() == targets
            && evidence.reference.is_some() == shared
            && evidence
                .targets
                .iter()
                .chain(evidence.reference.iter())
                .eq(record.commands.iter().map(|c| &c.channel)),
        "reset receipts do not match observed station, epoch, targets and reference"
    );
    let ids = [
        &record.controller_id,
        &record.recorder_id,
        &record.receiver_id,
        &record.witness_id,
        &record.timebase_id,
        &record.predictor_id,
    ];
    ensure!(
        identifier(&record.station)
            && ids.iter().all(|s| identifier(s))
            && ids.into_iter().collect::<BTreeSet<_>>().len() == ids.len(),
        "missing or reused hardware identity"
    );
    let count = targets
        .checked_add(usize::from(shared))
        .context("invalid channel count")?;
    ensure!(
        (1..=64).contains(&targets)
            && record.commands.len() == count
            && record.logs.len() == count
            && record.cadence_ns > 0,
        "incomplete reset evidence or invalid cadence"
    );
    let epoch = time(&record.epoch_gps_ns)?;
    let mut channels = Vec::with_capacity(count);
    let mut seen = BTreeSet::new();
    for (command, log) in record.commands.iter().zip(&record.logs) {
        let key = &command.channel;
        ensure!(
            key == &log.channel
                && [&key.satellite, &key.beam, &key.main_arc, &key.witness_arc]
                    .iter()
                    .all(|s| identifier(s))
                && seen.insert((&key.satellite, &key.beam)),
            "unbound, repeated or missing channel"
        );
        let edge = time(&command.edge_gps_ns)?;
        ensure!(
            time(&command.issued_gps_ns)? < edge
                && edge < epoch
                && command.witness_preset_turns == 0
                && matches!(command.main_preset_turns, -1 | 1),
            "need prior independent paired command with witness zero and main ±1"
        );
        ensure!(
            (2..=256).contains(&log.samples.len()),
            "need 2–256 latches per channel"
        );
        let first = &log.samples[0];
        ensure!(
            first.predicted_change_cycles == 0.,
            "prediction must begin at reset"
        );
        let matched =
            first.main_turns == i64::from(command.main_preset_turns) && first.witness_turns == 0;
        let mut failed = (!matched).then_some(0);
        let mut worst = 0.0_f64;
        for (i, s) in log.samples.iter().enumerate() {
            let expected = edge
                .checked_add(i as u64 * u64::from(record.cadence_ns))
                .context("time overflow")?;
            ensure!(
                time(&s.gps_ns)? == expected && expected <= epoch,
                "latch gap or wrong epoch"
            );
            ensure!(
                (-0.5..0.5).contains(&s.main_fraction)
                    && (-0.5..0.5).contains(&s.witness_fraction)
                    && (0.0..0.5).contains(&s.max_error_cycles)
                    && s.predicted_change_cycles.is_finite(),
                "invalid principal phase, prediction or bound"
            );
            let dm = change(
                s.main_turns,
                first.main_turns,
                s.main_fraction,
                first.main_fraction,
            )?;
            let dw = change(
                s.witness_turns,
                first.witness_turns,
                s.witness_fraction,
                first.witness_fraction,
            )?;
            let residual = (dm - s.predicted_change_cycles)
                .abs()
                .max((dw - s.predicted_change_cycles).abs());
            worst = worst.max(residual);
            if !s.main_locked || !s.witness_locked || residual > s.max_error_cycles {
                failed.get_or_insert(i);
            }
        }
        ensure!(
            log.samples.last().unwrap().gps_ns == record.epoch_gps_ns,
            "history ends before observation"
        );
        channels.push(ChannelCheck {
            channel: key.clone(),
            edge_gps_ns: command.edge_gps_ns.clone(),
            samples: log.samples.len(),
            preset_matched: matched,
            first_failed_index: failed,
            max_discrepancy_cycles: worst,
        });
    }
    Ok(OriginReport {
        station: record.station.clone(),
        epoch_gps_ns: record.epoch_gps_ns.clone(),
        local_reset_consistent: channels.iter().all(|row| row.first_failed_index.is_none()),
        absolute_integer_origin_verified: false,
        channels,
    })
}
