"""Copernicus DEM GLO-30 from Microsoft Planetary Computer (free, no login).

Used twice: (1) as the baseline the corrected CartoDEM must beat, (2) as an input layer
(cop_minus_carto: where two independent DEMs disagree, one of them is probably wrong).
Heights are orthometric (EGM2008). Remote COG files are read window-by-window, nothing is stored raw.
"""
from __future__ import annotations

import numpy as np
import planetary_computer
import pystac_client
import rasterio

from ghats_dem.config import load_pipeline_cfg
from ghats_dem.grid import TileGrid, first_valid, warp_dataset_band
from ghats_dem.io_utils import retry

PC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"


def open_catalog():
    return pystac_client.Client.open(PC_URL, modifier=planetary_computer.sign_inplace)


def read_cop_tile(grid: TileGrid, catalog=None) -> np.ndarray | None:
    cfg = load_pipeline_cfg()["copernicus_dem"]
    catalog = catalog or open_catalog()
    items = retry(lambda: list(catalog.search(collections=[cfg["collection"]], bbox=grid.bounds).items()),
                  what=f"STAC search cop-dem {grid.tile_id}")
    if not items:
        return None
    layers = []
    for it in items:
        href = it.assets["data"].href
        with rasterio.open(href) as ds:
            layers.append(retry(lambda ds=ds: warp_dataset_band(ds, 1, grid), what=f"warp {it.id}"))
    dem = first_valid(layers)
    dem[(dem < -200) | (dem > 4000)] = np.nan
    return dem
