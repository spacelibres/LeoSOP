//! Offline proof checker. Never linked into the server or browser.
use anyhow::{ensure, Context, Result};
use leosop::science::{Catalog, LOCK, TOOLCHAIN};
use serde_json::Value;
use std::{collections::BTreeSet, io::Write, path::Path, process::Command};

fn output(command: &mut Command) -> Result<String> {
    let result = command
        .output()
        .with_context(|| format!("running {command:?}"))?;
    let stdout = String::from_utf8(result.stdout)?;
    let stderr = String::from_utf8_lossy(&result.stderr);
    ensure!(result.status.success(), "{command:?}\n{stderr}\n{stdout}");
    if !stderr.is_empty() {
        eprint!("{stderr}");
    }
    Ok(stdout)
}

fn check_report(report: &str, mut expected: BTreeSet<&str>) -> Result<()> {
    ensure!(!expected.is_empty(), "empty theorem catalogue");
    for line in report.lines().filter(|l| !l.is_empty()) {
        let (name, result) = line
            .strip_prefix("'LeoSOP.")
            .and_then(|l| l.split_once("' "))
            .with_context(|| format!("unexpected Lean output: {line}"))?;
        ensure!(
            expected.remove(name),
            "unexpected or duplicate report for {name}"
        );
        if result == "does not depend on any axioms" {
            continue;
        }
        let axioms = result
            .strip_prefix("depends on axioms: [")
            .and_then(|s| s.strip_suffix(']'))
            .context("missing axiom report")?;
        for axiom in axioms.split(", ") {
            ensure!(
                matches!(axiom, "propext" | "Classical.choice" | "Quot.sound"),
                "unapproved dependency of {name}: {axiom}"
            );
        }
    }
    ensure!(expected.is_empty(), "missing reports: {expected:?}");
    Ok(())
}

fn main() -> Result<()> {
    let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("formal");
    let lock: Value = serde_json::from_str(LOCK)?;
    for pkg in lock["packages"].as_array().context("missing packages")? {
        let name = pkg["name"].as_str().context("missing package name")?;
        let path = dir.join(".lake/packages").join(name);
        let rev = output(
            Command::new("git")
                .current_dir(&path)
                .args(["rev-parse", "HEAD"]),
        )?;
        ensure!(rev.trim() == pkg["rev"], "wrong revision for {name}");
        let dirty = output(Command::new("git").current_dir(&path).args([
            "status",
            "--porcelain",
            "--untracked-files=no",
        ]))?;
        ensure!(dirty.is_empty(), "modified dependency {name}: {dirty}");
        println!("{name} {}", rev.trim());
    }
    let version =
        output(
            Command::new("lake")
                .current_dir(&dir)
                .args(["env", "lean", "--version"]),
        )?;
    let pinned = TOOLCHAIN
        .trim()
        .strip_prefix("leanprover/lean4:v")
        .context("invalid toolchain")?;
    ensure!(
        version.contains(&format!("version {pinned},")),
        "wrong Lean version: {version}"
    );
    println!("{}", version.trim());

    let catalog = Catalog::load()?;
    let names = catalog.theorems();
    let source = std::fs::read_to_string(dir.join("LeoSOP.lean"))?;
    let declarations: Vec<_> = source
        .lines()
        .filter_map(|l| l.strip_prefix("theorem "))
        .filter_map(|l| l.split_whitespace().next())
        .collect();
    ensure!(
        declarations.len() == names.len()
            && declarations.into_iter().collect::<BTreeSet<_>>() == names,
        "theorem catalogue and Lean source differ"
    );
    let mut file = tempfile::Builder::new()
        .prefix("Audit")
        .suffix(".lean")
        .tempfile_in(&dir)?;
    writeln!(file, "{source}")?;
    for name in &names {
        ensure!(
            name.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_'),
            "invalid name"
        );
        writeln!(file, "#print axioms LeoSOP.{name}")?;
    }
    file.flush()?;
    let report = output(
        Command::new("lake")
            .current_dir(&dir)
            .args(["env", "lean", "-DwarningAsError=true"])
            .arg(file.path().file_name().unwrap()),
    )?;
    check_report(&report, names.clone())?;
    print!("{report}");
    println!(
        "Checked {} named theorems in {} families. Scope: mathematical models only.",
        names.len(),
        catalog.families.len()
    );
    Ok(())
}

#[test]
fn rejects_missing_extra_or_unapproved_axioms() {
    let expected = BTreeSet::from(["a"]);
    let ok = "'LeoSOP.a' depends on axioms: [propext, Quot.sound]";
    check_report(ok, expected.clone()).unwrap();
    for bad in [
        String::new(),
        format!("{ok}\n{ok}"),
        ok.replace("propext", "sorryAx"),
        ok.replace("Quot.sound", "LeoSOP.assumed"),
        ok.replace(".a'", ".b'"),
    ] {
        assert!(check_report(&bad, expected.clone()).is_err(), "{bad}");
    }
}
