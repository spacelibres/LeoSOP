# LeoSOP local MCP

The native Rust binary uses the [official Rust MCP SDK](https://github.com/modelcontextprotocol/rust-sdk)
over stdio. It accepts structured requests and uses only in-process calculations
and bundled inputs. No account, network service, path arguments or interpreter
are required at runtime. The browser build excludes this feature.

## Build and verify

Run from the checkout root.

```sh
cargo latest build
cargo latest test
```

The integration test starts the actual binary and checks initialization,
discovery, invalid arguments, native solver agreement and the embedded archives.
Point an MCP client at the absolute path of `target/release/leosop-mcp`
(`.exe` on Windows) with no arguments. Reserve stdout for JSON-RPC.

Trusted Codex project sessions use [.codex/config.toml](../.codex/config.toml)
and [the project skill](../.agents/skills/leosop/SKILL.md). Build once before
first use to cache the dependencies. The project command `cargo latest serve`
starts the published native release binary. If missing, it builds the MCP
offline from the lockfile in disposable storage. Rebuild with `cargo latest build`
after source updates, then restart the client. Reopen the project after configuration
changes. Check discovery with `codex mcp get leosop`. Invoke `$leosop` to
compare a simulated trial with archived evidence.

## Tools

- `leosop_downlink` runs the [downlink monitor](downlink.md) in process.
  Example input is `{"mode":"video","elapsed_ms":14035,"baseline_m":3010,"skew_ns":0.1,"turns":1}`.
  Choose exactly one cursor, elapsed_ms (0–31868 in video/all, 0–7606 in qin)
  or a one-based snapshot (601–919 video, 1–319 all, 1–1009 qin). A snapshot
  selects an exact source row even when two arrivals share a millisecond.
  Optional weak is an attenuation mask 0–255, bit zero for CH 01, zero for qin.
  Use 0–100000 metres east, ±1000 ns B minus A and ±10 whole B register turns.
  The eight entries in channels give IF/RF MHz, counts, age_ms, broadcast
  GPS tag string, source toa_s, ECEF metres, velocity m/s and geodetic
  subpoint in degrees and km. Level is simulated dBFS in video/all or
  measured SINR dB on the single Qin channel. Arrays for plotting are
  omitted from computation and returned empty. The synthetic pair reports
  range difference in metres, delay in ns and errors in mm. No file paths,
  live receiver, absolute origin or receiver fix are supported by this tool.

- `leosop_algorithms` accepts `{}` for the catalogue or `{"family":"phase"}`
  for an exact, unitless family ID. The selected response includes the actual
  Lean declarations and proofs, Rust paths, papers, project links and gaps.
  The `checks` array lists related Rust tests without implying a pass.
  Names under `refs` index `references`. Distances use metres unless explicitly
  scaled, time uses seconds, frequency uses Hz and ambiguity labels use cycles.
  The integer-origin theorem assumes a single continuous arc. Unrecognised IDs
  fail. The server reads bundled [metadata](algorithms.json) and [proof text](../formal/LeoSOP.lean).
  `live_verification` is always false. Use the [verification procedure](verification.md)
  for a particular checkout. A reference link conveys no benchmark result.
- `leosop_experiment` uses the same input as the browser experiment. Example
  input for `leosop_experiment` or `leosop_compare` follows below.
- [`leosop_phase_check`](#carrier-ambiguity-audit) checks independent or shared-reference
  ambiguity candidates, optional independent bounds and paired reset records.
- [`leosop_orbit_clock`](#radial-orbit-and-beam-clocks) fits one epoch and
  reports radial sensitivity and covariance for each beam.
- `leosop_compare` fits all four methods on identical observations. The
  returned configurations identify the methods and supersede input flags.
- `leosop_visibility` takes `{"lat":31.23,"lon":121.47,"alt":19.5,"elapsed_s":0}`.
  It runs direct SGP4 on the bundled 10,540-satellite TLE set, covering 0–4,800 s
  after 2026-12-16 22:00:01.999 UTC. The count uses a 10° mask. Details are
  limited to the highest twelve. These are predicted geometries only.
- `leosop_evidence` takes `{}`. It returns the archived Qin frame timing
  and StarLoc multi-label audits with the repository paths they came from.
  It does not perform a new field experiment.

```json
{"lat":31.23,"lon":121.47,"alt":19.5,"n_sats":8,"n_epochs":80,"seed":42,"trials":10,"scenario":"combined","wls":false,"wnbls":true}
```

Supply WGS84 latitude and longitude in degrees and ellipsoid height in metres.
No tool looks up the server's IP. See `tools/list` for scenarios and required
fields. Use `wls:false` for Huber, `wls:true` for WLS, or `wls:false,wnbls:true`
for clock-constrained fits with optional `arc_drift:true`. The server accepts
one computation at a time, 4–24 satellites, 2–900 epochs, 1–100 trials and
at most 256,000 satellite-epochs per request. Use the native CLI for larger runs.

Experiment summaries include the first successful and first failed trial
when present. Check that solved + failed equals trials. Report 3D centimetre
counts over all attempts. Coverage, RMSE and P95 use converged trials only.
No solutions yields null statistics. Synthetic coverage and historical TLE
visibility cannot demonstrate centimetre performance on Starlink field data.

## Carrier ambiguity audit

`leosop_phase_check` accepts 1–64 float ambiguity estimates in cycles, one
positive variance in cycles squared per channel and a finite, dimensionless
threshold greater than one. The optional `anchors` array must cover the same
channels in the same order and cycle datum. Each bound is an absolute error
limit in [0, 0.5) cycles. A standard deviation cannot serve as this bound.
For a single shared satellite, pass a positive `reference_variance_cycles2`.
Each `variance_cycles2` entry must then exclude that reference term. Omitting
the field selects the independent model. General covariance is unsupported.

```json
{
  "float_cycles": [2.0625, -1.0625],
  "variance_cycles2": [0.25, 0.125],
  "ratio_threshold": 3,
  "anchors": [
    {"center_cycles": 2.125, "max_error_cycles": 0.125},
    {"center_cycles": -0.875, "max_error_cycles": 0.125}
  ]
}
```

The response reports `source=caller_supplied`. In `audit.candidates`, scores
are dimensionless. The ratio is second/best, with a tie returning 1. A zero
best score and positive second score pass the ratio gate with a null ratio.
The older Rust and WASM scalar fields use the largest finite f64 for this case.
The example returns `audit.anchored_candidate=[2,-1]`. Adding one cycle to
both inputs leaves the ratio unchanged but produces `anchor_status=conflict`
on zero-based channels 0 and 1. Omitting anchors yields `missing`. Only a
passing ratio and `consistent` anchors produce an anchored candidate.
Independence and error limits require external evidence. See the
[mathematical assumptions and counterexamples](verification.md).

The [synthetic reset example](origin-example.json) includes optional `origin`.
Supply the station, GPS nanoseconds as decimal strings, ordered target
satellite/beam/arc keys and a final reference key when shared. The record
must match these keys, the station and observation epoch. Each channel
needs a prior paired command (main ±1, witness 0 turns) and 2–256 consecutive
locked latches at `cadence_ns` from the reset edge to the observation.
Fractional phases use [-0.5, 0.5) cycles. Independent cumulative predictions
start at zero and require hard discrepancy bounds in [0, 0.5) cycles.
The controller, logger, receiver, witness, timebase and predictor IDs must
be distinct. Malformed evidence is rejected. A failed reset or bridge vetoes
`anchored_candidate` even if the ratio and anchors pass. A missing record
leaves `local_reset` null. A local reset never sets
`absolute_integer_origin_verified` to true.

## Radial orbit and beam clocks

Send the [synthetic epoch](clock-example.json) to `leosop_orbit_clock`.
Supply one satellite, one GPS epoch (decimal ns text), and 1–256 distinct
station/beam links. Use independent station-clock and propagation corrected
range residuals and positive standard deviations in metres. Projection is
the station-to-satellite unit ray dotted with the outward radial unit vector.
Each beam shares a clock in range metres. The model is
`residual_m = projection * radial_m - clock_m`.
Optional `radial` must be an independent observed minus nominal geocentric
radius at that satellite and epoch in metres, with a positive `sigma_m`.
Zero information returns an error. Read `fit.radial_sigma_m`, each beam's
`clock_sigma_m` and `radial_clock_covariance_m2` as conditional uncertainties.
Check the external information fraction and degrees of freedom. A zero
degree-of-freedom fit has no residual redundancy. See [limits](reference-clock.md).
