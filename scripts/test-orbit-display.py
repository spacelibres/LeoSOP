"""Check the browser's sampled TEME interpolation against direct Python SGP4."""
from datetime import datetime, timezone
import json
from math import cos, dist, sin
from pathlib import Path
import subprocess

from sgp4.api import Satrec, WGS84
from sgp4.propagation import gstime

root = Path(__file__).resolve().parents[1]
script = """
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
const {version}=JSON.parse(readFileSync("web/pkg/package.json","utf8"));
const {loadWasm}=await import("./web/wasm.js?v="+version);
await loadWasm({module_or_path:readFileSync("web/pkg/leosop_wasm_bg.wasm")});
const {epoch, duration, subset, decodeCatalog, frame, update, trajectory, station}=await import("./web/orbit-data.js");
const binary = readFileSync("web/data/starlink-sgp4.bin");
await assert.rejects(decodeCatalog(binary.buffer.slice(0,100)));
const full = await decodeCatalog(binary.buffer);
const site = station(59.92,10.79,50);
assert.equal(full.names.length,10540);
const rows = [];
for (const time of [0,17,43,60,611,1347,2400,3671,duration]) {
  const all = update(frame(full),full,site,time);
  const mini = update(frame(subset),subset,site,time);
  assert.ok(all.xyz.every(Number.isFinite) && all.elevation.every(Number.isFinite));
  if (!time) {
    assert.equal(full.names[all.highest],3046);
    assert.equal(all.visible,90);
    assert.ok(Math.abs(all.elevation[all.highest]-80.06644)<0.00001);
    assert.ok(Math.abs(all.ranges[all.highest]-591.43553)<0.00001);
  }
  for (const [i,name] of subset.names.entries()) {
    const id = full.names.indexOf(name);
    const point = all.xyz.slice(id*3,id*3+3);
    assert.ok(point.every((x,j)=>Math.abs(x-mini.xyz[i*3+j])<0.001));
    if (time%20===0) {
      const path = trajectory(full,id);
      assert.deepEqual(point,path.slice(time*3/20,time*3/20+3));
    }
    rows.push([name,time,...point]);
  }
}
console.log(JSON.stringify({epoch,rows}));
"""
result = json.loads(subprocess.check_output(
    ["node", "--input-type=module", "-e", script], cwd=root))
lines = (root / "data/tle/starlink_gp_20261217.tle").read_text().splitlines()
pairs = {int(lines[i].split()[0].split("-")[1]): lines[i+1:i+3] for i in range(0, len(lines), 3)}
errors = []
for name, seconds, *browser in result["rows"]:
    satellite = Satrec.twoline2rv(*pairs[name], WGS84)
    jd = 2440587.5 + (result["epoch"]/1000 + seconds) / 86400
    status, (x, y, z), _ = satellite.sgp4(int(jd), jd-int(jd))
    assert status == 0
    angle = gstime(jd)
    ecef = [x*cos(angle) + y*sin(angle), y*cos(angle) - x*sin(angle), z]
    errors.append(dist(browser, ecef)*1000)
print(datetime.fromtimestamp(result["epoch"]/1000, timezone.utc),
      f"{len(errors)} positions, max display difference {max(errors):.2f} m")
# Display regression threshold only. Both propagators use the same TLE inputs.
assert max(errors) < 100
