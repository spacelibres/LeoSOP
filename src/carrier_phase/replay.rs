//! Pinned WUT0/WUT1 GPS L1 control. No modulo correction or receiver truth.
use super::audit_phase_model;
use anyhow::{ensure, Context, Result};
use serde::Serialize;
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    fs::File,
    io::{BufRead, BufReader, Read, Seek},
    path::Path,
};
use zip::ZipArchive;

type Epoch = BTreeMap<u8, f64>;

fn archive(dir: &Path, name: &str) -> Result<ZipArchive<File>> {
    let sources: serde_json::Value =
        serde_json::from_str(include_str!("../../docs/splitter-sources.json"))?;
    let mut file = File::open(dir.join(name))?;
    let mut hash = Sha256::new();
    std::io::copy(&mut file, &mut hash)?;
    ensure!(
        sources[name]["sha256"] == format!("{:x}", hash.finalize()),
        "wrong archive {name}"
    );
    file.rewind()?;
    Ok(ZipArchive::new(file)?)
}

// Only the verified WUT 3.04 layout. Require clean LLI on both endpoints.
fn hour(file: impl Read, receiver: usize, h: usize) -> Result<Vec<Epoch>> {
    let mut lines = BufReader::new(file).lines();
    let mut header = [false; 5];
    for row in lines.by_ref() {
        let line = row?;
        match line.get(60..).unwrap_or_default().trim() {
            "RINEX VERSION / TYPE" => header[0] = line[..9].trim() == "3.04",
            "REC # / TYPE / VERS" => {
                header[1] = line[..20].trim() == ["3069597", "4100503"][receiver]
            }
            "MARKER NAME" => header[2] = line[..60].trim() == format!("WUT{receiver}"),
            "TIME OF FIRST OBS" => header[3] = &line[48..51] == "GPS",
            "SYS / # / OBS TYPES" if line.starts_with('G') => {
                header[4] = line[..60]
                    .split_whitespace()
                    .skip(2)
                    .take(2)
                    .eq(["C1C", "L1C"]);
            }
            "RCV CLOCK OFFS APPL" => ensure!(line[..6].trim() == "0", "clock adjusted"),
            "END OF HEADER" => break,
            _ => {}
        }
    }
    ensure!(
        header.iter().all(|b| *b),
        "wrong WUT receiver, time or signal"
    );
    let mut result = Vec::with_capacity(3600);
    for t in 0..3600 {
        let row = lines.next().context("missing WUT second")??;
        let fields: Vec<_> = row.split_whitespace().collect();
        ensure!(
            fields.len() >= 9
                && fields[0] == ">"
                && fields[1] == "2024"
                && fields[2].parse::<usize>()? == 3
                && fields[3].parse::<usize>()? == 8
                && fields[4].parse::<usize>()? == h
                && fields[5].parse::<usize>()? == t / 60
                && fields[6].parse::<f64>()? == (t % 60) as f64
                && matches!(fields[7], "0" | "1"),
            "unexpected epoch {row}"
        );
        let mut phases = Epoch::new();
        for _ in 0..fields[8].parse::<usize>()? {
            let line = lines.next().context("missing satellite")??;
            if fields[7] != "0"
                || !line.starts_with('G')
                || !matches!(line.get(33..34), Some("0" | " "))
            {
                continue;
            }
            let phase = line[19..33].trim();
            if phase.is_empty() {
                continue;
            }
            let prn = line[1..3].parse()?;
            let cycles: f64 = phase.parse()?;
            ensure!(
                cycles.is_finite() && phases.insert(prn, cycles).is_none(),
                "bad phase"
            );
        }
        result.push(phases);
    }
    ensure!(lines.next().is_none(), "extra epochs");
    Ok(result)
}

#[derive(Serialize, Default)]
struct Comparison {
    both_pass: usize,
    both_reject: usize,
    decision_changed: usize,
    different_labels_when_both_pass: usize,
    max_best_score_change: f64,
    max_second_score_change: f64,
}

impl Comparison {
    fn compare(&mut self, increments: &[f64], shared: bool) -> Result<()> {
        let solve = |reference: usize| -> Result<_> {
            let x: Vec<_> = increments
                .iter()
                .enumerate()
                .filter(|(i, _)| *i != reference)
                .map(|(_, v)| v - increments[reference])
                .collect();
            let v = vec![if shared { 1. } else { 2. }; x.len()];
            let audit = audit_phase_model(&x, &v, shared.then_some(1.), 3., None)?;
            let mut labels = audit.candidates.best;
            labels.insert(reference, 0);
            let datum = labels[0];
            for n in &mut labels {
                *n -= datum;
            }
            Ok((
                audit.ratio_passed,
                labels,
                audit.candidates.best_score,
                audit.candidates.second_score,
            ))
        };
        let a = solve(0)?;
        let b = solve(increments.len() - 1)?;
        self.max_best_score_change = self.max_best_score_change.max((a.2 - b.2).abs());
        self.max_second_score_change = self.max_second_score_change.max((a.3 - b.3).abs());
        match (a.0, b.0) {
            (true, true) => {
                self.both_pass += 1;
                self.different_labels_when_both_pass += usize::from(a.1 != b.1);
            }
            (false, false) => self.both_reject += 1,
            _ => self.decision_changed += 1,
        }
        Ok(())
    }
}

pub fn replay_wut(dir: &Path) -> Result<serde_json::Value> {
    let mut a = archive(dir, "WUT000POL_R_2024068.zip")?;
    let mut b = archive(dir, "WUT100POL_R_2024068.zip")?;
    let mut shared = Comparison::default();
    let mut diagonal = Comparison::default();
    let mut attempted = 0;
    let mut insufficient = 0;
    for h in 0..24 {
        let name =
            |i| format!("WUT{i}00POL_R_2024068/WUT{i}00POL_R_2024068{h:02}00_01H_01S_MO.rnx");
        let left = hour(a.by_name(&name(0))?, 0, h)?;
        let right = hour(b.by_name(&name(1))?, 1, h)?;
        for t in 1..3600 {
            attempted += 1;
            let d: Vec<_> = left[t]
                .iter()
                .filter_map(|(prn, phase)| {
                    Some(
                        (right[t].get(prn)? - phase)
                            - (right[t - 1].get(prn)? - left[t - 1].get(prn)?),
                    )
                })
                .collect();
            if d.len() < 4 {
                insufficient += 1;
                continue;
            }
            shared.compare(&d, true)?;
            diagonal.compare(&d, false)?;
        }
    }
    Ok(
        serde_json::json!({"source":"WUT0/WUT1 2024-03-08 GPS L1C common antenna",
        "manifest":"docs/splitter-sources.json","hour_files":48,"within_hour_pairs":attempted,
        "insufficient_clean_satellites":insufficient,"eligible":attempted-insufficient,
        "test":"lowest vs highest PRN, one-second double-difference increments",
        "unit_pre_reference_variances":true,"ratio_threshold":3.0,
        "shared":shared,"diagonal_approximation":diagonal,
        "independent_reset_records":false,"absolute_integer_truth":false,"position_test":false}),
    )
}
