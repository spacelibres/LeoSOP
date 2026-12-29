# Changelog

All notable changes to **LeoSOP** are documented in this file.

Versioning follows `MAJOR.MINOR.PATCH` starting from `0.0.0`; every release
increments the smallest component. Each release ships with a Git tag
`vMAJOR.MINOR.PATCH`. Historical entries below keep their original dates; brand
references have been normalized to **LeoSOP**.

## [0.1.106] — 2026-12-30

- Add the Rust `cargo latest` driver for disposable native, WASM and test
  builds. Publish one current set of outputs and roll back failed replacements.
- Disable incremental and debug information for local dev and test builds.
  Reuse the published MCP executable across sessions and retire old Windows
  images once unlocked.
- Check build retention in CI. Prune legacy Cargo outputs before tagging,
  preserving the research data and tools alongside the build directories.

## [0.1.105] — 2026-12-28

- Localise the experiment, diagnostics, orbit viewer, eight-channel replay
  and WASM self-test. Ship 227 language and script options with 591 UI
  messages each, searchable by native name, translated name or language tag.
- Support browser preferences, explicit language links, saved choices,
  right-to-left text and an English fallback. Load one same-origin catalogue
  on demand. Scientific inputs and exported data retain their original format.
- Test catalogue parity, numeric thresholds, language selection and replay.
  Use receiver flags to highlight rejected resets independently of wording.
  Most translations are machine-assisted and need native technical review.

## [0.1.104] — 2026-12-28

- Add the eight-channel downlink instrument, fullscreen replay, time and
  frame controls, local CI16LE power snapshots and two-station fault injection.
- Package normalized symbols and decoded states from 1009 Qin and 17 legacy
  frames with a Rust-only offline builder. Preserve distinct frames within
  one millisecond. Check H1 and CRC in a synthetic eight-slot IF loopback.
- Expose the same Rust monitor via WASM and native MCP. Register four more
  Mathlib4 results and independent numerical checks. No synchronized
  Starlink receiver position or independent hardware reset is claimed.

## [0.1.103] — 2026-12-27

- Model a shared reference satellite explicitly in the Rust carrier audit.
  Check paired preset commands and independently logged counter histories
  without treating the local register zero as a propagation ambiguity.
- Add a one-epoch radial correction and per-beam clock fit, with an optional
  independent radius observation, covariance and observability checks.
- Add nine Mathlib4 properties, Rust dense controls, a WUT GPS reference
  swap replay and controlled injections on IGS geometry. Extend the MCP
  and project skill. No new Starlink field accuracy claim.

## [0.1.102] — 2026-12-22

- Fix a false carrier ambiguity acceptance at exact half cycles. Rank two
  distinct candidates for independent channels and reject ties. The legacy
  search now declines correlated covariance matrices and invalid inputs.
- Add eight Mathlib4 results, an integer enumeration oracle, common-offset
  controls and a read-only Rust MCP tool, `leosop_phase_check`. Its optional
  independent anchors have explicit per-channel error bounds.
- Count fixed labels only on vector acceptance. Match the synthetic phase
  difference noise to its stated variance and count a correct multi-epoch
  result only when accepted. Previous simulation results can differ.

## [0.1.101] — 2026-12-22

- Register 17 algorithm families with source paths, references, scope and
  remaining gaps. Expose the catalogue and exact Lean proofs through the
  read-only Rust MCP tool `leosop_algorithms` and project skill.
- Check 36 model properties with pinned Lean and Mathlib4, including clock
  observability and integer-origin ambiguity. Add Rust numerical regressions,
  a verifier for theorem dependencies and a separate CI job. These checks
  make no new claim of field accuracy.

## [0.1.100] — 2026-12-22

- Start IP lookup and WASM initialization in parallel. Give IP, module
  startup and tile retrieval independent time limits. Exercise a cold
  download longer than the IP timeout in the browser regression.

## [0.1.99] — 2026-12-22

- Replace the Python ETOPO and Starlink preview generators with optional
  Rust examples. Check the pinned inputs and reproduce all 72 terrain tiles
  and twelve preview tracks.
- Move height lookup, orbit interpolation, WGS84 geometry, TLE parsing and
  reproducible IQ signal generation from JavaScript to Rust. The browser
  shares a WASM instance across the site, orbit and instrument tools.
- Exercise the compiled WASM in the existing independent SGP4 comparison.

## [0.1.98] — 2026-12-22

- Add the Rust-only `leosop-mcp` stdio server, a project-scoped Codex
  configuration and the `$leosop` skill. Expose single and paired experiments,
  archived Starlink geometry and the Qin and StarLoc evidence summaries.
- Enforce the Rust implementation boundary in tests. Check protocol discovery,
  error handling and agreement with native paired experiments in CI.

## [0.1.97] — 2026-12-21

### Changed

- Initialize the browser station with approximate GeoJS IP coordinates
  and a locally sampled NOAA ETOPO 2022 WGS84 height. Show the source,
  allow manual corrections and preserve archive and session replay.
- Share the station across positioning, diagnostics, orbit playback and
  the station-dependent WASM tools. Keep orbit playback available worldwide
  without invented local metrics when the station is unknown.
- Check all 72 terrain tiles in CI. Exercise manual overrides, IP timeouts,
  missing elevation, archive reruns and station changes in browser tests.

## [0.1.96] — 2026-12-21

### Fixed

- The orbit dialog now draws a Canvas ground track before requesting WebGL. Missing WebGL, a transparent first frame or context loss keep a working map. A small same-epoch subset remains available if the full SGP4 catalog fails.
- Both views share the instrument site, satellite selection, playback time, elevation and slant range. Show a selectable 80-minute Earth-fixed trajectory and geometric visibility above 10 degrees.
- Check the preview against the archived catalog, compare 108 positions with a separate SGP4 implementation, and exercise browser failure modes.

## [0.1.95] — 2026-12-21

### Changed

- The instrument and advanced diagnostics share the active report and selected seed. The old advanced URL opens this workspace. The browser retains only input settings, comparison mode and seed in the tab for deterministic replay.
- Compare WLS, Huber and both WNBLS models on one immutable observation set per seed in Rust. Inspect individual failures, four-channel residuals and coverage, and export all four reports.
- Load the eleven specialist tools on demand. They can copy compatible settings, with independent data and scores kept separate from single-station statistics.

## [0.1.94] — 2026-12-20

### Added

- Estimate a common mark and antenna lever arm over independent rotations, then test the frozen position against a separate control-point range survey and audit shared-datum escapes.

## [0.1.93] — 2026-12-20

### Added

- Tie independent onboard receiver and per-beam frame metrology to orbit adjustment, compare before assimilation, and audit common timing errors against separate radius observations.

## [0.1.92] — 2026-12-20

### Added

- Reject stale receiver slots, test lagged L5 millisecond corrections, and compare code, epoch jitter and carrier increments on matched STARLINK-30178 forecasts.

## [0.1.91] — 2026-12-20

### Added

- Audit a day of UT Austin STARLINK-30178 GPS observations. Solve per-epoch L1 states with IGS products, check held L5, and evaluate two-minute orbit interpolation and forward prediction separately.

## [0.1.90] — 2026-12-20

### Added

- Check frozen laser corrections against ESA SP3 and solve station positions before opening SLRF2020. Compute residual escapes and geometry sensitivity on measured arcs.

## [0.1.89] — 2026-12-20

### Added

- Project persistent receiver, external radius and integer faults into static position error with full correlated weights. Check separate antenna ties and score residual escapes and integer labels independently.

## [0.1.88] — 2026-12-20

### Added

- Fit Swarm orbits from two-way laser ranging with 451 real normal points and report future and leave-one-station-out residuals.

## [0.1.87] — 2026-12-20

### Added

- Add optional correlated geocentric radius observations to LEO reference calibration and test common external orbit biases.

## [0.1.86] — 2026-12-20

### Added

- Repeat the frozen ESA radial experiment over five additional days. Enforce dated SP3 frames and retain incomplete epochs.

## [0.1.85] — 2026-12-20

### Added

- Jointly estimate radial position and satellite clock corrections using a second orbit product. Test matched, missing and erroneous radial signals.

## [0.1.84] — 2026-12-20

### Added

- Score frozen GPS windows against later-acquired NOAA coordinates. Check survey cutoffs and separate antenna mismatches.

## [0.1.83] — 2026-12-20

### Added

- Freeze all 105 GPS solutions across three new baselines before acquiring target L1 coordinates. Parse RINEX 2.11 splice comments and lock bits explicitly.

## [0.1.82] — 2026-12-20

### Added

- Verify measured PPS bounds against continuous hardware counters and inventory operator ephemerides at StarLoc observation times.

## [0.1.81] — 2026-12-20

### Added

- Bound sampled IQ and hardware timestamps to independent burst schedules during station assembly. Tested same-array waveforms with displaced-time controls across all 11 StarLoc sessions.

## [0.1.80] — 2026-12-20

### Added

- Projected station and satellite clocks out of GPS orbit updates. Tested station-height delay corrections, radial error leakage and six matched estimators across five held days.

## [0.1.79] — 2026-12-20

### Added

- Required a hardware zero command and independent first counter readback. Checked unwrapped phase from reset through the first live sample and replayed 1,000 simulation cases.

## [0.1.78] — 2026-12-20

### Added

- Completed all 33 StarLoc recording channels. Tracked differential phase across 81 labels and independently checked both newly completed sessions by FFT.

## [0.1.77] — 2026-12-20

### Added

- Checked per-beam witness phase increments at each station before accepting fixed carrier solutions. Recorded common step vetoes, clean fallback and unresolved constant offsets.

## [0.1.76] — 2026-12-20

### Added

- Compared pre-difference carrier steps at three GPS receivers with twelve remote sites. Scored 21 held baseline windows, paired faults and constant-bias negative controls.

## [0.1.75] — 2026-12-20

### Added

- Estimated GPS orbit and relative clock corrections on 13 reference sites with held rapid-product knots. Reported the negative comparison against interpolation over three days.

## [0.1.74] — 2026-12-20

### Added

- Audited every multi-label sample time against all 11 StarLoc track tables. Added label-by-label coverage, continuity and matched phase-control counts.

## [0.1.73] — 2026-12-20

### Added

- Verified retained StarLoc window hashes, disjoint selection and per-session statistics across expanding recording sets. Replayed a 25-channel snapshot with an additional 116 common epochs.

## [0.1.72] — 2026-12-20

### Added

- Added three-site phase discontinuity isolation, seven days of held NOAA GPS observations and 49 scheduled short-baseline windows. Fifteen additional anomalies were flagged, with no Starlink accuracy claim.

## [0.1.71] — 2026-12-20

### Added

- Tested cross-channel phase averaging on consecutive StarLoc windows with fixed boundaries, matched off-frequency controls and 24 complete recordings.

## [0.1.70] — 2026-12-20

### Added

- Added an unwrapped receiver-pair origin check and station-specific controller receipts. The paired simulation distinguishes a fault shared with the export counter from one shared by both receivers.

## [0.1.69] — 2026-12-20

### Added

- Replayed 9,496 simultaneous StarLoc track epochs, including 5,434 disjoint windows. Added a real IQ cross-channel and cross-label phase comparison, an eleven-session coverage inventory and a sixth complete triplet.

## [0.1.68] — 2026-12-20

### Added

- Tested the startup fractional check on 288 WUT zero-baseline blocks. Replayed 20 complete StarLoc channels and added 64 three-channel windows from obs_0.

## [0.1.67] — 2026-12-20

### Added

- Added independent startup counter readback, fractional double-difference tests and 1,400 synthetic trials. A whole-cycle error shared with the counter remains invisible.

## [0.1.66] — 2026-12-20

### Added

- Vetoed carrier fixes when the final navigation phase disagrees with an independent, time-aligned receiver on the same antenna. Added explicit post-monitor and pre-existing bias controls and held out all witness data from estimation.
- Verified four more StarLoc long channels. Replayed 1,062 spectral windows and tested phase fault sensitivity on 64 previously withheld three-channel windows from obs_8.

## [0.1.65] — 2026-12-20

### Added

- Replayed a complete day of 1 Hz WUT0/WUT1 GPS L1 splitter measurements with IGS orbits and clocks. Compared 24 unconstrained float baselines and 288 phase holdouts with known digital bias controls.

## [0.1.64] — 2026-12-20

### Added

- Separated beam-specific DUT phase, splitter imbalance and thermal drift with common-source ABBA reversals and withheld signed challenges. Propagated time-correlated fit uncertainty and added a packet replay plus explicit downstream blind controls.

## [0.1.63] — 2026-12-19

### Added

- Added a paired gravity-model check to the Qin broadcast and IQ replay. Both models use the same first state and holdouts. Higher degree gravity did not reduce disagreement with subsequent messages on this short arc.

## [0.1.62] — 2026-12-19

### Added

- Replayed 867 real StarLoc IQ windows in synchronized triplets. Tested constant and time-local phase rotations with a shifted-frequency control, preserving the original midpoint identities.

## [0.1.61] — 2026-12-19

### Added

- Added reproducible three-site NOAA CORS timing and GPS L1 float baseline controls. Held station positions are read after solving all paired windows. Marked the GODE antenna metadata discrepancy separately.

## [0.1.60] — 2026-12-19

### Added

- Integrated selectable rotating EGM2008 degree/order 70 gravity and variational equations in the network estimator.
- Added hash-pinned Sentinel-1A forward validation with withheld precise orbit vectors, 60 disjoint arcs and a J2 comparison.

## [0.1.59] — 2026-12-19

### Added

- Added a PPS/sample-counter station recorder with sealed journals, strict common schedules and held-site assembly.
- Require beam-specific unwrapped reference evidence before, during and after the arc for integer fixing. Added paired drift, missing monitor and blind monitor controls.

## [0.1.58] — 2026-12-19

### Added

- Added a [first-state prediction check](docs/qin-timing.md) on the real
  Qin broadcast replay with separate IQ-only comparisons. Recorded orbit
  consistency by prediction horizon and a velocity integration diagnostic.
  The broadcasts share a source and cannot certify absolute position.

## [0.1.57] — 2026-12-19

### Added

- Added [same-beam carrier double differences](docs/network-carrier.md),
  calibrated channel biases with shared uncertainty, float estimates, optional
  LAMBDA fixing and fallback checks. Extended held-out scoring to integer truth.
- Added 700 paired simulations including slips and a deliberate calibration
  fault that produces false fixes. No field centimetre claim is made.

## [0.1.56] — 2026-12-19

### Added

- Added [short-arc network estimation](docs/network-arc.md) using J2 dynamics,
  transmit-time range and range-rate derivatives, per-beam clock drifts and
  full orbit/clock covariance propagation to a separate static user.
- Added independent ECEF simulation, product truth checks and paired weighting
  tests across 200 synthetic arcs. No qualifying StarLoc epochs were found.

## [0.1.55] — 2026-12-19

### Added

- Traced all 91 centimetre keyword matches in the literature snapshot to their
  [measurement, model or context](docs/leo-pnt-centimeter-audit.md). Separated
  relative positions, GNSS augmentation, orbit products and calibration from
  independent ground position evidence. Added an offline coverage check.

## [0.1.54] — 2026-12-19

### Added

- Compared public LEO PNT algorithms, observation requirements and field
  results in a [research review](docs/leo-pnt-review.md). Proposed independent
  tests of beam matching, orbit uncertainty and clock corrections.
- Indexed 903 candidate records from OpenAlex, Crossref and arXiv with an
  offline rebuild, optional retrieval and tests for filtering and grouping.
  This release leaves the positioning algorithms and measured results unchanged.

## [0.1.53] — 2026-12-19

### Added

- Added common-epoch network adjustment for satellite position corrections,
  receiver clocks and per-beam clocks. The held receiver uses the full joint
  covariance. Truth is scored after the entire batch is frozen.
- Added rank, timing, isolation and error propagation controls and a
  [400-trial synthetic study](docs/network-pnt.md). The StarLoc screen yields
  no eligible multi-site epochs.

## [0.1.52] — 2026-12-19

### Added

- Replayed all 11 StarLoc tone sessions with exact sample grouping, station
  time checks, fixed and along-track orbit models, and post-fit GNSS scoring.
- Checked 243 IQ midpoints and 774 windows from completed long files, with
  displaced frequency controls. Added incremental checks for arriving files
  and an explicit distinction between single-array and multi-site evidence.

## [0.1.51] — 2026-12-19

### Fixed

- Replaced the wall-clock-dependent 300 m/s threshold in the Earth rotation
  velocity test. The transport term varies with distance from Earth's axis.
  Check the vector and the position derivative at 93 fixed instants across
  one orbit of the archived satellite. Propagation code is unchanged.

## [0.1.50] — 2026-12-19

### Added

- Applied the FS03 timing comparison to the Qin replay, with chronological
  one-second prediction windows and separate all-frame and retained errors.
- Tested 17 additional single-satellite states decoded from the two UT IQ
  files against the 993 original broadcast epochs. See the
  [reproduction notes](docs/qin-timing.md) for the limits of this check.

## [0.1.49] — 2026-12-19

### Added

- Added a pinned public [Misko data replay](docs/misko.md) with 8,451 distinct
  frequency measurements, causal TLE checks, independent two-dimensional
  fits and whole-satellite deletion tests. No precision clock is available.
- Recomputed 24 receiver control panels, 455 DS30 paired comparisons, FS03
  frame counts and retrospective rooftop orbit comparisons. Audited duplicate
  candidate track IDs in the original narrowband archive.
- Added offline regression tests and published the conditional replay summary
  in `data-audit`. Raw files remain outside Git.

## [0.1.48] — 2026-12-19

### Added

- Fit field Doppler rates from 52 StarAngle sessions and verify 223 peaks from raw IQ. Report the publisher's use of a known station for satellite association and the fixed-height scoring limitation.
- Check synchronized StarLoc tracks and raw windows, UT course overlap with Qin, UCSD IQ, 21CMA voltages and Grigg detection data. Archive source checksums, download and replay scripts, and derived results.
- Require calibrated ranges and orbit/clock products for the original readiness gate. Show archived field results separately in `data-audit`.

## [0.1.47] — 2026-12-18

### Added

- Replay all 1009 Qin exemplar frames from equalized soft symbols and cross-check their overlap with the author's IQ slice. Enforce parity on MCS-5 words.
- Count repeated identical broadcast states once in leave-one-out interpolation. Reject conflicting states at a common time.

## [0.1.46] — 2026-12-18

### Added

- Replay paired noisy multi-satellite sessions with and without a common 20 mm orbit translation. Archive all 100 pairs, report 3D quantiles and hit counts, and verify the response to the injected bias in CI.

## [0.1.45] — 2026-12-18

### Added

- Join calibrated common-clock observations to signal-specific orbit and clock products with `solve-session`. Model transmit time, Earth rotation and clock derivatives. Keep optional survey scoring separate from estimation.
- Check broadcast interpolation by withholding individual states with `check-orbit`. Document the results for the workbook and two independent IQ traces.
- Verify the native CLI against an independent synthetic inertial model, including missing data, a cycle slip and invalid inputs, in CI.

## [0.1.44] — 2026-12-18

### Added

- Replay both external IQ formats with bounded disk windows, FFT-based PSS discovery, frequency search and per-candidate JSON diagnostics. Retain rejected frames and verify both header CRCs before accepting a broadcast state.
- Push only the verified main branch and its corresponding annotated tag atomically. Verify both remote objects and the peeled tag on each release.

## [0.1.43] — 2026-12-18

### Added

- Add clock-constrained batch estimation with a stochastic bias/drift process, block elimination, per-arc range offsets, optional slopes, adaptive noise scaling and unflagged discontinuity detection.
- Fit corrected static measurements without supplying a truth location via `fit-batch`. Provide a synthetic JSON example.
- Report empirical 3D P95, hits within 1 cm across all attempts and post-fit phase trend warnings. Archive 8,000 additional synthetic trials, including short-window failures, and cross-check 12,000 trials on native and WASM builds.
- Document the research basis and the missing field evidence. No absolute timing or real-world centimetre accuracy is inferred from synthetic trials.

## [0.1.42] — 2026-12-18

### Changed

- Redesign the instrument around reproducible batches, per-seed ENU errors and ellipses, standardized coverage and first-epoch simulated sky plots. Offload Rust/WASM fits to a cancellable worker. Export the report and replay archived comparisons.
- Keep the SGP4 catalog as an independent on-demand demonstration. Bind full-colour logos and chart roles to all six VI palettes while keeping the monochrome signature untouched.
- Add a locked Windows WASM build and exercise the single-station endpoints in the browser smoke test.
- Check CLI and WebAssembly results across 4,000 paired trials. Document simulation priors for TDOA, full-state EKF and tomography in the audit and advanced views.

## [0.1.41] — 2026-12-18

### Added

- Reproducible single-station Monte Carlo experiments, paired failure scenarios and WLS / Huber comparisons. Both CLI and WASM return individual trials, failures, residuals, empirical horizontal P95 and ellipse coverage with a Wilson interval.
- Independent Python recomputation of the experiment statistics and a scientific audit with a fixed 500-seed comparison.

### Fixed

- Seed TDOA sweep noise as well as geometry. Allow up to 120 IRLS steps for persistent biases without relaxing the stopping tolerance.

## [0.1.40] — 2026-12-18

### Fixed

- Keep valid cold starts when later candidates diverge. Eliminate epoch clocks in the pseudorange initialization and reject invalid geometry or unconverged joint fits.
- Align rotating-frame orbit derivatives, clock polynomial, Doppler signs and carrier conventions. Preserve nanosecond offsets when differencing recorded times.
- Isolate simulated truth from the float estimator, expose post-fit diagnostics and report the nominal 2D confidence ellipse. Clarify legacy TDOA output.
- Verify the workbook against the capture inventory and require external IQ for explicit recording tests. Add invalid-input and covariance regressions.

## [0.1.39] — 2026-12-17

### Changed

- Web chrome aligns with the spacelibre workspace: header caption
  `spacelibre · 单站机会定位`, navigation to spacelibre.cn, LEOPNT and the
  visual identity guide, and a shared `workspace-colophon` footer with the
  spacelibre mark, product name and release-linked version.
- Page titles and social meta descriptions are in Simplified Chinese and state
  organization ownership explicitly.

## [0.1.38] — 2026-12-17

### Changed

- The homepage is an instrument, not a form beside a result card. The left
  rail is the simulation observation model actually solved, the centre is the
  propagated TLE orbit, and the right rail is the simulation solution with
  formal covariance.
- Stage selection highlights the corresponding equation. It no longer
  auto-advances, and the decorative receiver console is not drawn on this page.
- No new numerical claim. Absolute positioning remains unready. The page still
  refuses to show a position when the loaded WASM package has no
  single-receiver solver.
- The orbit sphere is a shaded land/ocean globe with a 30° graticule and a
  limb, instead of the night photograph and surface speckle. The texture is
  NASA's public-domain land/ocean/ice map. It is a drawing of the Earth, not
  a measurement.
- Web footers no longer repeat the LeoSOP wordmark, Signals of Opportunity
  tagline, WASM package version or “独立项目”. LeoSOP is attributed as a
  spacelibre project instead.
- The globe draws the full CelesTrak Starlink GP catalog as small points.
  Positions are SGP4 in TEME, sampled 121 times over one mean-motion
  revolution and interpolated, at 24× the mean motion. The previous 12-satellite
  octahedra, orbit lines and schematic links are not drawn on this view.
  This is propagated TLE, not the numerical HPOP scene and not a measurement.

### Validation

- Homepage HTML and the instrument stylesheet parse.
- Existing solver, scene-frame and ECEF-velocity tests are unchanged.

## [0.1.37] — 2026-12-17

### Changed

- Homepage metrics no longer display unreproducible frame counts, PSS scores,
  millimetre or centimetre figures. The four chips are simulation, absolute-PNT
  readiness, formal uncertainty, and TLE propagation.
- The 3D view no longer cycles an interpolated capture or draws a decorative
  covariance ellipse. The station pin is the demo coordinate; the orbit is the
  propagated TLE track.
- Position labels name the output as a simulation: formal 95%, formal 1σ, and
  error against the simulated truth. No explanatory paragraph was added.
- The single-receiver solver starts from a pseudorange-only cold start. It no
  longer centres the initial guess on the simulated truth.

### Fixed

- Restored valid UTF-8 in the single-receiver status strings. Those strings
  state that the solve is a simulation.
- ECEF velocity from SGP4 now includes the Earth-rotation transport term.
  Rotating the TEME velocity alone omitted about 500 m/s.
- The J2 display track is rotated into the same GCRF frame as SGP4 and full
  HPOP. `web/data/orbit-scene.json` was regenerated so the three tracks start
  in one frame.

### Validation

- `cargo test --offline --test propagator --test tle_scene --test single_receiver`:
  8 passed.
- Homepage HTML keeps controls, metrics and the 3D scene.
- The local `web/pkg` build is version 0.1.8 and does not export
  `localize_single_demo`. The page reports that and shows no position.

### Limitations

- `wasm-pack` is not installed here, so this version does not rebuild
  `web/pkg`. The package remains gitignored.

## [0.1.36] — 2026-12-13

### Changed

- Removed the result suggestion list and its renderer, so the position panel
  contains only values and metrics; no explanatory sentence appears after a
  solve.
- Kept the suggestions field in the WASM result for API compatibility.

### Validation

- HTML and JavaScript parse.
- No PNT or TLE/HPOP change.

## [0.1.35] — 2026-12-13

### Changed

- Removed the homepage explanatory paragraphs, the “结果是怎么来的？” block,
  the seed hint and the diagnostic footnote. The page now keeps only controls,
  metrics and the 3D scene.
- Footer reduced to `leosop.com · 独立项目 · Rust/WASM`.

### Validation

- HTML parsed; no removed copy remains.
- No functional, PNT or TLE/HPOP change.

## [0.1.34] — 2026-12-13

### Added

- Full numerical HPOP generated with SatKit 0.25:
  - EGM2008 spherical harmonics, degree/order **70 × 70**
  - Sun and Moon third-body gravity from **JPL DE440**
  - solid Earth tides (IERS 2010)
  - Schwarzschild relativistic correction
  - NRLMSISE-00 drag driven by observed F10.7/Ap and SWPC/MSAFE forecast
  - cannonball solar radiation pressure
  - Verner 9(8) RKV98, absolute/relative tolerance **1e-10**, dense output
  - required Earth-orientation coverage, not extrapolated
- All 12 TLE satellites now carry `hpop_full` GCRF tracks; SGP4 is rotated
  TEME → GCRF for a like-for-like comparison.
- Scene metadata records the force model, tolerances, initial-state convention
  and satellite drag/radiation properties.
- `orbit-scene` is native-only and requires the SatKit data directory.

### Evidence

- 12 satellites, 181 points per orbit.
- Full HPOP versus SGP4 over one orbit: maximum **1.596 km**, mean of
  per-satellite maxima **0.810 km**. This is a model difference, not an
  independent accuracy claim.
- TLE epoch 2026-12-12T20:14:04Z; initial state is SGP4 osculating TEME → GCRF.

### Assumptions / limitations

- TLE mean elements are not re-fitted to the numerical force model.
- `Cd A/m` is derived from the TLE `B*`; `Cr A/m = 0.6 Cd A/m` is an
  assumption because no measured Starlink area/mass is available.
- No SLR/GNSS/precise-ephemeris truth is available; do not describe this as a
  certified precise orbit.
- The 102 MB JPL ephemeris, EOP and space-weather tables are downloaded to
  `data/satkit-data` and are not committed.

## [0.1.33] — 2026-12-13

### Fixed

- The TLE subset and its provenance README are now served under
  `/data/tle/` as well as kept in the repository; the 3D scene's source path
  resolves live.

### Validation

- `https://www.leosop.com/data/tle/starlink_scene_20261212.tle` returns 200.
- No runtime, TLE track or PNT change.

## [0.1.32] — 2026-12-13

### Added

- TLE-driven 3D scene: 12 current CelesTrak Starlink TLEs, SGP4/TEME tracks
  and a numerical J2 RK4 HPOP track, generated by `orbit-scene`.
- The 3D draws the HPOP-J2 orbit, the SGP4 orbit faintly, and real satellite
  positions; the badge shows the TLE count, epoch and propagator.
- TLE subset and provenance in `data/tle/`; scene JSON in
  `web/data/orbit-scene.json`.

### Evidence

- TLE epoch 2026-12-12T20:14:04Z; 12 satellites; 181 points per orbit.
- HPOP-J2 vs SGP4 maximum difference over one orbit: **0.136 km**.
- Scene generator and HPOP unit tests pass.

### Limitations

- HPOP-J2 is a display-grade numerical propagator with the J2 term, not a full
  EGM/space-weather HPOP.
- The 3D is a TLE-epoch display; it does not continuously refresh the TLE.
- The receiver console remains the measured legacy 480 MS/s track and is
  labelled separately.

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
