"""Store and load the per-tile 'aligned' layers (every layer already on the tile grid, halo included).

One small GeoTIFF per source keeps stages independent: re-fetching Sentinel-2 never touches the DEM layers.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np

from ghats_dem import config
from ghats_dem.grid import TileGrid, read_layer, write_layer

SOURCES = ("cartodem", "copdem", "sentinel2", "worldcover", "sentinel1", "canopy")


def layer_path(tile: str, source: str) -> Path:
    return config.aligned_dir(tile) / f"{source}.tif"


def save_aligned(grid: TileGrid, source: str, arrays: dict[str, np.ndarray]) -> Path:
    p = layer_path(grid.tile_id, source)
    write_layer(p, grid, arrays, core_only=False)
    return p


def has_aligned(tile: str, source: str) -> bool:
    return layer_path(tile, source).exists()


def load_aligned(tile: str) -> dict[str, dict[str, np.ndarray]]:
    """{source: {band_name: array}} for every aligned file that exists for the tile."""
    out: dict[str, dict[str, np.ndarray]] = {}
    for s in SOURCES:
        p = layer_path(tile, s)
        if p.exists():
            data, names = read_layer(p)
            out[s] = {n: data[i] for i, n in enumerate(names)}
    return out


def delete_aligned(tile: str) -> None:
    shutil.rmtree(config.aligned_dir(tile), ignore_errors=True)
