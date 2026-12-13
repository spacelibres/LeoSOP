# Changelog

All notable changes to **LeoSOP** are documented in this file.

Versioning follows `MAJOR.MINOR.PATCH` starting from `0.0.0`; every release
increments the smallest component. Each release ships with a Git tag
`vMAJOR.MINOR.PATCH`. Historical entries below keep their original dates; brand
references have been normalized to **LeoSOP**.

## [0.1.31] — 2026-12-13

### Fixed

- The CODE 5 workflow button now highlights the DECODE receiver stage; SOLVE
  highlights the frame/geometry stage. The visual mapping matches the labels.

## [0.1.30] — 2026-12-13

### Added

- Camera-space 3D receiver console on the homepage: four stages
  RF → FRAME → DECODE → FIX with measured values from the 17-frame legacy
  track, a per-frame ticker, and stage-linked highlighting.
- Data cubes flow through the console during CODE 5 / SOLVE.

### Validation

- WebGL stage renders at 1440 px; the console is hidden below 760 px to keep
  the mobile scene readable.
- All console values come from the measured 17-frame run
  (PSS 0.925–0.934, CFO 42.8–47.7 kHz, Q 3–6, H1 words, satellite 2472).
- No backend or PNT claim changed.

### Limitations

- The console visualizes the measured receiver state; it is not a live
  software-defined-radio front end.

## [0.1.29] — 2026-12-13

### Changed

- The 3D Earth now uses a neutral night-lights material instead of the active
  theme's primary emissive tint. Continents stay readable in all six palettes;
  orbit rings, links and the RX marker still follow the theme.

### Validation

- WebGL stage renders at 1440 px and 390 px; no horizontal overflow.
- No backend or PNT change.

## [0.1.28] — 2026-12-13

### Added

- Homepage 3D workflow stage: an interactive Three.js Earth with four
  satellites, orbit rings, signal paths, an RX pin/label, a covariance ring and
  four auto-advancing stages (IQ → Code 5 → Solve → Fix).
- Theme-aware materials; drag to rotate, wheel to zoom; responsive 1440 px and
  390 px layouts.

### Changed

- Replaced the text-heavy technology ribbon/section with the 3D stage and a
  minimal four-button workflow strip.

### Validation

- WebGL canvas renders at 1440×819 and 390×607; no horizontal overflow.
- Stage buttons update labels and 3D highlights.
- Vendored Three.js r160 (MIT) and the NASA/three-globe night texture;
  attribution in `web/THIRD_PARTY.md`.

### Limitations

- The 3D scene is explanatory, not a live orbital propagator; satellite motion
  is illustrative. No new PNT claim is introduced.

## [0.1.27] — 2026-12-13

### Added

- Homepage technology stack: a top summary ribbon and a detailed
  "not reference-station differential" section explaining the real IQ chain,
  Code 5 decode, single-receiver joint estimation and robust MAP.
- Evidence strip: 17/17 continuous frames, 0.93 PSS peak, 2.8 mm simulation,
  3.0 cm real-state + synthetic observation.
- Explicit accepted/not-accepted boundary: real absolute centimetre
  positioning remains unvalidated without multi-satellite IQ and receiver
  truth.

### Validation

- Checked desktop 1440 px and mobile 390 px layouts; no horizontal overflow.
- The technology ribbon and section are static content; no backend change.

### Limitations

- The homepage numbers restate the existing evidence; no new positioning
  claim is introduced.

## [0.1.26] — 2026-12-13

### Added

- `pnt::data_audit` and `data-audit` CLI: explicit readiness check for
  absolute PNT across all available captures.

### Evidence

- 4 captures audited; **0** meet the >=4 simultaneous satellites + receiver
  truth + raw IQ requirement.
- legacy: 1 satellite, no truth; UT: 1 satellite, no truth; 2025 workbook:
  2 satellites in separate time bases, no truth; StarLoc: 3 receivers for
  transmitter localization, no rover truth.

### Limitations

- No public multi-satellite capture with receiver truth was found in the
  checked sources. Absolute PNT is intentionally not claimed until such data
  is supplied.

## [0.1.25] — 2026-12-13

### Added

- `track_legacy_adaptive`: per-frame PSS re-acquisition, CFO update, measured
  period tracking and CRC-gated rejection.
- `track-legacy --adaptive` CLI output with epoch, PSS score, CFO and state.
- Frame-to-frame position/velocity consistency test.

### Evidence

- 17/17 frames accepted; measured period **640009.25** samples.
- PSS scores **0.925–0.934**; CFO **42.8–47.7 kHz**.
- Satellite **2472** tracked continuously.
- Maximum position/velocity residual **0.072 mm** between frames.

### Limitations

- One satellite only; no receiver position or simultaneous multi-satellite
  geometry. No absolute PNT solution is claimed.
- The legacy capture historically informed some conventions; this is a
  replication, not an untouched RF holdout.

## [0.1.24] — 2026-12-13

### Added

- Complex64 NPY reader and legacy 480 MS/s capture path.
- Source-ratio-aware capture grid and 480 MS/s receiver.
- `track-legacy` CLI and `track_legacy_frames` for consecutive frames.

### Evidence

- Blind PSS search finds epoch **639992.0**, score 0.91, CFO 45170.4 Hz.
- **17/17** consecutive legacy frames decode H1/H2/MCS-5/state.
- Satellite **2472** tracked from 52.741023 N, 27.767446 E to
  52.741218 N, 27.769541 E.
- H1 words follow 3048A060, 3048A0A0, 3048A0C0, 3048A060, ...

### Limitations

- First epoch, frame period and CFO are supplied anchors; the PSS search is
  blind only within the searched window.
- The legacy capture historically informed some receiver conventions; this is a
  replication, not an untouched RF holdout.

## [0.1.23] — 2026-12-13

### Added

- `pilot_residual` and `refine_anchors`: three-iteration pilot phase fit that
  recovers CFO and sampling scale.
- `estimate_pss_cfo_250`: PSS half-correlation CFO estimate.
- `receive-iq --autonomous`: refine from a coarse CFO/scale, then run the full
  IQ-to-state chain.

### Evidence

- Coarse start scale 1.0, CFO -171096.3 Hz refined to **1.0000145425** and
  **-171761.35 Hz**.
- H1 `3048A020 000000AD`, H2 `342A9C80 042E4062 900E2800 AAD8000D`, Q=4.
- Satellite **31848** state still decodes: 31.796160155 N, -94.787924897 E,
  445702.236 m.

### Limitations

- PSS epoch is still an input anchor; fully blind epoch search is not yet
  implemented.
- The UT capture is sparse (candidate frames about 3.2 M 480 MS/s samples
  apart), so continuous frame-to-frame tracking is not demonstrated.

## [0.1.22] — 2026-12-13

### Added

- `receiver::frontend`: 480 MS/s capture grid, SSS channel, Gaussian
  equalization, pilot phase fit, H1/H2 soft Viterbi and MCS-5 LDPC word decode.
- Qin SSS reference (`data/receiver/sss_reference_qin.json`) and frozen PN15
  descrambling.
- `receive-iq` CLI: full 250 MS/s IQ -> H1/H2 -> MCS-5 -> PN15 -> directory
  CRC-24 -> 0x00 state.

### Evidence

- Real UT 250 MS/s capture: H1 `3048A020 000000AD`, H2
  `342A9C80 042E4062 900E2800 AAD8000D`, Q=4, 301 slots.
- Decoded satellite **31848** at **31.796160155 N, -94.787924897 E**,
  **445702.236 m**, GPS second 1421546979.
- All MCS-5 words converge with zero unsatisfied checks; directory CRC-24
  passes.

### Limitations

- Epoch, sampling scale and CFO are supplied as anchors; autonomous tracking
  and refinement are not yet implemented.
- The real-IQ tests are ignored by default because the external capture is not
  part of the repository.

## [0.1.21] — 2026-12-13

### Added

- `receiver::pss`: exact 480 MS/s Starlink PSS reference, 16-tap sinc
  interpolation, CI16 reader and real-IQ acquisition.
- `receive-pss` CLI for a 250 MS/s CI16 capture.

### Evidence

- Real UT 250 MS/s capture: epoch **240000.000** (reference 240000.133),
  PSS score **0.9288**, CFO **-171096.297 Hz**.
- PSS template length test: 2112 complex samples.

### Limitations

- PSS acquisition only; SSS channel, FFT grid, H1/H2 and MCS-5 still need the
  real front-end implementation.
- The real-IQ test is ignored by default because the external capture is not
  part of this repository.

## [0.1.20] — 2026-12-13

### Added

- `receiver` module and `receive-frames` CLI: seven-stage decoded-frame
  workflow over the 31 real 2025-02-23 frames.
- Dataset now carries the PSS sample/time, correlation, coarse CFO, MCS end and
  directory metadata for each frame.

### Evidence

- 31/31 frames and 110/110 codewords pass PSS anchor, H1, H2, MCS-5 layout,
  directory CRC-24, 0x00 state and WGS-84 stages.
- First frame: 5890, 14.524746244 N, 120.168880390 E, 558629.931 m.

### Limitations

- The PSS/SSS/FFT stages are represented by recorded anchors, not re-run from
  the raw IQ. The workflow starts at the decoded H1/H2 artifacts.
- No receiver position is recorded, so the workflow validates broadcast state,
  not absolute positioning.

## [0.1.19] — 2026-12-13

### Added

- Doppler-rate observations in the single-receiver pipeline: one receiver
  clock-drift-rate state and one Doppler-rate factor per satellite/epoch,
  predicted from the broadcast ECEF state and velocity.
- Huber IRLS re-weighting (k = 3) of the batch normal equations, the
  factor-graph MAP form.

### Evidence

- Default 8-satellite / 80-epoch test: **2.8 mm 3D**, 1.8 mm horizontal.
- 1000 m pseudorange outlier: **2.9 mm 3D**, convergence retained.
- Real 11.9 GHz broadcast states with 32 rotated virtual satellites and 14 real
  epochs: **3.0 cm 3D**, 3.0 cm horizontal, formal horizontal 1-sigma 7.2 cm.

### Limitations

- This is a robust batch MAP, not an incremental sliding-window factor-graph
  solver.
- The real-state scene uses a rotated synthetic constellation, not a
  simultaneous 32-satellite capture.

## [0.1.18] — 2026-12-13

### Added

- `code5::header`: H1/H2 role, block count, descriptor count, MCS, quantity and
  CRC-8 parser.
- `code5::pn15`: per-1024-bit PN15 scrambler/descrambler with initial state
  0x6FC0 and octet-bit-reversed application.
- `code5::real_scene`: single-receiver scene built from real 11.9 GHz broadcast
  states and real epoch spacing, with 16 rotated virtual satellites.

### Evidence

- All 31 H1/H2 headers pass CRC-8; H1 MCS is 5 and H1 quantity matches Q.
- PN15 is self-inverse on a 128-byte block; exact on-air alignment remains to be
  checked against a pre-descrambling capture.
- Real broadcast states + synthetic pseudorange/carrier/Doppler, 16 virtual
  satellites and 14 real epochs: **3.6 mm 3D**, **0.7 mm horizontal**, formal
  horizontal 1-sigma 86 mm.

### Changed

- Viterbi now uses the published register-first convention for the 155/123/137
  header code.

### Limitations

- The real-state scene is a rotated synthetic constellation, not a simultaneous
  16-satellite observation.
- The workbook contains decoded bytes, not raw soft LLRs, so the LDPC/Viterbi
  tests still use synthetic codewords.

## [0.1.17] — 2026-12-13

### Added

- `data/code5/real_frames_2025-02-23.json`: derived from the 2025-02-23
  workbook, 31 validated frames and 110 MCS-5 codewords from 11.5/11.9 GHz.
- `code5::crc24` and `directory_crc_ok`: all 31 real directories pass.
- `code5::parse_message`: satellite ID, ECEF position/velocity, GPS
  second/nanosecond and ground reference match the workbook.
- `code5::ldpc`: MCS-5 QC-LDPC base matrix (8x16, Z=128), systematic encoder
  and normalized min-sum decoder.
- `code5::viterbi`: rate-1/3 K=7 header code (155/123/137).

### Evidence

- Real frames: 31 directories CRC-valid; message fields reproduce the
  workbook; maximum geodetic height difference 0.5 mm.
- LDPC: a codeword with injected bit flips decodes with zero unsatisfied checks
  and zero bit errors.
- Viterbi: 32-bit header word round-trips with injected LLR flips.

### Limitations

- The LDPC/Viterbi tests use synthetic codewords, not the real soft LLRs; the
  workbook contains decoded bytes, not the raw 2048-RE soft values.
- PN15 descrambling and the H1/H2 bit-field parser are the remaining payload
  steps.
- The capture has no receiver position, so it cannot validate absolute
  positioning.

## [0.1.16] — 2026-12-13

### Added

- `src/pnt/phase_counter.rs`: continuous carrier-phase counter on a 1 ms grid.
  It predicts with Doppler, selects the nearest integer cycle to the wrapped
  phase, and carries the cycle count across the observation.

### Evidence

- 8 satellites, 80 epochs, 7901 one-millisecond samples: maximum deviation from
  truth after removing the common integer offset is **3.2 mm**.

### Limitations

- The counter is validated on synthetic phase samples derived from the scene,
  not yet on the pilot IQ at the high rate.
- The real 302-slot OFDM/PSS/SSS waveform and Code 5 decoding remain open.

## [0.1.15] — 2026-12-13

### Added

- `src/pnt/pilot.rs`: a synthetic multi-tone pilot IQ harness that extracts
  carrier phase and Doppler from a waveform and validates them against the
  simulated truth.
- Cycle-slip-aware ambiguity arcs: a receiver loss-of-lock starts a new integer
  ambiguity state instead of corrupting the whole satellite arc.

### Evidence

- Pilot IQ, 8 satellites, 20 epochs: maximum wrapped phase error **1.2 mm**,
  maximum Doppler error **0.63 m/s**.
- Injected 7-cycle slip at epoch 40 with loss-of-lock: **1.5 cm 3D**, 3.2 mm
  horizontal, converged.

### Limitations

- The pilot harness is a tone model, not the Starlink 302-slot OFDM/PSS/SSS
  waveform. It measures each epoch independently, so its wrapped phase cannot
  yet be fed into the estimator without a continuous phase counter.
- Real Code 5 decoding remains unimplemented.

## [0.1.14] — 2026-12-13

### Added

- Single-receiver autonomous PNT module (`src/pnt`): self-contained satellite
  broadcast states, pseudorange, carrier phase and Doppler, and a joint batch
  weighted least-squares solve for receiver position, per-epoch clock, clock
  drift and float carrier ambiguities. No reference station or external TLE.
- `localize_single_demo` WASM export and `sim-single` CLI command.
- The product page now uses the single-receiver mode; the reference-station
  inputs were removed. The fix status (`float-near-integer`, `float`,
  `float-weak`) and the maximum ambiguity fraction are shown explicitly.

### Evidence

- Simulation, 8 satellites, 80 epochs, seed 42: 1.4 cm 3D error, 3.2 mm
  horizontal error, formal horizontal 1-sigma 6.7 mm. The regression test asserts
  convergence, < 5 cm 3D and < 5 cm formal horizontal sigma.
- Limitation: the broadcast states and carrier phases are synthetic. Real Code 5
  decoding and pilot-phase extraction are not yet implemented; the legacy TDOA
  pipeline remains available on the advanced page.

### Changed

- README and the system notes now describe the single-receiver method as the
  product default and TDOA as the legacy comparison.

## [0.1.13] — 2026-12-12

### Added

- All six spacelibre VI palettes: 01 电光轨道, 02 极光跃迁, 03 星云光谱,
  04 太阳风暴, 05 深空绿洲 and 06 酸性未来. The token sets are generated from
  the VI palette algorithm and applied through a header selector.
- The LeoSOP lockup, footer mark and product map follow the selected palette;
  the choice persists in `localStorage`.
- Charts read their colors from the active CSS tokens when they are rendered.

### Changed

- Default dark tokens now match the exact electric-orbit dark roles:
  deep `#0D1721`, card `#1F2932`, line `#3F4851`, muted `#B1B7BD`,
  surface `#F1F5F9`, and black on-primary text.

## [0.1.12] — 2026-12-12

### Changed

- Result summaries now use the VI card surface and 24 px padding, matching the
  rule-card treatment used by the rest of the page.

## [0.1.11] — 2026-12-12

### Changed

- Vendored the spacelibre VI stylesheet (`web/vi.css`, VI 1.5.34) and rebuilt
  the web UI on its actual topbar, rule-card, eyebrow, primary-button, table and
  footer patterns instead of a hand-made approximation.
- The header now uses the VI topbar with brand version metadata and the VI
  responsive menu (48 px toggle plus nav sheet).
- Product cards use the VI 24 px rule-card surface with 32 px padding; sections
  use VI eyebrows and 32 px headings.
- Inputs, tables and footer follow the VI specs: 14 px controls, 16 px table
  body, spec-table cards, and the logo / metadata / back-to-top footer.
- Header, footer, README and Open Graph image keep the LeoSOP lockup introduced
  in 0.1.10.

## [0.1.10] — 2026-12-12

### Changed

- Replaced the spacelibre wordmark with a LeoSOP product lockup: the official
  planet/orbit icon is retained unchanged, while the wordmark reads `LEOSOP` in
  Arial Bold (`LEO` in the foreground color, `SOP` in the primary blue).
- Header, footer, README, Open Graph image and mobile icon now use the LeoSOP
  lockup.

## [0.1.9] — 2026-12-12

### Changed

- Adopted the spacelibre visual identity (vi.spacelibre.cn) across the web app.
  The official horizontal, reverse and icon logos replace the previous custom
  mark; the logo is never stretched, recolored, rotated or given effects.
- Logo sizing and clear space follow the manual: at least 240 px for the
  horizontal lockup, 48 px for the icon, and 25% of the logo height as clear
  space.
- Reworked the design tokens to the electric-orbit palette (`#007BFF` /
  `#FF3733` / `#F4F764` over `#071424`) and the 8 px spacing scale. Cards use
  a 24 px radius; controls use 12 px.
- Typography follows the manual: Arial Bold display type, 16 px Arial body text
  and Consolas metadata at 12–16 px.
- Chart and map series now use only the palette's primary, secondary, accent and
  success colors.
- Added the official SVG/PNG favicons, web-manifest icons and the VI primary as
  the browser theme color; added the footer logo and the LeoSOP product label.

### Fixed

- Each WASM build starts from a clean `web/pkg`, so a stale package with an old
  name can never be served alongside the current one.

## [0.1.8] — 2026-12-12

### Changed

- Renamed the project to **LeoSOP** and moved the public site to
  `https://leosop.com`.
- Renamed the crate, library, binary and WASM package to `leosop` /
  `leosop_wasm`; the CLI command is now `leosop`.
- Renamed the constellation constants and detector API: `LEO_ALTITUDE_M`,
  `LEO_ORBIT_RADIUS_M`, `leo_velocity_ms()`, `leo_orbital_period_s()`,
  `extract_leo_number()`, `classify_leo()`, `scan_for_leo()`,
  `is_leo_candidate`, `max_doppler_leo()`.
- Replaced the project logo and favicon with an original mark.
- Renamed TLE files and patterns (`leo_*.tle`), demo labels (`LEO-####`) and
  deployment paths (`/srv/leosop`, `/etc/leosop`, `leosop-webhook.service`,
  `leosop.caddy`).
- The TLE fetcher now uses CelesTrak's full active-satellite group instead of a
  vendor-specific group.
- Updated the documentation, web pages and package metadata for the new brand
  and domain.

### Fixed

- Removed all third-party constellation branding from the repository and the
  served site.

## [0.1.7] — 2026-12-09

### Added

- `TdoaSolution::leverage`: diagonal of the weighted hat matrix, used for
  studentized RAIM residuals.
- `PipelineResult::clock_bias_s` and `PipelineOptions::clock_offset_s`; a
  solved inter-station bias near the orbit-assisted search-window edge raises a
  synchronization warning instead of being trusted silently, and `sim-e2e`
  prints the solved bias.
- Regression tests: fewer than five usable measurements are refused, a known
  clock offset is recovered, RAIM keeps good measurements, leverage sums to the
  parameter count, Doppler compensation restores the correlation peak, and the
  windowed search rejects out-of-window ambiguity.
- The accuracy-calibration example reports Wilson 95% intervals and the number
  of refused trials.

### Changed

- The end-to-end pipeline now requires **at least five** measurements that pass
  the quality gates (four unknowns plus one redundancy) and fails with an
  actionable message instead of re-admitting rejected measurements.
- Reported quality is downgraded when the a-posteriori variance factor is above
  3, i.e. when residuals are larger than the measurement-noise model predicts.
- TDOA uncertainty is floored at a quarter of a sample period (was 1%) to cover
  the parabolic peak-interpolation bias that sub-window scatter cannot see.
- The solver only reports convergence when the relative step criterion is met;
  the pipeline refuses to publish a non-converged fix.
- The product page note and the advanced end-to-end control state the
  five-satellite minimum.
- Accuracy documentation now matches the calibration: the 3-sigma radius covers
  about 98% of trials (2.45 sigma about 94-95%), and the median
  `|error| / sigma` is about 0.8.

### Fixed

- Simulated two-station IQ applies only the differential delay and slices both
  recordings after the larger delay, so the circular wrap of the fractional-delay
  filter can no longer leak into the correlation window.
- The FFT planner is cached per thread instead of being rebuilt for every
  correlation.
- `web/pkg/` (wasm-pack output) is ignored by Git, and `Cargo.lock` now carries
  the real crate version.
- The product page loads the 4.5 MB Plotly bundle only when the result map is
  drawn, and dead `leosop.com` header links were removed.

## [0.1.6] — 2026-12-09

### Fixed

- Cache-busting for the WASM package. `product.js`, `app.js`, `selftest.html`
  and the generated WASM URL now carry `?v=<version>`, and Caddy no longer marks
  `/pkg/*` as immutable. Browsers can no longer keep an old WASM build.

## [0.1.5] — 2026-12-09

### Fixed

- Kept the LeoSOP wordmark next to the logo in the header; only the
  "Signals of Opportunity" tagline and version moved to the footer.

## [0.1.4] — 2026-12-09

### Changed

- Moved the LeoSOP wordmark, subtitle and version from the header to the
  footer. The header now shows only the logo.

## [0.1.3] — 2026-12-09

### Added

- `scripts/release.sh`: release guard that refuses to tag an unchanged commit,
  checks the `Cargo.toml` version and `CHANGELOG.md` entry, then creates and
  pushes the `vX.Y.Z` tag.

### Changed

- No positioning algorithm changes in this release.

## [0.1.2] — 2026-12-09

### Changed

- Formalized the VPS deployment pipeline as 0.1.2. No positioning algorithm
  changes in this release.

### Added

- `deploy/` reference files: Caddy site config, systemd webhook service,
  deploy script and webhook receiver.
- GitHub push-to-deploy webhook for `leosop.com`.

## [0.1.1] — 2026-12-09

### Changed

- Rebranded the project as **LeoSOP** (https://leosop.com).
- Moved the Rust crate from `rust/` to the repository root.
- Renamed the crate, library and binary to `leosop`; the WASM package is
  now `leosop_wasm`.
- Unified the web UI with the spacelibre visual identity: midnight navy
  `#002044`, orbit blue `#007BFF`, deep background `#071424`, cloud white
  `#F2F6FC`, Arial Bold display type and Consolas metadata.
- Updated README, algorithm notes and hardware guide for the new layout, name
  and domain.

### Added

- LeoSOP logo and favicon assets under `web/assets/`.
- Repository and homepage metadata in `Cargo.toml`.
- Release policy: changelog entry plus `vX.Y.Z` tag for every release.
- Data-driven TDOA uncertainty from sub-window scatter.
- Weighted least-squares covariance with formal horizontal/vertical 1-sigma.
- Doppler-difference compensation before correlation.
- Orbit-assisted OFDM ambiguity resolution.
- RAIM-style measurement rejection and product-facing quality/recommendation.
- Accuracy calibration example and Monte-Carlo validation test.

### Removed

- The legacy implementation, its tests, CI workflow and related configuration.
