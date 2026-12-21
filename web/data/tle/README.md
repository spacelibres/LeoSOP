# TLE scene data

The 3D homepage draws every satellite in the Starlink GP catalog as an SGP4 point. A separate 12-satellite file still feeds the numerical HPOP comparison scene.

- Full catalog: `data/tle/starlink_gp_20261217.tle`, 10540 satellites, 0 SGP4 failures
- Source: `https://celestrak.org/NORAD/elements/gp.php?GROUP=starlink&FORMAT=tle`
- Downloaded: 2026-12-17
- TLE epochs: 2026-12-14T00:23:05Z through 2026-12-16T22:00:01Z
- Display epoch: 2026-12-16T22:00:01.999Z, frame TEME, Earth angle is GMST at that epoch
- Globe file: `web/data/starlink-sgp4.bin`, 121 samples per revolution, interpolated, shown at 24× mean motion
- SHA-256 TLE (CRLF): `825a935c39fbb557b15ce1c2df5337c6e6f84d3fba1472152f06c66312414602`
- SHA-256 TLE (LF): `ea0f61b29261e2fbf2a3b9ab356c4ff8bd4c12ae26b005748ff9daeb77c1b6c1`
- SHA-256 globe file: `68a85420cf051aa189ce111ab02d8a8df7c27329cd326b1aa8dae6f0f00a3cd6`

```bash
cargo run --offline -- starlink-display
cargo run --locked --no-default-features --features assets --example orbit_preview -- --check
./build-wasm.sh
python scripts/test-orbit-display.py
```

The orbit dialog starts with 12 tracks extracted from this same binary and
rounded to metres. Running the Rust `orbit_preview` example without `-- --check`
regenerates the preview and the full array of Starlink numbers. The v1
binary has no IDs, so verify both hashes and zero skipped rows before
updating the catalog. The menu includes the preview and a selection of
high-elevation objects. The highest-satellite button uses the current frame.

Both views call the Rust replay module through WASM to interpolate four neighbouring TEME samples, rotate by the epoch
GMST plus the elapsed sidereal angle and calculate geometric elevation and
slant range at the WGS84 site. The globe uses a spherical display surface.
The map projects geocentric latitude and longitude. The 80-minute replay
ends before any track repeats. The Python comparison uses the same source
TLEs to check interpolation and frame conventions. It provides no independent
satellite or receiver position truth.

The historical homepage subset:

- Source: CelesTrak Starlink GP elements,
  `https://celestrak.org/NORAD/elements/gp.php?GROUP=starlink&FORMAT=tle`
- Downloaded: 2026-12-13 (Asia/Shanghai)
- Subset: first 12 Starlink entries, `starlink_scene_20261212.tle`
- Subset SHA-256: `c0314c45b35f8e34cf026483e38c4a659c4552a97bef2f018b2e182b9295428b`
- TLE epoch: 2026-12-12T20:14:04.722Z

Generate the scene:

```bash
SATKIT_DATA=data/satkit-data cargo run -- orbit-scene --count 12 --samples 180
```

- `web/data/orbit-scene.json`
- SHA-256: `2c381b318635ae82797966b09ba4625649cca514c1bc38a2ff85c5e4de306f1d`

The scene stores three tracks per satellite:

- `sgp4`: TLE-native SGP4, rotated TEME -> GCRF
- `hpop`: J2 RK4 fallback (kept for non-native builds)
- `hpop_full`: SatKit numerical HPOP in GCRF

## Full HPOP force model

- EGM2008 spherical harmonics, degree/order **70 x 70**
- Sun and Moon third-body gravity, **JPL DE440**
- Solid Earth tides, IERS 2010
- Schwarzschild relativistic correction
- NRLMSISE-00 drag, with observed F10.7/Ap plus SWPC/MSAFE forecast
- Cannonball solar radiation pressure
- Verner 9(8) RKV98, absolute/relative tolerance `1e-10`, dense output
- Earth orientation required, not extrapolated

Satellite properties:

- `Cd A/m` derived from the TLE `B*` field
- `Cr A/m = 0.6 * Cd A/m` (an assumption; no measured area/mass is available)
- Initial GCRF state is the TLE/SGP4 osculating state rotated TEME -> GCRF

## Data files

SatKit downloads the force-model data to `data/satkit-data` (ignored by git):

- JPL ephemeris `linux_p1550p2650.440` (102 MB)
- IERS `finals2000A.all`
- GFZ `Kp_ap_Ap_SN_F107_since_1932.txt`
- SWPC 45-day forecast and MSAFE F10.7 table

The generated scene is committed, so the deployed page does not need the
data files or SatKit.

## Validation

- 12 satellites, 181 points per orbit.
- Full HPOP versus SGP4 over one orbit: maximum separation **1.596 km**.
  This is a model difference, not an independent accuracy claim.
- No independent precise orbit (SLR/GNSS/OD) truth is available; the full
  force model must not be described as a certified orbit solution.
