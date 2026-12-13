<p align="center">
  <img src="web/assets/leosop-horizontal-primary.svg?v=0.1.35" width="240" alt="LeoSOP" />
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

## What it is

LeoSOP turns LEO downlink signals into a **single-receiver** position solution:

- **Broadcast** — a self-contained satellite state: identity, ECEF position and
  velocity, GPS time and clock corrections. The current build simulates this
  broadcast; real Code 5 decoding is the next signal-level milestone.
- **Signal** — TOA/pseudorange, carrier phase and Doppler. The estimator consumes
  these measurements directly; the IQ/OFDM tools remain available for diagnostics.
- **Position** — a joint weighted least-squares solve for receiver position,
  per-epoch clock, clock drift and float carrier ambiguities. **No reference
  station, RTK baseline or external TLE is required.**
- **Accuracy** — the formal covariance from the same normal matrix, rotated to
  ENU and reported as horizontal/vertical 1-sigma plus a conservative 95% radius.
- **Product** — a focused web page reports position, accuracy, quality, fix
  status and a short recommendation; algorithm diagnostics live on a separate page.

## Product web app

- **`web/index.html`** — an interactive 3D Earth/satellite workflow
  (IQ → Code 5 → solve → fix) above the end-user inputs. The inputs feed
  **position + accuracy + quality + fix status** and a map through one WASM
  function, `localize_single_demo`.
- The 3D scene is TLE-driven: 12 current CelesTrak Starlink TLEs, SGP4 plus a
  full numerical HPOP track (EGM2008 70x70, NRLMSISE-00 + space weather, SRP,
  Sun/Moon DE440, solid tides, relativity), regenerated with
  `SATKIT_DATA=data/satkit-data cargo run -- orbit-scene`. The PNT estimator
  itself still does not consume TLE.
- **`web/advanced.html`** — developer console (11 tabs: spectrum, EKF, carrier
  phase, tomography, 3D globe, …); the TDOA tab is retained as a legacy comparison.
- **`web/selftest.html`** — WASM smoke test across the exported API.

The single-receiver pipeline applies, entirely inside Rust/WASM:

1. **Self-contained state** — each satellite's position, velocity and clock come
   from the broadcast snapshot at that epoch.
2. **Pseudorange + carrier phase + Doppler** — pseudorange anchors the absolute
   range; carrier phase provides the millimetre-level range change; Doppler
   constrains clock drift and geometry.
3. **Joint estimation** — one weighted least-squares system over all epochs
   estimates receiver position, per-epoch receiver clock, clock drift and one
   float ambiguity per satellite.
4. **Covariance** — the inverse normal matrix is rotated to ENU; the page reports
   formal 1-sigma and a conservative 3-sigma horizontal radius.
5. **Honest fix status** — `float-near-integer`, `float` and `float-weak` are
   reported separately; a centimetre claim is never made when the float
   ambiguities are not converged.

### Evidence in this repository

The current single-receiver numbers are **simulation** results. In the default
8-satellite / 80-epoch case the solver recovers the receiver at about **1.4 cm
3D** (3 mm horizontal) with a formal horizontal 1-sigma of about 6.7 mm. This
demonstrates the estimator and covariance, **not** real Ku-band centimetre
positioning: the broadcast states are synthetic and the carrier-phase chain is
not yet decoded from live IQ.

### Phase 2 status

- `src/pnt/pilot.rs` closes a synthetic multi-tone pilot waveform back to
  carrier phase and Doppler. In the 20-epoch test the maximum wrapped phase
  error is about **1.2 mm** and the maximum Doppler error about **0.63 m/s**.
- The estimator now starts a new ambiguity arc when the receiver reports a
  loss of lock. A 7-cycle slip at epoch 40 still converges to **1.5 cm 3D**
  (3.2 mm horizontal).
- `src/pnt/phase_counter.rs` carries wrapped phase across a 1 ms grid using
  Doppler prediction and integer-cycle selection. On 80 epochs / 7901 samples
  the maximum deviation from truth is **3.2 mm**.
- Still missing: feeding the high-rate counter from the real pilot IQ, the real
  302-slot OFDM/PSS/SSS waveform, and Code 5 decoding.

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
single real track is rotated into 16 virtual satellites. The receiver is placed
at the decoded ground reference. Synthetic pseudorange/carrier-phase/Doppler
observations then go through the same estimator.

With 32 virtual satellites and 14 real epochs the closed loop converges at
**3.0 cm 3D** and **3.0 cm horizontal** (formal horizontal 1-sigma 7.2 cm,
deliberately conservative because the rotated geometry is weak). This is a
real-broadcast-state/synthetic-observation test, not a real simultaneous
32-satellite capture.

### Data readiness audit

`cargo run -- data-audit` checks every capture currently available against the
absolute-PNT requirements:

| Capture | Frames | Satellites | Same time base | Receiver truth | Absolute PNT ready |
|---|---:|---:|---|---|---|
| legacy wideband 480 MS/s | 17 | 1 | yes | no | no |
| UT 250 MS/s | 10 | 1 | yes | no | no |
| 2025-02-23 workbook | 31 | 2 | no | no | no |
| StarLoc obs_0 (3 receivers) | 17 | 1 | yes | no | no |

Result: **0 of 4 captures are absolute-PNT-ready**.

Public sources checked:

- Qin/UT exemplar dataset: 1009 decoded frames of **one** satellite
  (STARLINK-31848); the guide gives frame data, not a receiver position.
- StarLoc: three synchronized 2 MHz receivers, designed to localize the
  transmitting satellite; the selected snapshots do not include a receiver
  truth for rover PNT.
- OSU Modern Northstar reports six Starlink satellites and about 10 m real
  positioning, but the raw IQ and receiver truth are not in this repository.

The next capture must provide **at least four simultaneously decoded
satellites on one receiver time base**, the **receiver ECEF/geodetic truth**,
raw IQ, and timing metadata. Without those, any centimetre PNT output would be
fabricated.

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

### Doppler-rate and robust MAP

- Each observation now carries a Doppler-rate [m/s^2] derived from the broadcast
  ECEF state and velocity; the estimator adds one receiver clock-drift-rate
  state and a Doppler-rate factor per satellite/epoch.
- The batch normal equations use Huber re-weighting (k = 3) as an IRLS form of
  the factor-graph MAP. A 1000 m pseudorange outlier still converges at **2.9 mm
  3D**.
- The default single-receiver test reaches **2.8 mm 3D** and **1.8 mm
  horizontal**.

The legacy reference-station TDOA pipeline remains in the codebase and on the
advanced page. It is useful as a comparison, but it is no longer the product
default.

## Quick start

```bash
export PATH="$HOME/.cargo/bin:$PATH"

# native CLI
cargo test
cargo run -- info
cargo run -- sim-single --n-sats 8 --n-epochs 80
# legacy reference-station comparisons
cargo run -- sim-tdoa --lat 59.92 --lon 10.79 --ref-lat 59.66 --ref-lon 10.77 --n-sats 12
cargo run -- sim-e2e --n-sats 8 --snr-db 15

# WASM package + local server
./build-wasm.sh
npx --yes http-server web -p 8080 -a 127.0.0.1
# open http://127.0.0.1:8080
```

Prerequisites for WASM: `rustup target add wasm32-unknown-unknown` and `wasm-pack`.

## WASM API (`src/wasm_api.rs`)

| Function | Purpose |
|---|---|
| `version()` | crate version |
| `bundled_tle()` | embedded 10-satellite demo TLE |
| `ecef_to_latlon(x,y,z)` | ECEF → (lat, lon, alt) |
| `demo_tdoa_case(n, noise_ns, seed)` | generate satellite geometry + noisy TDOA |
| `solve_tdoa(sat_positions, reference, tdoa_ns)` | damped Gauss-Newton TDOA solver + DOP |
| `cross_correlate(iq_a, iq_b, fs, max_lag)` | FFT cross-correlation TDOA |
| `doppler_from_tle(...)` | SGP4 Doppler prediction |
| `visible_from_tle(...)` | visible satellites from TLE text |
| `passes_from_tle(...)` | pass prediction from TLE text |
| `simulate_e2e(n, snr_db, seed)` | full OFDM IQ → TDOA → position pipeline |
| `monte_carlo_snr(...)` | SNR sweep accuracy analysis |
| `iq_psd(iq, fs, nfft)` | Welch PSD (Hann, 50% overlap) |
| `decode_iq(bytes, format, max)` | decode cf32/cf64/cu8/cs8/ci16/f32/i16 bytes |
| `iq_waterfall(...)` | spectrogram (flat power matrix) |
| `iq_peaks(...)` | peak detection (3 dB BW, SNR) |
| `iq_quality(...)` | IQ stats, spectral quality, EVM |
| `iq_detect(...)` | spectral tracking + LEO classification |
| `iq_ofdm(...)` | CP autocorrelation, symbol/CP, subcarrier spacing |
| `iq_doppler_extract(...)` | sliding-FFT Doppler tracking |
| `simulate_full_ekf(...)` | full multi-state EKF (dynamic state layout) |
| `simulate_ambiguity(...)` | carrier-phase ambiguity resolution |
| `troposphere_delay`, `iono_delay` | atmosphere delay calculators |
| `ionex_summary`, `ionex_tec_at` | IONEX TEC map parsing/interpolation |
| `tomography_simulate(...)` | 3D wet-refractivity tomography |
| `constellation_frames(...)` | ECEF frames for the 3D globe |
| `localize_single_demo(...)` | **product API**: single-receiver coordinates + epochs → position, accuracy, fix status |
| `localize_demo(...)` | legacy reference-station product API |

All arrays are copied into WASM linear memory; heavy loops (SGP4, FFT, least
squares, Monte Carlo) execute in Rust.

## Feature flags

| Feature | Enables |
|---|---|
| `native` (default) | CLI (`clap`), CelesTrak fetch (`ureq`) |
| `wasm` | `wasm-bindgen` exports, panic hook |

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
2. a Git tag named `vMAJOR.MINOR.PATCH` (for example `v0.1.35`).

Current version: **0.1.35**.

After committing the version bump and changelog entry, create and push the tag
with the release guard:

```bash
./scripts/release.sh 0.1.35
```

The script refuses to tag when the working tree is dirty, when the `Cargo.toml`
version or changelog entry does not match, or when `HEAD` is already tagged.

## Brand

The web app loads the vendored spacelibre VI stylesheet `web/vi.css`
(VI 1.5.34) and uses its topbar, rule-card, eyebrow, primary-button, table and
footer patterns. The LeoSOP lockup in `web/assets/leosop-horizontal-*.svg`
combines the official spacelibre planet/orbit icon (unchanged) with the LEOSOP
wordmark. Keep the 25% clear space, the 240 px (horizontal) / 48 px (icon)
minimum sizes and the electric-orbit palette, Arial/Consolas typography and
8 px spacing from [vi.spacelibre.cn](https://vi.spacelibre.cn/); do not stretch,
rotate, recolor or add effects to the mark.

### Themes

The header palette selector offers all six VI palettes: 01 电光轨道, 02 极光跃迁,
03 星云光谱, 04 太阳风暴, 05 深空绿洲 and 06 酸性未来. Each palette is generated
from the VI algorithm and updates the CSS tokens, the LeoSOP lockup, the map and
subsequently rendered charts. The selection is stored in `localStorage`.

## Disclaimer

LeoSOP is an independent research project. It is not affiliated with, endorsed
by, or sponsored by any satellite operator or device manufacturer.

## Links

- Website: [leosop.com](https://leosop.com)
- Repository: [github.com/spacelibres/LeoSOP](https://github.com/spacelibres/LeoSOP)
- Algorithm notes: [`docs/system-explained.md`](docs/system-explained.md)
- Hardware notes: [`docs/hardware-guide.md`](docs/hardware-guide.md)
