# TLE scene data

The 3D homepage is driven by a TLE subset, not by decorative orbits.

- Source: CelesTrak Starlink GP elements,
  `https://celestrak.org/NORAD/elements/gp.php?GROUP=starlink&FORMAT=tle`
- Downloaded: 2026-12-13 (Asia/Shanghai)
- Subset: first 12 Starlink entries, `starlink_scene_20261212.tle`
- Subset SHA-256: `c0314c45b35f8e34cf026483e38c4a659c4552a97bef2f018b2e182b9295428b`
- TLE epoch: 2026-12-12T20:14:04.722Z

Generated scene:

```bash
cargo run -- orbit-scene
```

- `web/data/orbit-scene.json`
- SHA-256: `1f9120745336688c5400806df9610a704614a0d94e6395a952381b3e98cbe883`

The scene stores both tracks for each satellite:

- `sgp4`: TLE-native SGP4/TEME positions
- `hpop`: numerical RK4 integration with the J2 gravity term, initialized from
  the SGP4 osculating state

`HPOP-J2` is a display-grade numerical propagator. It is not a full
EGM/space-weather HPOP, and the TLE mean-element convention is not converted to
a full osculating force-model state.

The 3D uses the HPOP-J2 track by default and draws the SGP4 track faintly for
comparison.
