# Third-party assets

## Downlink monitor

The embedded replay includes transformed data © 2026 Wenkai Qin, Mark L.
Psiaki, John R. Bowman and Todd E. Humphreys, [paper](https://doi.org/10.1038/s44459-026-00075-6),
[original dataset](https://rnl-data.ae.utexas.edu/datastore/supplementaryMaterial/qin-starlink-pilots/),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Changes include
symbol extraction, normalization, quantization, relative spectra, decoded
state fields and mixed IF playback. This attribution applies to the Qin
subset. The separate 2472 archive is derived from the project's existing
legacy recording. See [provenance and limits](https://github.com/spacelibres/LeoSOP/blob/main/docs/downlink.md).

## Station estimates

The browser queries [GeoJS](https://www.geojs.io/docs/v1/endpoints/geo/)
at `https://get.geojs.io/v1/ip/geo.json` for approximate coordinates.
The provider receives the visitor's public IP. The request omits cookies,
the referrer and any form input. The app discards the raw IP. Tab session
storage keeps trial coordinates, source, approximate place and reported
accuracy when available. A VPN can locate the exit instead of the receiver.

The height tiles in `data/relief/` are derived from NOAA National Centers
for Environmental Information (2022), [ETOPO 2022 15 Arc-Second Global Relief
Model](https://doi.org/10.25921/fd45-gt74), using the v1 60 arc-second
[ice surface](https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO2022/data/60s/60s_surface_elev_gtif/ETOPO_2022_v1_60s_N90W180_surface.tif)
and [geoid](https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO2022/data/60s/60s_geoid_gtif/ETOPO_2022_v1_60s_N90W180_geoid.tif)
GeoTIFFs, accessed 2026-12-21. See the [ETOPO user guide](https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO2022/docs/1.2%20ETOPO%202022%20User%20Guide.pdf).

To reproduce the tiles, save the two files as `target/relief/surface_elev.tif`
and `target/relief/geoid.tif`, then run
`cargo run --release --locked --no-default-features --features assets --example station_relief`.
Append `-- --check` to compare bytes without writing. Rust verifies both source hashes.
It takes separate 5 by 5 cell medians of surface H and geoid undulation N,
then rounds max(H, 0) + N to whole metres for an approximate WGS84 height.
Using sea level for nonpositive H avoids offshore IP centroids falling on
the seabed. It also affects below-sea-level land. Rugged areas and coastlines
can have large errors. The model excludes buildings and antenna height.

Each 30° tile has 360 by 360 little-endian signed 16-bit samples in row order
from the northwest. Tile indices begin at 90° N, 180° W. Subtracting 10,000
from samples with H ≤ 0 flags the sea-level assumption independently of the
sign of the ellipsoid height. The browser requests one tile from this site.

## Other assets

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
