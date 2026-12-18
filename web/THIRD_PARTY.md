# Third-party assets

- `three.module.min.js` — Three.js r160, MIT License, https://threejs.org/
  Vendored unmodified module build.
- `assets/earth-day.jpg` — NASA land/ocean/ice map, public domain,
  Wikimedia file `Land_ocean_ice_2048.jpg`:
  https://commons.wikimedia.org/wiki/File:Land_ocean_ice_2048.jpg

- `satkit` 0.25 — MIT OR Apache-2.0, https://satkit.dev/. Used natively to
  generate the full-HPOP track; this track is an offline diagnostic.

The optional 3D view loads Three.js, the Earth texture and the SGP4 binary catalog. The HPOP force-model
data (JPL DE440, IERS EOP, GFZ/NOAA space weather, MSAFE) is downloaded to
`data/satkit-data` and is not distributed in this repository.
