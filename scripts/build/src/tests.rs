use super::*;
use std::path::PathBuf;
use std::sync::atomic::{AtomicU32, Ordering};

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        static ID: AtomicU32 = AtomicU32::new(0);
        let root = env::temp_dir().join(format!(
            "leosop-retain-{}-{}",
            std::process::id(),
            ID.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&root).unwrap();
        let f = Self(root);
        f.put("Cargo.toml", "name = \"leosop\"");
        f.put("src/lib.rs", "");
        f
    }
    fn put(&self, name: &str, content: &str) -> PathBuf {
        let path = self.0.join(name);
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        fs::write(&path, content).unwrap();
        path
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.0).unwrap();
    }
}

#[test]
fn cleanup_is_scoped_repeatable_and_preview_is_read_only() {
    let f = Fixture::new();
    for profile in ["release", "debug", "wasm32-unknown-unknown/release"] {
        f.put(&format!("target/{profile}/.cargo-lock"), "");
    }
    let keep = [
        "target/qin47.bin",
        "target/calibration/report.json",
        "target/tools/bin/wasm-bindgen",
        "target/release/leosop.exe",
        "target/release/leosop-mcp.exe",
        "target/release/libleosop.rlib",
        "target/release/leosop-mcp-vnotes-active-1.exe",
        "target/debug/custom.csv",
        "web/pkg/leosop_wasm_bg.wasm",
        "target/another/debug/deps/my-project",
    ];
    let remove = [
        "target/debug/incremental/work/cache",
        "target/debug/leosop.exe",
        "target/release/deps/hash",
        "target/release/leosop-mcp-v0.1.100-active-42.exe",
        "target/wasm32-unknown-unknown/release/leosop.wasm",
    ];
    for path in keep.iter().chain(&remove) {
        f.put(path, "value");
    }
    Plan::scan(&f.0).unwrap().run(false).unwrap();
    assert!(remove.iter().all(|p| f.0.join(p).is_file()));
    for _ in 0..2 {
        Plan::scan(&f.0).unwrap().run(true).unwrap();
    }
    assert!(remove.iter().all(|p| !f.0.join(p).exists()));
    assert!(keep
        .iter()
        .all(|p| fs::read_to_string(f.0.join(p)).unwrap() == "value"));
}

#[test]
fn refuses_foreign_workspace_and_busy_profiles() {
    let f = Fixture::new();
    let held = File::open(f.put("target/release/.cargo-lock", "")).unwrap();
    held.try_lock().unwrap();
    assert!(Plan::scan(&f.0).is_err());
    drop(held);
    f.put("Cargo.toml", "name = \"another-app\"");
    assert!(Plan::scan(&f.0).is_err());
    let user = f.put("stage/user.iq", "keep");
    assert!(discard(&f.0.join("stage")).is_err());
    assert!(user.is_file());
}

#[test]
fn two_successes_and_a_failed_build_keep_only_the_last_good_result() {
    let f = Fixture::new();
    let stage = f.0.join("stage");
    let dest = f.0.join("release");
    let names = ["cli".into(), "server".into()];
    for version in ["one", "two", "failed"] {
        let result = staged(&stage, || {
            f.put("stage/cli", version);
            if version != "failed" {
                f.put("stage/server", version);
            }
            publish(&stage, &dest, &names)
        });
        assert_eq!(result.is_err(), version == "failed");
        assert!(!stage.exists());
        assert_eq!(fs::read_dir(&dest).unwrap().count(), 2);
    }
    for name in names {
        assert_eq!(fs::read_to_string(dest.join(name)).unwrap(), "two");
    }
}

#[test]
fn a_live_image_does_not_create_a_chain_of_backups() {
    let f = Fixture::new();
    let mapped = f.put("release/leosop-mcp.exe.previous", "mapped");
    let current = f.put("release/leosop-mcp.exe", "old");
    f.put("stage/leosop-mcp.exe", "new");
    publish(
        &f.0.join("stage"),
        &f.0.join("release"),
        &["leosop-mcp.exe".into()],
    )
    .unwrap();
    assert_eq!(fs::read_to_string(&current).unwrap(), "new");
    assert_eq!(fs::read_to_string(&mapped).unwrap(), "mapped");
    compact::reap_servers(&current).unwrap();
    assert!(!mapped.exists());
}

#[test]
fn rollback_on_publish_error() {
    let f = Fixture::new();
    let first = f.put("release/cli", "previous");
    f.put("stage/cli", "new");
    f.put("stage/server", "new");
    let conflict = f.put("release/server/recording", "keep");
    let result = publish(
        &f.0.join("stage"),
        &f.0.join("release"),
        &["cli".into(), "server".into()],
    );
    assert!(result.is_err());
    assert_eq!(fs::read_to_string(first).unwrap(), "previous");
    assert!(conflict.is_file());
}

#[cfg(unix)]
#[test]
fn rejects_linked_build_paths() {
    let f = Fixture::new();
    let input = f.put("measurements/keep.iq", "keep");
    f.put("target/debug/.cargo-lock", "");
    std::os::unix::fs::symlink(input.parent().unwrap(), f.0.join("target/debug/deps")).unwrap();
    assert!(Plan::scan(&f.0).is_err());
    assert!(input.is_file());
}
