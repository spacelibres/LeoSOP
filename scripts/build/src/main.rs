//! Dependency-free driver for local builds. Only the final artifacts leave
//! the private staging directory. Cargo's registry and other projects are out of scope.
mod compact;
#[cfg(test)]
mod tests;
use compact::{exists, Plan};
use std::env::{self, consts::EXE_SUFFIX};
use std::fs::{self, File};
use std::io::{self, Error};
use std::path::Path;
use std::process::Command;

const OWNER: &str = "LeoSOP disposable Cargo output v1\n";
const STAGE: &str = "target/.leosop-build";

fn discard(stage: &Path) -> io::Result<()> {
    if exists(stage)? {
        let marker = stage.join(".owner");
        if !exists(&marker)? || fs::read_to_string(marker)? != OWNER {
            return Err(Error::other(
                "refusing to remove unrecognised build directory",
            ));
        }
        fs::remove_dir_all(stage)?;
    }
    Ok(())
}

fn staged(stage: &Path, task: impl FnOnce() -> io::Result<()>) -> io::Result<()> {
    discard(stage)?;
    fs::create_dir(stage)?;
    fs::write(stage.join(".owner"), OWNER)?;
    let result = task();
    discard(stage)?;
    result
}

fn run(command: &mut Command) -> io::Result<()> {
    let status = command.status()?;
    if status.success() {
        Ok(())
    } else {
        Err(Error::other(format!(
            "{:?} exited with {status}",
            command.get_program()
        )))
    }
}

fn cargo(args: &[&str]) -> io::Result<()> {
    run(Command::new(env!("CARGO"))
        .args(args)
        .arg("--locked")
        .env("CARGO_TARGET_DIR", STAGE)
        .env("CARGO_BUILD_BUILD_DIR", STAGE))
}

// Roll back earlier replacements if any later file cannot be installed.
// On Windows one live server can keep its image mapped until it exits.
fn publish(source: &Path, dest: &Path, names: &[String]) -> io::Result<()> {
    if !exists(dest)? {
        fs::create_dir(dest)?;
    }
    let mut installed = Vec::new();
    for (index, name) in names.iter().enumerate() {
        let src = source.join(name);
        let dst = dest.join(name);
        let previous = dest.join(format!("{name}.previous"));
        let mapped = name == "leosop-mcp.exe" && index + 1 == names.len() && dst.is_file();
        if !exists(&src)?
            || !src.is_file()
            || src.metadata()?.len() == 0
            || (exists(&previous)? && !mapped)
        {
            return Err(Error::other(format!(
                "incomplete build or pending replacement: {name}"
            )));
        }
        exists(&dst)?;
    }
    let result = (|| {
        for (index, name) in names.iter().enumerate() {
            let dst = dest.join(name);
            let previous = dest.join(format!("{name}.previous"));
            // A single running Windows session may still hold the older
            // image. Replace the inactive last file directly in that case.
            if name == "leosop-mcp.exe" && index + 1 == names.len() && previous.exists() {
                fs::rename(source.join(name), dst)?;
                continue;
            }
            let old = if dst.is_file() {
                fs::rename(&dst, &previous)?;
                Some(previous)
            } else {
                None
            };
            installed.push((dst.clone(), old));
            fs::rename(source.join(name), dst)?;
        }
        Ok(())
    })();
    for (dst, old) in installed.into_iter().rev() {
        if result.is_err() {
            if dst.is_file() {
                fs::remove_file(&dst)?;
            }
            if let Some(old) = old {
                fs::rename(old, dst)?;
            }
        } else if let Some(old) = old {
            if let Err(e) = fs::remove_file(&old) {
                eprintln!("Deferred {}: {e}", old.display());
            }
        }
    }
    result
}

fn native(server_only: bool) -> io::Result<()> {
    let mut files = Vec::new();
    let mut args = vec![
        "build",
        "--release",
        "--no-default-features",
        "--features",
        "mcp",
        "--bin",
        "leosop-mcp",
    ];
    if server_only {
        args.push("--offline");
    }
    cargo(&args)?;
    // Feature variants share the cdylib path. Publish the default
    // library last so it is never replaced by the MCP-only variant.
    if !server_only {
        cargo(&["build", "--release"])?;
        files.push(format!("leosop{EXE_SUFFIX}"));
        files.push("libleosop.rlib".into());
        files.push(format!(
            "{}leosop{}",
            env::consts::DLL_PREFIX,
            env::consts::DLL_SUFFIX
        ));
        if cfg!(target_env = "msvc") {
            files.push("leosop.dll.lib".into());
        }
    }
    files.push(format!("leosop-mcp{EXE_SUFFIX}"));
    publish(
        &Path::new(STAGE).join("release"),
        Path::new("target/release"),
        &files,
    )
}

fn web() -> io::Result<()> {
    let pkg = Path::new(STAGE).join("pkg");
    run(Command::new("pwsh")
        .args([
            "-NoProfile",
            "-File",
            "scripts/build-web.ps1",
            "-PackageDir",
        ])
        .arg(&pkg)
        .args(["-ToolDir", "target/tools"])
        .env("CARGO_TARGET_DIR", STAGE)
        .env("CARGO_BUILD_BUILD_DIR", STAGE))?;
    exists(Path::new("web"))?;
    let files = [
        "leosop_wasm.js",
        "leosop_wasm.d.ts",
        "leosop_wasm_bg.wasm",
        "leosop_wasm_bg.wasm.d.ts",
        "package.json",
    ]
    .map(String::from);
    publish(&pkg, Path::new("web/pkg"), &files)
}

fn build_lock() -> io::Result<File> {
    let path = Path::new("target/.leosop-build.lock");
    exists(path)?;
    let lock = File::options()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .open(path)?;
    lock.try_lock()
        .map_err(|_| Error::other("another LeoSOP build is running"))?;
    Ok(lock)
}

fn serve(server: &Path) -> io::Result<()> {
    // A previously mapped Windows executable can be removed only once the
    // last client releases it. Never hold the build lock during an MCP session.
    let reap = || {
        if let Ok(_lock) = build_lock() {
            if let Err(e) = compact::reap_servers(server) {
                eprintln!("MCP image cleanup: {e}");
            }
        }
    };
    reap();
    let result = run(&mut Command::new(server));
    reap();
    result
}

fn main() -> io::Result<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    let mode = match args.as_slice() {
        [] => "build",
        [arg] => arg.as_str(),
        _ => "",
    };
    let target = Path::new("target");
    if !exists(target)? || !Path::new("scripts/build/Cargo.toml").is_file() {
        return Err(Error::other("run cargo latest from the LeoSOP root"));
    }
    let release = target.join("release");
    exists(&release)?;
    let server = release.join(format!("leosop-mcp{EXE_SUFFIX}"));
    if mode == "serve" && exists(&server)? {
        return serve(&server);
    }
    let lock = build_lock()?;
    let stage = Path::new(STAGE);
    match mode {
        "preview" | "clean" => {
            let plan = Plan::scan(Path::new("."))?;
            if mode == "clean" {
                discard(stage)?;
            }
            plan.run(mode == "clean")
        }
        "build" => {
            compact::reap_servers(&server)?;
            staged(stage, || native(false))
        }
        "web" => staged(stage, web),
        "test" => staged(stage, || {
            cargo(&["test", "--manifest-path", "scripts/build/Cargo.toml"])?;
            cargo(&["test"])?;
            cargo(&[
                "test",
                "--no-default-features",
                "--features",
                "mcp",
                "--test",
                "mcp",
            ])
        }),
        "serve" => {
            staged(stage, || native(true))?;
            drop(lock);
            serve(&server)
        }
        _ => Err(Error::other(
            "usage: cargo latest [build|web|test|preview|clean|serve]",
        )),
    }
}
