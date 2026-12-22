//! Read-only algorithm inventory. Checking Lean belongs to the offline verifier.
use anyhow::{bail, ensure, Context, Result};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

const LEAN: &str = include_str!("../formal/LeoSOP.lean");
pub const TOOLCHAIN: &str = include_str!("../formal/lean-toolchain");
pub const LOCK: &str = include_str!("../formal/lake-manifest.json");

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Reference {
    pub kind: String,
    pub title: String,
    pub url: String,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Family {
    pub id: String,
    pub algorithm: String,
    pub rust: Vec<String>,
    pub checks: Vec<String>,
    pub refs: Vec<String>,
    pub theorems: Vec<String>,
    pub scope: String,
    pub limitations: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Catalog {
    pub references: BTreeMap<String, Reference>,
    pub families: Vec<Family>,
}

impl Catalog {
    pub fn load() -> Result<Self> {
        Ok(serde_json::from_str(include_str!(
            "../docs/algorithms.json"
        ))?)
    }

    pub fn theorems(&self) -> BTreeSet<&str> {
        self.families
            .iter()
            .flat_map(|f| f.theorems.iter().map(String::as_str))
            .collect()
    }
}

// Each proof occupies a single paragraph. Serve the actual assumptions and
// proof text to the caller, including the units and domain in the family row.
fn source(name: &str) -> Result<String> {
    let text = LEAN.replace("\r\n", "\n");
    let start = text
        .find(&format!("\ntheorem {name} "))
        .context("missing theorem")?
        + 1;
    let (proof, _) = text[start..]
        .split_once("\n\n")
        .context("unterminated theorem")?;
    ensure!(proof.contains(":="), "incomplete theorem");
    Ok(proof.into())
}

pub fn query(family: Option<&str>) -> Result<Value> {
    let mut catalog = Catalog::load()?;
    let mut proofs = BTreeMap::new();
    if let Some(id) = family {
        catalog.families.retain(|row| row.id == id);
        let [row] = catalog.families.as_slice() else {
            bail!("Unknown algorithm family. Omit family to list IDs.")
        };
        catalog.references.retain(|key, _| row.refs.contains(key));
        for name in &row.theorems {
            proofs.insert(name, source(name)?);
        }
    }
    let lock: Value = serde_json::from_str(LOCK)?;
    let mathlib = lock["packages"]
        .as_array()
        .context("bad lock")?
        .iter()
        .find(|pkg| pkg["name"] == "mathlib")
        .context("missing mathlib")?;
    Ok(json!({
        "version": env!("CARGO_PKG_VERSION"),
        "source": "docs/algorithms.json",
        "formal_source": "formal/LeoSOP.lean",
        "toolchain": TOOLCHAIN.trim(),
        "mathlib_rev": mathlib["rev"],
        "theorem_count": catalog.theorems().len(),
        "live_verification": false,
        "scope": "partial_mathematical_properties",
        "limits": "Only the named model properties under their hypotheses. No Rust equivalence, reproduction of reference results, or certified field accuracy.",
        "verify": "cargo run --locked --no-default-features --example verify_math",
        "families": catalog.families,
        "references": catalog.references,
        "proofs": proofs
    }))
}
