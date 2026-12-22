//! No new non-Rust executables or script runtimes. Legacy file names can
//! be retired independently as their reference results are reproduced.
use std::{collections::BTreeSet, path::Path, process::Command};

const LEGACY: &str = include_str!("legacy-scripts.txt");

fn allowed(path: &str) -> bool {
    // Proof-only sources. No Lean runtime, FFI, or generated solver.
    if path.starts_with("formal/") {
        return matches!(
            path,
            "formal/lean-toolchain"
                | "formal/lakefile.lean"
                | "formal/lake-manifest.json"
                | "formal/LeoSOP.lean"
        );
    }
    if path.ends_with(".rs") || path == "tests/legacy-scripts.txt" {
        return true;
    }
    if ["src/", "tests/", "examples/"]
        .iter()
        .any(|dir| path.starts_with(dir))
    {
        return false;
    }
    if path.starts_with("web/")
        && matches!(
            path.rsplit('.').next(),
            Some("html" | "css" | "js" | "webmanifest")
        )
    {
        return true;
    }
    if matches!(
        path,
        "scripts/check-workspace.js"
            | "scripts/check-orbit-view.js"
            | "scripts/check-site.js"
            | "scripts/check-wasm.mjs"
            | "scripts/test-site.mjs"
    ) {
        return true;
    }
    // Data, documentation and declarative configuration.
    matches!(path, "LICENSE" | ".gitignore")
        || matches!(
            path.rsplit('.').next(),
            Some(
                "json"
                    | "geojson"
                    | "md"
                    | "toml"
                    | "lock"
                    | "yml"
                    | "yaml"
                    | "gitattributes"
                    | "tle"
                    | "bin"
                    | "tsv"
                    | "i16"
                    | "jpg"
                    | "png"
                    | "svg"
                    | "caddy"
                    | "service"
            )
        )
        || LEGACY.lines().any(|name| name == path)
}

#[test]
fn rust_core_and_browser_boundary() {
    for bad in [
        "src/solve.js",
        "scripts/solver.py",
        "mcp/index.ts",
        "scripts/run.sh",
        "examples/app.mjs",
        "web/solver.py",
        "tools/simulator.go",
        "src/solver.lean",
        "formal/solver.lean",
        "scripts/bypass.lean",
    ] {
        assert!(!allowed(bad), "{bad}");
    }
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    if !root.join(".git").exists() {
        return; // Source packages have no Git index.
    }
    let output = Command::new("git")
        .current_dir(root)
        .args(["ls-files", "-z"])
        .output()
        .unwrap();
    assert!(output.status.success());
    let index = String::from_utf8(output.stdout).unwrap();
    let paths: BTreeSet<_> = index.split_terminator('\0').collect();
    for name in LEGACY.lines() {
        assert!(
            paths.contains(name),
            "Retire {name} from tests/legacy-scripts.txt"
        );
    }
    for path in paths {
        assert!(
            allowed(path),
            "Unexpected implementation file {path}. See AGENTS.md"
        );
    }
}
