<p align="center">
  <img src="web/assets/leosop-horizontal-primary.svg?v=0.1.106" width="240" alt="LeoSOP" />
</p>

<h1 align="center">LeoSOP</h1>

<p align="center">
  A <a href="https://spacelibre.cn">spacelibre</a> project ·
  single-receiver autonomous positioning from LEO downlink signals
  (pseudorange + carrier phase + Doppler). All numerical work runs in Rust/WASM.
</p>

<p align="center">
  <a href="https://leosop.com">leosop.com</a> ·
  <a href="https://github.com/spacelibres/LeoSOP">GitHub</a>
</p>

## Website languages

Use the globe in the header to search 227 language and script options.
The [experiment](https://www.leosop.com/?lang=en), [diagnostics](https://www.leosop.com/?lang=fr#diagnostics),
[downlink replay](https://www.leosop.com/downlink.html?lang=ar) and
[self-test](https://www.leosop.com/selftest.html?lang=zh-Hant) share the same
language preference. See [translation coverage and checks](docs/languages.md)
for fallback rules and limitations.

## Rust interfaces

### Local build policy

From the checkout root use the dependency-free Rust driver.

| Command | Result |
| --- | --- |
| `cargo latest build` | Current native CLI, library and MCP in `target/release` |
| `cargo latest web` | Current browser bindings in `web/pkg` using the existing PowerShell 7 build |
| `cargo latest test` | Build retention tests, Rust tests and the MCP stdio integration test |
| `cargo latest preview` | List old in-place Cargo outputs eligible for removal |
| `cargo latest clean` | Remove old build intermediates, debug outputs and obsolete MCP copies |

Each managed build uses the private `target/.leosop-build` directory and
discards it on success or failure. An interrupted build is reclaimed on the
next managed build or cleanup. Only a complete output set replaces the last
successful build. Windows can retain a mapped executable until its client
exits. The next cleanup or MCP launch retries removal. Keeping no application
dependency cache trades build speed for disk space.

Direct Cargo commands, including the individual examples and verification
commands below, bypass the driver. Run `cargo latest clean` after them even
if they fail. The release script runs this cleanup before tagging. Do not
delete all of `target`. Recordings, calibration results, the build driver
and wasm-bindgen share it with Cargo. Put evidence outside Cargo-owned
`deps`, `build`, `examples`, `.fingerprint` and `incremental` directories.

### Native tools

The [local MCP server and project skill](docs/mcp.md) expose the same
Rust solver used by the CLI and browser. See [project boundaries](AGENTS.md)
before adding a new tool or a numerical workflow.

The [eight-channel downlink monitor](https://www.leosop.com/downlink.html)
replays two asynchronous recordings through a simulated IF bank, displays
the 1009 Qin frames in arrival order, and accepts local CI16LE spectral
snapshots. See the [replay and two-station protocol](docs/downlink.md).
The simulated station pair does not establish a field fix.

## Mathematical evidence for AI clients

The [algorithm catalogue](docs/algorithms.json) maps Rust sources to papers,
comparison projects, theorem names and open questions. Ask the native MCP
tool `leosop_algorithms` for `{}` or `{"family":"clock"}`. Follow the
[verification guide](docs/verification.md) to reproduce the 57 Lean/Mathlib4
proofs across 18 families and run the separate Rust checks. Coverage is
partial. Field accuracy still needs synchronised observations and independent
survey truth.

[`leosop_phase_check`](docs/mcp.md#carrier-ambiguity-audit) supports independent
channels or a common reference satellite and can veto inconsistent hardware
reset logs. [`leosop_orbit_clock`](docs/mcp.md#radial-orbit-and-beam-clocks)
fits a radial correction and one clock per beam. See the [WUT replay and
IGS geometry experiment](docs/reference-clock.md) for observations, controlled
injections and remaining limits.

## Field measurements

See the [public data audit and reproduction commands](docs/field.md),
[source manifest](docs/field-sources.json) and [StarAngle results](docs/starangle.json).
The [Misko replay](docs/misko.md) independently fits two five-minute DS24 scans,
checks 24 receiver-control experiments and recomputes 455 paired position scores.
Neither scan demonstrates centimetre accuracy.

The [StarLoc replay](docs/starloc.md) checks all eleven sessions against
separately recorded GNSS logs. The three channels share a single array.
Spectral checks distinguish sparse IQ windows from complete recording files.
The [network estimator](docs/network-pnt.md) solves per-epoch satellite position
corrections and beam clocks jointly using calibrated reference stations, then
positions a separate receiver. Its numerical study is synthetic. No StarLoc
epoch provides the network observations required for this test.
In 52 measured sessions the fixed-height Doppler-rate fit reached 10 mm
in 0 cases. Four sessions contained at least one second with four or more
assigned satellite IDs. Their median surface chord error was 8.22 km.
The publisher used station coordinates to assign satellite identities.
Neither precise signal clocks nor independently surveyed 3D truth were
available for a blind centimeter-level test.

The [short-arc estimator](docs/network-arc.md) uses multiple epochs to estimate
satellite position and velocity, beam clocks and drift. A separate static user
can combine pseudoranges and range rates with propagated correction uncertainty.
The paired benchmarks are synthetic.

The [carrier extension](docs/network-carrier.md) adds same-beam double
differences, float ambiguities and optional validated integer fixing. In a
deliberately miscalibrated simulation, all 95 accepted integer sets were wrong.
A separate phase calibration is essential.

In the [Qin replay](docs/qin-timing.md), the first broadcast state predicted
the next 992 broadcast positions with 109.48 mm 3D RMS disagreement over
7.61 seconds. This is a same-source check without independent orbit truth.

For receiver acquisition and phase safety see [station capture and calibration](docs/station-capture.md).
Integer fixing requires independent channel checks throughout the observation arc.
A monitor that bypasses the faulty hardware can still admit wrong integers.

The [Sentinel-1A propagation control](docs/sentinel-orbit.md) compares two gravity models
against precise orbits withheld from the estimator. This test measures spacecraft orbit error.
It cannot validate a Starlink receiver position.

A [three-site GPS timing experiment](docs/cors-control.md) uses a held NOAA L1 phase-center
coordinate and seven disjoint three-hour windows. Its short-baseline results do not
establish centimeter accuracy for Starlink.

The [StarLoc phase replay](docs/starloc-phase.md) measures short-term channel-pair changes
on real IQ. The constant-offset control explains why phase stability alone cannot
certify carrier integer fixing.

[Qin gravity-model replay](docs/qin-timing.md) reports both the short-arc broadcast
comparison and its limitations. Neither model has independent Starlink orbit truth here.

The [split-reference procedure](docs/split-reference.md) now requires receiver reversals,
temperature coverage and signed pilot observations before integer fixing. Earlier
single-path calibration records remain usable for float analysis only.

The [WUT splitter replay](docs/splitter-control.md) checks a real common antenna and
two receiver clocks. Its zero-baseline closure measures relative consistency,
with no independent Starlink positioning or integer truth.

The [final carrier output check](docs/output-phase.md) compares a second same-site
receiver to a frozen pre-arc reference. A fault already present during that reference
can remain invisible. Field integer integrity has not been established.

[Startup phase checks](docs/startup-phase.md) compare frozen receiver histories with separate signed counter and I/Q logs. The paired trials include a shared whole-turn error that passes both checks.

[Measured startup sensitivity](docs/startup-grid.md) covers 288 GPS zero-baseline blocks. A digital shift of 0.99 cycles passed every fractional check. The [StarLoc replay](docs/starloc-phase.md) now includes 20 of 33 long channels.

[Joint StarLoc IQ replay](docs/starloc-common.md) checks all labels at exactly the same sample. Of 5,434 disjoint windows, 90 passed both spectral and phase-change checks. The array has one site and no independent beam or position truth.

[Paired tracker origins](docs/phase-origin.md) check commanded local offsets before integer fixing. Logs without independent reset receipts remain usable for float estimation. A fault shared by both replicas can still pass.

[Continuous StarLoc phase replay](docs/starloc-coherence.md) compares disjoint intervals on either side of the same time boundary at four integration lengths. The updated snapshot covers 24 of 33 long channels.

[Three-site GPS replay](docs/cors-week.md) tests seven new days of real data. The additional phase check reduced the 3D RMS from 23.55 to 5.71 mm on a 76 m static baseline. One of 49 scheduled windows had missing epochs.

[StarLoc recording audit](docs/starloc-compare.md) separates each new field replay from previously checked windows. The 25-channel snapshot adds obs_10 and preserves the prior multi-label cohort.

[Complete StarLoc multi-label audit](docs/starloc-complete.md) checks the raw IQ at all 12,194 track-table epochs with two or more simultaneous labels. The single-array field data still lack a synchronized second site and independent beam calibration.

[GPS orbit and clock replay](docs/cors-net.md) compares joint updates with interpolation on 13 stations. The bounded updates still degrade relative clock agreement on the held day.

[Common-mode GPS test](docs/cors-common.md) separates simultaneous local phase steps from changes seen at remote stations. It cannot recover a constant offset present at lock.

[Per-beam witness continuity](docs/witness-continuity.md) detects modeled phase steps that can cancel across receivers and sites. The simulations report both false rejections and unchanged ambiguity-origin risk.

[Complete 33-channel StarLoc replay](docs/beam-track.md) tests all 11 sessions, including obs_4 and obs_6. A single track's differential phase passed for 308 ms. Simultaneous labels passed the separate joint criterion for at most 42 ms.

[Receiver counter reset](docs/reset.md) verifies the first witness register and phase history before integer fixing. This requires a new hardware capability and does not recover absolute propagation integers.

[Clock and radial orbit comparison](docs/cors-clock.md) reduces relative GPS clock RMS from 54.08 to 18.86 mm using height-dependent delay. No regional orbit mode met the precision threshold.

[Cross-station waveform audit](docs/field-waveform.md) checks sample counters, burst assignments and measured delays. Only same-array controls and simulated station inputs are available.

[PPS measurements and ephemeris coverage](docs/pps.md) include hardware counter checks on simulated inputs. None of 81 historical StarLoc track queries returned operator data.

[Blind GPS protocol](docs/cors-blind.md) freezes 105 three-hour windows and antenna eligibility rules before reference scoring.

[GPS results](docs/cors-blind.md) give 24 of 70 eligible three-hour windows within 1 cm. A third pair with a radome mismatch remains diagnostic.

[External radial constraints](docs/cors-orbit.md) compare ESA and IGS positions with regional GPS phase data and separate three injection cases.

[Second GPS block](docs/cors-orbit.md) shows a 0.053 mm clock RMS reduction but higher P95 and radial RMS. No change to the default estimator.

[Clock-free radius observations](docs/radial.md) constrain the LEO reference adjustment through a joint covariance. The three-way LEO comparison is synthetic.

[Swarm laser ranging](docs/swarm-slr.md) tests orbit geometry on 14 real stations. The held station range RMS remains 85.28 m.

[Position and integer integrity](docs/position-integrity.md) profiles persistent faults and compares paired survey ties. The eight controlled scenarios include a shared, erroneous survey offset that passes both checks.

[Swarm orbit and station holdouts](docs/swarm-orbit.md) compare the frozen laser orbits with ESA COM trajectories and independently solve ten laser stations. All available measurements are controls on other satellites.

[STARLINK-30178 onboard GPS](docs/ut-30178.md) adds 1,440 observation epochs. Time alignment is inferred, L5 has gross discrepancies, and the alternating L1 comparisons are internal checks only.

[Onboard short arcs](docs/onboard-arc.md) pair every sixth epoch with past-only orbit fits and audit repeated slots and millisecond L5 offsets without treating held-out GPS as truth.

[Frame clock transfer](docs/beam-transfer.md) binds picosecond comparator records to scheduled bursts, checks common and beam-specific errors before fitting, and reports radial correlations and position effects. Physical calibration is still missing.

[Multi-orientation integrity](docs/mount-survey.md) checks antenna calibration and external mark distances independently. Simulation includes both a translated receiver solution and a common reference-frame error.

## Evidence and scope

The [LEO PNT research review](docs/leo-pnt-review.md) compares field results,
simulations and precision requirements for Starlink, other signals of opportunity
and dedicated navigation systems. The [searchable literature index](docs/leo-pnt-catalog.tsv)
contains 903 candidates from 55 queries. Its tags record mentions in titles
and abstracts. The [centimetre evidence audit](docs/leo-pnt-centimeter-audit.md)
identifies what each of the 91 matching records actually measured or modeled.
See [the search script](scripts/leo_literature.py) to rebuild it.

LeoSOP is a **simulation and receiver research instrument**. The main path
generates synthetic states and observations for a static receiver. A separate
receiver decodes archived IQ to broadcast state. No included capture validates
an absolute receiver position against an independent surveyed location.

| Input | What is checked | What remains untested |
|---|---|---|
| Synthetic constellation | Static weighted float estimator and error relative to generated truth | Atmospheric, propagation-time, hardware and orbit errors in the field |
| Calibrated multi-track input | Independent synthetic light-time model, clock correction and survey isolation | Field accuracy with external orbit and beam clock products |
| 31 archived Code 5 frames | Header, directory and state replay | RF acquisition, independent receiver truth |
| External UT and legacy IQ | Anchored decoding and single-track replication | Simultaneous multi-satellite ranging |
| Rotated 11.9 GHz broadcast track | Numerical stress test using 32 virtual tracks | Earth visibility and real simultaneous geometry |
| TLE catalog | SGP4 visualization | Independent orbit accuracy and receiver positioning |

The baseline single-station solver uses pseudorange, float carrier phase, Doppler
and its time derivative. It estimates per-epoch clock offsets, starting
drift and drift rate, position and one float offset per continuous arc.
No reference station or TLE enters the solve. Truth enters scoring only.
See [the measurement model](docs/system-explained.md) and [scientific audit](docs/scientific-audit.md).

For seed 42, 8 satellites and 80 epochs the **single synthetic realization**
has 12.9 mm 3D error and 1.5 mm horizontal error. A per-run horizontal DRMS
of 6.8 mm is a covariance statistic. The nominal 95% ellipse uses both
horizontal eigenvalues. Huber weights make the inverse information matrix
an approximation. Near-integer labels never imply integer resolution.

## Clock-constrained batch positioning

See the [research review, equations, input format and results](docs/precision.md)
and [16-group benchmark](web/data/precision.json). The optional WNBLS model
estimates a stochastic two-state clock at each epoch, detects discontinuities,
and fits one relative delay per arc. Use `--arc-drift` to estimate relative
slopes as well. The clock datum is an arbitrary reference arc. These clock
outputs cannot establish absolute time.

```sh
cargo run --release --locked -- experiment --wnbls --arc-drift --scenario combined --n-sats 12 --n-epochs 800 --seed 46000 --trials 500
cargo run --release --locked --example corrected_batch > target/demo-corrected.json
cargo run --release --locked -- fit-batch target/demo-corrected.json
python scripts/calibrate.py --precision
```

The synthetic combined test spans 79.9 s at 10 Hz with twelve uninterrupted
tracks except for injected jumps. 500/500 attempts had 3D error at most
10 mm (P95 6.76 mm). With the same seeds and a 31.9 s window, only 13/500
met that threshold. Both runs assume known satellite states and clocks.
The example generates simulated inputs. The `fit-batch` CLI accepts corrected
observations without truth coordinates or simulated error labels.
The original CLI estimator remains available without `--wnbls`.

## Calibrated multi-satellite sessions

The native CLI joins common-clock measurements to external satellite and
signal-specific orbit/clock products. It iterates geometric light time and
Earth rotation, fits a static site and optionally scores against a separate
survey. See [input format, assumptions and replay results](docs/session.md).
The example below generates synthetic data with an independent Python model.

```sh
cargo latest build
python scripts/check-session.py
python scripts/check-session.py --paired-trials 100
cargo run --release --locked -- solve-session target/session-demo/observations.json target/session-demo/products.json --survey target/session-demo/survey.json
cargo run --release --locked -- check-orbit
```

In the [paired synthetic test](docs/session-paired.json), 97/100 solutions
were within 10 mm in 3D with nominal products. With the same observations and
a common 20 mm shift along the ECEF Z axis in the orbit products, 0/100 met
the threshold. All fits converged. The test isolates one systematic error
at a single simulated site.

`check-orbit --trace target/legacy.json` also accepts the IQ traces described
below. Its leave-one-out error measures broadcast interpolation consistency.
Neither the broadcast timestamps nor the wrapped phases provide calibrated
absolute ranges for `solve-session`.

## Qin exemplar replay

[Qin et al. (2026)](https://doi.org/10.1038/s44459-026-00075-6) released
[exemplar frames and IQ](https://rnl-data.ae.utexas.edu/datastore/supplementaryMaterial/qin-starlink-pilots/).
Place the MAT from `exemplar-frames-data/` and `raw-iq-data/exemplar250-257.zip`
under `data/field/qin/`. Python 3.11+, numpy and h5py are required.

```sh
cargo latest build
python scripts/replay-qin.py
```

The adapter reads only the first 20 data slots after SSS from `yDataSoft`.
Rust removes pilot bins and PN rotation, estimates header gain, and verifies
both headers, MCS-5 parity and the directory CRC before parsing the leading
state fields. No hard decisions, TLE, station coordinates or expected ID
are supplied to the decoder. All 1009 frames yielded ID 31848. The
[replay summary](docs/qin-replay.json) records 993 distinct states over
7.61 s of receive time. Repeated identical states count once for orbit
interpolation. Conflicting states at one timestamp are rejected.

Independent processing of the author's 50 ms IQ slice matched all seven
complete exemplar frames by ID, time, position, velocity and arrival to
within one sample. Frame 257 is incomplete. The two paths overlap and
provide one satellite. Interpolation residuals do not measure absolute
position accuracy. The full trace stays in `target/qin-replay/`.

To rerun the [forward timing and held-out state tests](docs/qin-timing.md),
use `python scripts/fetch-field.py qin course` and then
`python scripts/replay-qin.py --course data/field/ut/starlink_ku.bin`.
The two IQ sources yielded 17 further broadcast epochs from the same satellite.

Data credit (CC BY 4.0): Wenkai Qin, Mark L. Psiaki, John R. Bowman and
Todd E. Humphreys, UT Austin. The summary is derived by LeoSOP.

## Product web app

- **Station settings** start with a [GeoJS public-IP estimate and local
  NOAA ETOPO height grid](web/THIRD_PARTY.md#station-estimates). The browser
  contacts GeoJS on first use, reset or explicit refresh. Expand 仿真站点 to
  edit WGS84 latitude, longitude and ellipsoid height. Manual edits cancel
  a pending lookup. If the site is unavailable, orbit playback stays global
  and station-dependent quantities stay blank. Archive reruns keep their
  original sites. IP and terrain estimates are unsuitable as survey truth.
- [Instrument](web/index.html) runs paired synthetic trials in a local WASM worker.
  Change the error scenario or weights, then inspect individual seeds in the
  ENU plane, whitened coverage plot and sky view. Download the full JSON
  report or rerun a group from the 12,000-trial archive. The web default
  uses clock-constrained estimation on a synthetic static 31.9 s batch.
- [Advanced diagnostics](web/index.html#diagnostics) reads the active instrument
  report. Selecting a seed in either view updates both, including failed fits.
  The old `advanced.html` URL forwards here. On reload, the tab replays the
  versioned settings and selection when session storage is available. No IQ
  files or reports are stored.
- **Compare four methods** replays the configured batch. Rust generates each
  scene and its measurements once, then fits WNBLS with offsets, WNBLS with
  offsets and slopes, Huber and WLS. Switching reports preserves the seed,
  even if a fit fails. P95 and coverage use each method's converged subset.
  The 1 cm count uses all attempts. Single JSON export keeps the CLI report
  format. The comparison download is an array of four such reports.
- [Specialist tools](web/index.html#tools) load on demand. Compatible parameters
  can be copied explicitly. Dual-station TDOA, assisted EKF, TLE, spectrum,
  carrier and atmosphere demonstrations have distinct inputs. Their outputs
  and offline studies are excluded from single-receiver scoring.
- [WASM smoke test](web/selftest.html) exercises browser exports.
- **轨道演示** replays the [archived Starlink catalog](web/data/tle/README.md)
  at the instrument site. The 3D globe and the Canvas ground track share the
  same 80-minute timeline. The map works without WebGL. Satellite visibility
  here means elevation ≥ 10°, with no RF reception or positioning implied.

### Phase 2 status

- `src/pnt/pilot.rs` closes a synthetic multi-tone pilot waveform back to
  carrier phase and Doppler. In the 20-epoch test the maximum wrapped phase
  error is about **1.2 mm** and the maximum Doppler error about **0.63 m/s**.
- The estimator now starts a new ambiguity arc when the receiver reports a
  loss of lock. A 7-cycle slip at epoch 40 still converges to **1.18 cm 3D**
  (1.59 mm horizontal).
- `src/pnt/phase_counter.rs` carries wrapped phase across a 1 ms grid using
  Doppler prediction and integer-cycle selection. On 80 epochs / 7901 samples
  the maximum deviation from truth is **3.2 mm**.
- Still missing: feeding the high-rate counter from the real pilot IQ, the real
  302-slot OFDM/PSS/SSS waveform, and simultaneous clock-calibrated multi-satellite observations.

### Real 2025-02-23 Code 5 evidence

A new derived dataset, `data/code5/real_frames_2025-02-23.json`, records the
31 validated frames and 110 MCS-5 codewords from the two 2025-02-23 Ku
captures:

| Band | Broadcast ID | NORAD | Frames | Codewords |
|---|---|---:|---:|---:|
| 11.5 GHz | 5890 | 57265 | 17 | 70 |
| 11.9 GHz | 32108 | 59682 | 14 | 40 |

The Rust payload layer now checks the real bytes:

- `code5::crc24` / `directory_crc_ok` — all 31 directories pass.
- `code5::parse_message` — satellite ID, ECEF position/velocity, GPS
  second/nanosecond and ground reference match the workbook; the largest
  geodetic difference is under **0.5 mm** in height.
- `code5::ldpc` — MCS-5 QC-LDPC (8x16 blocks, Z=128) encoder and normalized
  min-sum decoder; a noisy synthetic codeword decodes with zero errors.
- `code5::viterbi` — rate-1/3, K=7 (155/123/137) header code round-trips
  with the published register-first convention.
- `code5::header` — H1/H2 role, block count, descriptor count, MCS, quantity
  and CRC-8. All 31 H1/H2 pairs pass and H1 quantity matches the workbook Q.
- `code5::pn15` — per-1024-bit additive PN15 scrambler, initial state 0x6FC0,
  s[n] = s[n-14] XOR s[n-15], octet-bit-reversed application.

The workbook does **not** record the receiver position, so it validates the
broadcast/payload chain, not absolute positioning. It also gives the exact
MCS-5 base matrix, which removes the main blocker for the Code 5 decode step.

### Real broadcast states + synthetic observations

`code5::real_scene` builds a single-receiver scene from the real 11.9 GHz
states: the real epoch spacing and ECEF position/velocity are kept, and the
single real track is rotated into 32 virtual satellites. The receiver is placed
at the decoded ground reference. Synthetic pseudorange/carrier-phase/Doppler
observations then go through the same estimator.

With 32 virtual satellites and 14 real epochs the closed loop converges at
**11.39 cm 3D** and **11.24 cm horizontal** (formal horizontal DRMS 7.19 cm, seed 42). This is a
real-broadcast-state/synthetic-observation test, not a real simultaneous
32-satellite capture.

### Data readiness audit

`cargo run -- data-audit` replays the included workbook and checks reported capture metadata against the
end-to-end validation requirements. It does not scan for recordings or verify external files.

| Capture | Frames | Satellites | Same time base | Receiver truth | Absolute PNT ready |
|---|---:|---:|---|---|---|
| legacy wideband 480 MS/s | 17 | 1 | yes | no | no |
| UT 250 MS/s | 10 | 1 | yes | no | no |
| 2025-02-23 workbook | 31 | 2 | no | no | no |
| StarLoc obs_0 (3 receivers) | 17 | 1 | yes | no | no |

The original inventory has **0 of 4 captures ready for absolute PNT**.
The command then reports the [additional field experiments](docs/field.md).
The readiness check also requires calibrated ranges and matched orbit and clock products.

For this validation protocol, require four or more simultaneous tracks at a
single receiver, common timing with verified metadata, raw IQ and an
independent receiver truth. These are necessary screening criteria. Good
geometry, clock corrections and observable integrity still require review.

To replay external IQ tests, set `LEOSOP_IQ_ROOT` to the directory containing
`legacy_wideband/Starlink_Downlink_IQ.npy` and
`ut_250msps/Starlink_Downlink_IQ_250MSps.bin`, then run
`cargo test --locked --release -- --include-ignored`. Explicit replays fail
on missing inputs. Normal CI skips the external recordings.

### Windowed IQ replay and frame discovery

```sh
cargo run --release --locked -- capture-iq "$LEOSOP_IQ_ROOT/legacy_wideband/Starlink_Downlink_IQ.npy" --profile legacy --scan --search-radius 4 > target/legacy.json
cargo run --release --locked -- capture-iq "$LEOSOP_IQ_ROOT/ut_250msps/Starlink_Downlink_IQ_250MSps.bin" --profile ut --scan --search-radius 4 > target/ut.json
```

The native scanner processes bounded windows, with a 32,768-point FFT and a
PSS template resampled to the recording rate. Five CFO bins spaced 150 kHz
apart are centered on the profile's coarse oscillator estimate. Supplying
`--cfo` searches just one bin. The 0.36 coarse gate and 0.55 refined gate
are engineering settings. Local suppression within one PSS duration can miss
overlapping signals. Without `--scan`, the supplied or profile-specific
`--first-epoch`, `--period` and `--frames` select anchored windows instead.

On the two [archived input hashes](docs/scientific-audit.md), full scans
accepted 17 of 18 candidates on legacy (ID 2472) and 9 of 41 candidates on UT
(ID 31848). These are candidate counts from this detector. The inventory of
10 previously reported UT frames is a different source. The trace includes
rejected candidates and preserves the decoded satellite state, file-relative
time and PSS angle referenced to the peak. A payload state epoch is not a
verified transmit time. Wrapped phase includes hardware and channel phase.
CFO includes oscillator offsets. Neither recording supplies absolute range
or common multi-satellite timing. Keep recording-specific outputs local.

### Continuous 17-frame tracking

`cargo run -- track-legacy <legacy.npy> --frames 17` decodes every consecutive
480 MS/s frame at the legacy 640010-sample period:

- blind PSS search around the first frame finds epoch **639992.0**, score 0.91,
  CFO 45170.4 Hz
- 17/17 frames decode H1/H2/MCS-5/state
- satellite **2472** is tracked from 52.741023 N, 27.767446 E to
  52.741218 N, 27.769541 E over 17 frames
- H1 words follow the archived sequence `3048A060`, `3048A0A0`,
  `3048A0C0`, `3048A060`, …

The first epoch, frame period and CFO are supplied as anchors; the PSS search
that finds the first epoch is blind within the searched window. The legacy
capture was also used historically to fit some receiver conventions, so this is
a replication, not an untouched RF holdout.

`--adaptive` replaces the fixed period/CFO with a tracking loop: predict the
next epoch from the measured period, re-acquire PSS in a small window, update
CFO, decode, and reject the frame if PSS or CRC fails. Measured over 17 frames:

- **17/17** accepted, period **640009.25** samples
- PSS scores **0.925–0.934**
- CFO varies **42.8–47.7 kHz**
- satellite **2472** tracked continuously
- position/velocity residual between frames: **0.072 mm** maximum

This is still one satellite. The capture has no receiver position and no
simultaneous multi-satellite geometry, so no absolute PNT solution is claimed
from it.

### Real IQ to satellite state

`cargo run -- receive-iq <file> --cfo <Hz>` runs the full 250 MS/s chain:
PSS/SSS, 480 MS/s grid, pilot equalization, H1/H2 Viterbi/CRC-8, MCS-5
QC-LDPC, frozen PN15 descrambling, directory CRC-24 and the 0x00 state message.

On the real UT 250 MS/s capture:

```text
H1 3048A020 000000AD  H2 342A9C80 042E4062 900E2800 AAD8000D  Q=4
sat=31848 31.796160155N -94.787924897E 445702.236m
```

The receiver decodes the same H1/H2 words and satellite state from raw IQ in
about one second.

With `--autonomous`, the pilot phase refines CFO and sampling scale from a
coarse start (scale 1.0, CFO -171096.3 Hz) to **-171761.35 Hz** and
**1.0000145425**, then H1/H2 and the state still decode. The PSS epoch is still
an input anchor; the UT capture is sparse (candidate frames are about 3.2 M
480 MS/s samples apart), so continuous frame-to-frame tracking is not claimed.

### Real PSS acquisition

`src/receiver/pss.rs` ports the exact 480 MS/s PSS reference from the
StarlinkBeacon E014 receiver: 127-bit LFSR, differential phase segment,
1024-point useful spectrum, 2048-point upsample and the 64-sample negative tail.

`cargo run -- receive-pss <file> --cfo <Hz>` reads a 250 MS/s CI16 capture,
interpolates it on the 480 MS/s grid and correlates the PSS template.

On the real UT 250 MS/s capture:

- epoch **240000.000** (expected 240000.133)
- correlation score **0.9288**
- CFO **-171096.297 Hz**

This is a real-IQ front-end result, not a synthetic waveform.

### Receiver workflow (real 31 frames)

`cargo run -- receive-frames` replays the StarlinkBeacon receiver workflow over
the 31 validated 2025-02-23 frames:

1. PSS anchor (sample, file time, correlation, coarse CFO)
2. H1 header (CRC-8, two coded blocks, MCS 5, first quantity)
3. H2 header (CRC-8, second-header role)
4. MCS-5 block layout (Q codewords, 128 B each, resource end)
5. Directory length and CRC-24
6. First 0x00 state message (satellite ID, ECEF, velocity, GPS time)
7. WGS-84 conversion

All 31 frames and 110 codewords pass. This is the decoded-artifact half of the
receiver: the PSS/SSS/FFT stages are represented by their recorded anchors, and
the bytes are the decoded on-air artifacts. It does not re-run the RF front end.

### Robust estimation

A Huber weight (k = 3) applies to the standardized four-component residual
per track and epoch. An injected +1000 m pseudorange spike in the first
observation gives 13.5 mm 3D error on seed 42. This single regression case
does not establish general robustness. The comparison TDOA path retains
a legacy field called `accuracy_95_m` equal to three times horizontal DRMS.
That heuristic has no nominal coverage interpretation.

## Quick start

```bash
export PATH="$HOME/.cargo/bin:$PATH"

# native CLI
cargo test
cargo run -- info
cargo run -- sim-single --n-sats 8 --n-epochs 80
# Matched trials for both estimators. Add --wls for ordinary weighting.
cargo run --release --locked -- experiment --scenario nominal --trials 500 --seed 10000
# Run all eight comparisons and recompute statistics with Python 3.10+
python scripts/calibrate.py
# legacy reference-station comparisons
cargo run -- sim-tdoa --lat 59.92 --lon 10.79 --ref-lat 59.66 --ref-lon 10.77 --n-sats 12
cargo run -- sim-e2e --n-sats 8 --snr-db 15

# WASM package + local server
./build-wasm.sh
npx --yes http-server web -p 8080 -a 127.0.0.1
# open http://127.0.0.1:8080
```

Install `rustup target add wasm32-unknown-unknown`. The shell build needs
`wasm-pack`. On Windows, `./scripts/build-web.ps1` builds with a local
`wasm-bindgen` CLI matching Cargo.lock. Serve the resulting web directory
with `python -m http.server 8080 --bind 127.0.0.1 --directory web`.

After building the release CLI and web package, run `node scripts/check-wasm.mjs`
from the repository root (tested on Node.js 24). It reruns all 24 archived
comparisons, checks per-seed coverage and 3D errors across both builds, and
checks coverage counts and horizontal P95 against the archived results.

## WASM API (`src/wasm_api.rs`)

The web app supplies `site = [latitude_deg, longitude_deg, ellipsoid_height_m]`
to the following station demos. Older callers can omit the last argument.
Dual-station examples use a synthetic reference 0.02° toward the equator,
0.04° west and 10 m lower. Tomography assumes a flat station network with
layers relative to the site and uses ellipsoid height as a proxy for elevation.

| Function | Purpose |
|---|---|
| `version()` | crate version |
| `bundled_tle()` | embedded 10-satellite demo TLE |
| `ecef_to_latlon(x,y,z)` | ECEF → (lat, lon, alt) |
| `demo_tdoa_case(n, noise_ns, seed, site)` | generate satellite geometry + noisy TDOA |
| `solve_tdoa(sat_positions, reference, tdoa_ns)` | damped Gauss-Newton TDOA solver + DOP |
| `cross_correlate(iq_a, iq_b, fs, max_lag)` | FFT cross-correlation TDOA |
| `doppler_from_tle(...)` | SGP4 Doppler prediction |
| `visible_from_tle(...)` | visible satellites from TLE text |
| `passes_from_tle(...)` | pass prediction from TLE text |
| `simulate_e2e(n, snr_db, seed, site)` | full OFDM IQ → TDOA → position pipeline |
| `monte_carlo_snr(..., site)` | SNR sweep accuracy analysis |
| `iq_psd(iq, fs, nfft)` | Welch PSD (Hann, 50% overlap) |
| `decode_iq(bytes, format, max)` | decode cf32/cf64/cu8/cs8/ci16/f32/i16 bytes |
| `iq_waterfall(...)` | spectrogram (flat power matrix) |
| `iq_peaks(...)` | peak detection (3 dB BW, SNR) |
| `iq_quality(...)` | IQ stats, spectral quality, EVM |
| `iq_detect(...)` | spectral tracking + LEO classification |
| `iq_ofdm(...)` | CP autocorrelation, symbol/CP, subcarrier spacing |
| `iq_doppler_extract(...)` | sliding-FFT Doppler tracking |
| `simulate_full_ekf(..., site)` | full multi-state EKF (dynamic state layout) |
| `simulate_ambiguity(...)` | carrier-phase ambiguity resolution |
| `troposphere_delay`, `iono_delay` | atmosphere delay calculators |
| `ionex_summary`, `ionex_tec_at` | IONEX TEC map parsing/interpolation |
| `tomography_simulate(..., site)` | 3D wet-refractivity tomography |
| `constellation_frames(...)` | ECEF frames for the 3D globe |
| `experiment(config)` | Reproducible synthetic calibration, JSON-compatible report |
| `localize_single_demo(...)` | **product API**: single-receiver coordinates + epochs → position, accuracy, fix status |
| `localize_demo(...)` | legacy reference-station product API |

All arrays are copied into WASM linear memory; heavy loops (SGP4, FFT, least
squares, Monte Carlo) execute in Rust.

## Feature flags

| Feature | Enables |
|---|---|
| `native` (default) | CLI (`clap`), CelesTrak fetch (`ureq`) |
| `wasm` | `wasm-bindgen` exports, panic hook |
| `mcp` | Local Rust stdio tools, independent of the native CLI and browser |
| `assets` | Rust-only ETOPO tile and LSGP preview generators |

WASM builds use `--no-default-features --features wasm`, so no networking or
filesystem code is compiled in.

## Project layout

| Path | Contents |
|---|---|
| `src/` | Rust core: orbit, signal, TDOA, clock, GNSS, Kalman, pipeline |
| `tests/` | Rust integration tests |
| `web/` | Product page, developer console, WASM package, logo assets |
| `examples/` | Accuracy calibration tool |
| `data/` | Embedded demo TLE data |
| `docs/` | Algorithm and hardware notes |

## Versioning and releases

LeoSOP follows `MAJOR.MINOR.PATCH` (starting from `0.0.0`) and increments
the **smallest** component on every release. Every release must include:

1. an entry in [`CHANGELOG.md`](CHANGELOG.md), and
2. a Git tag named `vMAJOR.MINOR.PATCH` (for example `v0.1.38`).

Current version: **0.1.106**.

For each verified change, commit the patch version bump and changelog entry,
then push the commit and its annotated tag to GitHub. Check that the remote
branch and tag resolve to the local commit before reporting completion.
From a clean main checkout after committing, run the release guard

```bash
./scripts/release.sh "$(sed -n 's/^version = "\(.*\)"/\1/p' Cargo.toml | head -n1)"
```

The script refuses to tag when the working tree is dirty, when the `Cargo.toml`
version or changelog entry does not match, or when `HEAD` is already tagged.

## Brand

The experiment workspace binds the six approved spacelibre palettes to its
display, chart and logo roles. Full-colour marks use a contextual orbit and
auxiliary planet. The monochrome signature keeps its original ink. The
advanced console retains the vendored VI stylesheet. See [spacelibre VI](https://vi.spacelibre.cn/).

## Disclaimer

LeoSOP is an independent research project. It is not affiliated with, endorsed
by, or sponsored by any satellite operator or device manufacturer.

## Links

- Website: [leosop.com](https://leosop.com)
- Repository: [github.com/spacelibres/LeoSOP](https://github.com/spacelibres/LeoSOP)
- Algorithm notes: [`docs/system-explained.md`](docs/system-explained.md)
- Hardware notes: [`docs/hardware-guide.md`](docs/hardware-guide.md)
