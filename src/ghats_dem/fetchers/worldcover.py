"""ESA WorldCover (10 m land cover) from Planetary Computer, aggregated to the 30 m tile grid.

Gives physically meaningful canopy/land-use inputs without any classifier of our own:
  * wc_tree_frac, wc_shrub_frac, wc_grass_frac, wc_crop_frac, wc_built_frac, wc_water_frac
    = fraction of the 30 m cell covered by that class (area average of the 10 m classes)
  * wc_class = the most frequent class in the cell (mode)
"""
from __future__ import annotations

import numpy as np
import planetary_computer
import pystac_client
import rasterio
from rasterio.warp import Resampling
from rasterio.windows import from_bounds

from ghats_dem.config import load_pipeline_cfg
from ghats_dem.grid import TileGrid, warp_to_grid
from ghats_dem.io_utils import retry

PC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"


def open_catalog():
    return pystac_client.Client.open(PC_URL, modifier=planetary_computer.sign_inplace)


def class_fractions(src: np.ndarray, src_transform, src_crs, grid: TileGrid, fraction_classes: dict[str, int]) -> dict[str, np.ndarray]:
    """Turn a 10 m class array into per-class fractions + the mode class on the tile grid (pure function, unit-tested)."""
    out: dict[str, np.ndarray] = {}
    for name, code in fraction_classes.items():
        binary = (src == code).astype(np.float32)
        out[f"wc_{name}_frac"] = warp_to_grid(binary, grid, src_transform=src_transform, src_crs=src_crs,
                                              resampling=Resampling.average)
    out["wc_class"] = warp_to_grid(src.astype(np.float32), grid, src_transform=src_transform, src_crs=src_crs,
                                   resampling=Resampling.mode)
    return out


def read_worldcover_tile(grid: TileGrid, catalog=None) -> dict[str, np.ndarray] | None:
    cfg = load_pipeline_cfg()["worldcover"]
    catalog = catalog or open_catalog()
    items = retry(lambda: list(catalog.search(collections=[cfg["collection"]], bbox=grid.bounds,
                                              datetime=f"{cfg['year']}-01-01/{cfg['year']}-12-31").items()),
                  what=f"STAC search WorldCover {grid.tile_id}")
    if not items:
        return None
    acc: dict[str, np.ndarray] = {}
    for it in items:
        with rasterio.open(it.assets["map"].href) as ds:
            win = from_bounds(*grid.bounds, transform=ds.transform).round_offsets().round_lengths()
            arr = retry(lambda: ds.read(1, window=win, boundless=True, fill_value=0), what=f"read WorldCover {it.id}")
            tr = ds.window_transform(win)
            part = class_fractions(arr, tr, ds.crs, grid, cfg["fraction_classes"])
        for k, v in part.items():
            if k not in acc:
                acc[k] = v
            else:  # neighbouring 3-degree squares only overlap by the halo; first valid wins
                take = ~np.isfinite(acc[k]) | (acc[k] == 0) & np.isfinite(v)
                acc[k] = np.where(take, v, acc[k])
    return acc
