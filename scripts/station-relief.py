"""Build the browser's 5 arc-minute WGS84 station-height tiles.

Run from the repo root with Python, numpy and Pillow. Place NOAA's ETOPO
2022 v1 60s global GeoTIFFs in target/relief as surface_elev.tif and
geoid.tif. See web/THIRD_PARTY.md for original URLs and limitations.
"""
import hashlib
from pathlib import Path

import numpy as np
from PIL import Image

SOURCES = {
    "surface_elev": "9d27d4b8ea8e76977e2988bca667d7c8fa68b927355feffcddd6b4875a7fd08e",
    "geoid": "7e93f8f14a0030207228af68be37b27d7f8cdfb5ab71fe1393e121fc45adfa3f",
}


def downsample(name):
    path = Path("target/relief") / (name + ".tif")
    with path.open("rb") as source:
        digest = hashlib.sha256()
        for block in iter(lambda: source.read(2**20), b""):
            digest.update(block)
    if digest.hexdigest() != SOURCES[name]:
        raise ValueError(f"Unexpected ETOPO file: {path}")
    Image.MAX_IMAGE_PIXELS = 21600 * 10800
    grid = np.empty((2160, 4320), dtype=np.float32)
    with Image.open(path) as image:
        if image.size != (21600, 10800) or image.mode != "F":
            raise ValueError(image.size)
        for row in range(0, 2160, 20):
            band = np.asarray(image.crop((0, row * 5, 21600, row * 5 + 100)))
            if (band < -12000).any() or not np.isfinite(band).all():
                raise ValueError("Missing ETOPO samples")
            grid[row:row + 20] = np.median(band.reshape(20, 5, 4320, 5), axis=(1, 3))
    return grid


def main():
    surface = downsample("surface_elev")
    geoid = downsample("geoid")
    # IP centroids can fall offshore. Never place a receiver on the seabed.
    # Flag the sea-level approximation separately from negative ellipsoid heights.
    height = np.rint(np.maximum(surface, 0) + geoid).astype("<i2")
    height[surface <= 0] -= 10000
    dest = Path("web/data/relief")
    dest.mkdir(exist_ok=True)
    for r, rows in enumerate(np.split(height, 6)):
        for c, tile in enumerate(np.hsplit(rows, 12)):
            tile.tofile(dest / f"r{r}-c{c}.i16")


if __name__ == "__main__":
    main()
