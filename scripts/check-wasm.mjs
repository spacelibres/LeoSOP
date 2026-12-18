// After the release CLI and web package are built, run from the project root.
// The numerical tolerance checks reproducibility, not field accuracy.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { initSync, experiment, version } from "../web/pkg/leosop_wasm.js";

initSync({ module: readFileSync("web/pkg/leosop_wasm_bg.wasm") });
const cli = resolve(process.platform === "win32" ? "target/release/leosop.exe" : "target/release/leosop");
const archive = JSON.parse(readFileSync("web/data/calibration.json", "utf8"));
assert.equal(archive.length, 8);
let checked = 0;
let maxDelta = 0;
for (const { config, statistics: baseline } of archive) {
  const args = ["experiment"];
  for (const [key, value] of Object.entries(config)) {
    if (key === "wls") {
      if (value) args.push("--wls");
    } else {
      args.push("--" + key.replaceAll("_", "-"), String(value));
    }
  }
  const native = JSON.parse(execFileSync(cli, args, {maxBuffer: 16 * 1024 * 1024}));
  const wasm = experiment(config);
  assert.equal(version(), native.version);
  assert.deepEqual(wasm.config, native.config);
  assert.deepEqual(wasm.failures, native.failures);
  assert.equal(wasm.solved, native.solved);
  assert.equal(wasm.samples.length, wasm.solved);
  assert.equal(native.samples.length, native.solved);
  assert.equal(wasm.solved + wasm.failures.length, config.trials);
  assert.equal(wasm.statistics.covered, baseline.covered);
  assert.ok(Math.abs(wasm.statistics.p95_h_m - baseline.p95_h_m) < 1e-6);
  for (const [i, row] of native.samples.entries()) {
    const w = wasm.samples[i];
    assert.equal(w.seed, row.seed);
    assert.equal(w.covered, row.covered);
    const delta = Math.abs(w.error_3d_m - row.error_3d_m);
    assert.ok(delta < 1e-6, "3D error differs at seed " + row.seed);
    maxDelta = Math.max(maxDelta, delta);
    checked++;
  }
  console.log(config.scenario, config.wls ? "WLS" : "Huber", wasm.solved, "solved");
}
assert.equal(checked, 4000);
console.log({ version: version(), checked, maxDeltaMetres: maxDelta });
