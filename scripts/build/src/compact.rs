//! Prune legacy, in-place Cargo builds only. Research data also lives in target/.
use std::fs::{self, File};
use std::io::{self, ErrorKind};
use std::path::{Path, PathBuf};

const LOCKS: [&str; 3] = [".cargo-lock", ".cargo-build-lock", ".cargo-artifact-lock"];
const INTERMEDIATE: [&str; 5] = [".fingerprint", "build", "deps", "incremental", "examples"];

pub(super) fn exists(path: &Path) -> io::Result<bool> {
    let info = match path.symlink_metadata() {
        Ok(info) => info,
        Err(err) if err.kind() == ErrorKind::NotFound => return Ok(false),
        Err(err) => return Err(err),
    };
    #[cfg(windows)]
    let linked = {
        use std::os::windows::fs::MetadataExt;
        info.file_attributes() & 0x400 != 0 // includes junctions
    };
    #[cfg(not(windows))]
    let linked = info.is_symlink();
    if linked {
        return Err(io::Error::other(format!("linked path: {}", path.display())));
    }
    Ok(true)
}

fn old_server(name: &str) -> bool {
    if name == "leosop-mcp.exe.previous" {
        return true;
    }
    let Some((version, pid)) = name
        .strip_prefix("leosop-mcp-v")
        .and_then(|s| s.strip_suffix(".exe"))
        .and_then(|s| s.split_once("-active-"))
    else {
        return false;
    };
    version.split('.').count() == 3
        && version
            .split('.')
            .chain([pid])
            .all(|n| !n.is_empty() && n.bytes().all(|b| b.is_ascii_digit()))
}

pub(super) fn reap_servers(server: &Path) -> io::Result<()> {
    if exists(server)? && server.is_file() {
        for entry in fs::read_dir(server.parent().unwrap())? {
            let entry = entry?;
            if entry.file_name().to_str().is_some_and(old_server)
                && exists(&entry.path())?
                && entry.file_type()?.is_file()
            {
                remove_output(&entry.path())?;
            }
        }
    }
    Ok(())
}

fn remove_output(path: &Path) -> io::Result<()> {
    match fs::remove_file(path) {
        Err(err)
            if cfg!(windows)
                && err.kind() == ErrorKind::PermissionDenied
                && path
                    .file_name()
                    .and_then(|n| n.to_str())
                    .is_some_and(old_server) =>
        {
            eprintln!("Deferred mapped MCP image: {}", path.display());
            Ok(())
        }
        result => result,
    }
}

fn disposable(name: &str, debug: bool, packaged_wasm: bool) -> bool {
    match name {
        "leosop.d" | "leosop-mcp.d" | "libleosop.d" | "leosop.pdb" | "leosop_mcp.pdb"
        | "leosop.dll.exp" => true,
        "leosop" | "leosop.exe" | "leosop-mcp" | "leosop-mcp.exe" | "leosop.dll"
        | "leosop.dll.lib" | "libleosop.so" | "libleosop.dylib" => debug,
        "leosop.wasm" | "libleosop.rlib" => debug || packaged_wasm,
        _ => false,
    }
}

#[derive(Default)]
pub(super) struct Plan {
    // Keep every lock until the entire pass is finished.
    locks: Vec<File>,
    files: Vec<PathBuf>,
    dirs: Vec<PathBuf>,
}

impl Plan {
    fn profile(&mut self, path: &Path, debug: bool, packaged_wasm: bool) -> io::Result<()> {
        if !exists(path)? || !exists(&path.join(".cargo-lock"))? {
            return Ok(());
        }
        for lock in LOCKS {
            let name = path.join(lock);
            if exists(&name)? {
                let file = File::options().read(true).write(true).open(&name)?;
                file.try_lock()
                    .map_err(|e| io::Error::other(format!("{}: {e}", name.display())))?;
                self.locks.push(file);
            }
        }
        for entry in fs::read_dir(path)? {
            let entry = entry?;
            let name = entry.file_name();
            let Some(name) = name.to_str() else { continue };
            let item = entry.path();
            if INTERMEDIATE.contains(&name) && exists(&item)? && item.is_dir() {
                self.dirs.push(item);
            } else if (disposable(name, debug, packaged_wasm)
                || (old_server(name) && path.join("leosop-mcp.exe").is_file()))
                && exists(&item)?
                && item.is_file()
            {
                self.files.push(item);
            }
        }
        Ok(())
    }

    pub(super) fn scan(root: &Path) -> io::Result<Self> {
        let root = root.canonicalize()?;
        let manifest = fs::read_to_string(root.join("Cargo.toml"))?;
        if !manifest.lines().any(|s| s == r#"name = "leosop""#)
            || !root.join("src/lib.rs").is_file()
        {
            return Err(io::Error::other("expected LeoSOP checkout root"));
        }
        let mut plan = Self::default();
        let target = root.join("target");
        if !exists(&target)? {
            return Ok(plan);
        }
        let wasm = target.join("wasm32-unknown-unknown");
        let packaged = root.join("web/pkg/leosop_wasm_bg.wasm").is_file();
        for profile in ["debug", "release"] {
            plan.profile(&target.join(profile), profile == "debug", false)?;
            if exists(&wasm)? {
                plan.profile(&wasm.join(profile), profile == "debug", packaged)?;
            }
        }
        Ok(plan)
    }

    pub(super) fn run(&self, apply: bool) -> io::Result<()> {
        for dir in &self.dirs {
            println!("Cargo intermediate: {}", dir.display());
            if apply {
                // remove_dir_all does not traverse symlinks inside the tree.
                fs::remove_dir_all(dir)?;
            }
        }
        for path in &self.files {
            println!("Build output: {}", path.display());
            if apply {
                remove_output(path)?;
            }
        }
        Ok(())
    }
}
