# Build WebAssembly with the CLI pinned by Cargo.lock on Windows and in CI.
param([string]$PackageDir = 'web/pkg', [string]$ToolDir)
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    $metadata = cargo metadata --locked --format-version 1 --no-deps | ConvertFrom-Json
    if ($LASTEXITCODE) { throw 'Could not read Cargo metadata' }
    $package = $metadata.packages | Where-Object name -eq 'leosop'
    $version = $package.version
    $lock = Get-Content Cargo.lock -Raw
    $bindgenVersion = [regex]::Match($lock, 'name = "wasm-bindgen"\s+version = "([^"]+)"').Groups[1].Value
    if (-not $version -or -not $bindgenVersion) { throw 'Missing package or bindgen version' }
    if (-not $ToolDir) { $ToolDir = Join-Path $metadata.target_directory 'tools' }
    $bindgen = Join-Path $ToolDir 'bin/wasm-bindgen'
    if ($env:OS -eq 'Windows_NT') { $bindgen += '.exe' }
    if (-not (Test-Path -LiteralPath $bindgen) -or (& $bindgen --version) -ne "wasm-bindgen $bindgenVersion") {
        cargo install wasm-bindgen-cli --bin wasm-bindgen --version $bindgenVersion --locked --root $ToolDir
        if ($LASTEXITCODE) { throw 'Failed to install local wasm-bindgen' }
    }
    cargo build --release --locked --target wasm32-unknown-unknown --no-default-features --features wasm
    if ($LASTEXITCODE) { throw 'WASM build failed' }
    $wasm = Join-Path $metadata.target_directory 'wasm32-unknown-unknown/release/leosop.wasm'
    & $bindgen $wasm --target web --out-dir $PackageDir --out-name leosop_wasm
    if ($LASTEXITCODE) { throw 'Bindings failed' }
    $jsPath = Join-Path $PackageDir 'leosop_wasm.js'
    $js = Get-Content -LiteralPath $jsPath -Raw -Encoding UTF8
    $js = $js.Replace("leosop_wasm_bg.wasm", "leosop_wasm_bg.wasm?v=$version")
    $utf8 = [System.Text.UTF8Encoding]::new($false)
    [IO.File]::WriteAllText((Resolve-Path -LiteralPath $jsPath).Path, $js, $utf8)
    $manifest = @{ name = 'leosop'; version = $version; type = 'module'; main = 'leosop_wasm.js'; license = $package.license; private = $true }
    [IO.File]::WriteAllText((Join-Path (Resolve-Path -LiteralPath $PackageDir).Path 'package.json'), ($manifest | ConvertTo-Json), $utf8)
    Write-Output "Built $PackageDir for LeoSOP $version"
} finally {
    Pop-Location
}
