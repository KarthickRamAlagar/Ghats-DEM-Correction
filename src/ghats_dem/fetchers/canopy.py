"""Canopy height (metres) from GeoTIFFs YOU place in data/external/canopy_height/ (no automatic download).

Suggested sources: Potapov et al. 2021 (GEDI + Landsat, 30 m) or Lang et al. 2023 (ETH, 10 m). Any GeoTIFF in any CRS
works; each file is warped onto the tile grid and the first file with a value wins. Empty folder -> feature left out.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio
from rasterio.warp import Resampling, transform_bounds

from ghats_dem import config
from ghats_dem.grid import TileGrid, first_valid, warp_dataset_band


def canopy_dir() -> Path:
    return config.DATA_ROOT / config.load_pipeline_cfg()["canopy_height"]["dir"]


def list_files(directory: Path | None = None) -> list[Path]:
    d = directory or canopy_dir()
    return sorted([*d.glob("*.tif"), *d.glob("*.tiff")]) if d.exists() else []


def read_canopy_tile(grid: TileGrid, files: list[Path] | None = None) -> np.ndarray | None:
    """Canopy height on the tile grid (NaN where unknown); None when no file touches the tile."""
    files = list_files() if files is None else files
    w, s, e, n = grid.bounds
    layers = []
    for f in files:
        with rasterio.open(f) as ds:
            if ds.crs is not None and str(ds.crs) != "EPSG:4326":
                bw, bs, be, bn = transform_bounds("EPSG:4326", ds.crs, w, s, e, n)
            else:
                bw, bs, be, bn = w, s, e, n
            sw, ss, se, sn = ds.bounds
            if be < sw or bw > se or bn < ss or bs > sn:
                continue
            layers.append(warp_dataset_band(ds, 1, grid, resampling=Resampling.average))
    if not layers:
        return None
    out = first_valid(layers)
    out[(out < 0) | (out > 100)] = np.nan          # a canopy height outside 0-100 m is a fill value, not a measurement
    return out
