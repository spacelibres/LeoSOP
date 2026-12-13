# Third-party assets

- `three.module.min.js` — Three.js r160, MIT License, https://threejs.org/
  Vendored unmodified module build.
- `assets/earth-night.jpg` — Earth night-lights image from the three-globe
  examples (NASA Earth observation imagery, public domain):
  https://unpkg.com/three-globe/example/img/earth-night.jpg

- `satkit` 0.25 — MIT OR Apache-2.0, https://satkit.dev/. Used natively to
  generate the full-HPOP track; the deployed page only reads the resulting
  JSON.

These assets are used only by the 3D homepage stage. The HPOP force-model
data (JPL DE440, IERS EOP, GFZ/NOAA space weather, MSAFE) is downloaded to
`data/satkit-data` and is not distributed in this repository.
