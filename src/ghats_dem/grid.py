"""One shared pixel lattice for the whole project.

Every tile snaps to the SAME global 1-arc-second lattice (origin at integer degrees), so two layers
that are both 'on the tile grid' are pixel-for-pixel identical, and neighbouring tiles line up exactly.
(This is the lesson of the plains project: 'same resolution + same CRS' does not guarantee 'same grid'.)
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import rasterio
from rasterio.transform import Affine
from rasterio.warp import Resampling, reproject

from ghats_dem.config import grid_cfg
from ghats_dem.geo import parse_tile_id, row_latitudes


_EPS = 1e-6  # guards floor() against floating-point error exactly on a pixel edge


@dataclass(frozen=True)
class TileGrid:
    tile_id: str
    lon0: int
    lat0: int
    pixel_deg: float
    tile_deg: float
    halo: int

    @property
    def core(self) -> int:
        return int(round(self.tile_deg / self.pixel_deg))

    @property
    def width(self) -> int:
        return self.core + 2 * self.halo

    @property
    def height(self) -> int:
        return self.core + 2 * self.halo

    @property
    def west(self) -> float:
        return self.lon0 - self.halo * self.pixel_deg

    @property
    def north(self) -> float:
        return self.lat0 + self.tile_deg + self.halo * self.pixel_deg

    @property
    def east(self) -> float:
        return self.west + self.width * self.pixel_deg

    @property
    def south(self) -> float:
        return self.north - self.height * self.pixel_deg

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        """(west, south, east, north) INCLUDING the halo."""
        return (self.west, self.south, self.east, self.north)

    @property
    def core_bounds(self) -> tuple[float, float, float, float]:
        return (float(self.lon0), float(self.lat0), self.lon0 + self.tile_deg, self.lat0 + self.tile_deg)

    @property
    def transform(self) -> Affine:
        return Affine(self.pixel_deg, 0.0, self.west, 0.0, -self.pixel_deg, self.north)

    @property
    def core_transform(self) -> Affine:
        return Affine(self.pixel_deg, 0.0, float(self.lon0), 0.0, -self.pixel_deg, self.lat0 + self.tile_deg)

    @property
    def crs(self) -> str:
        return "EPSG:4326"

    def row_lats(self) -> np.ndarray:
        return row_latitudes(self.north, self.height, self.pixel_deg)

    def core_slice(self) -> tuple[slice, slice]:
        h = self.halo
        return slice(h, h + self.core), slice(h, h + self.core)

    def profile(self, count: int = 1, dtype: str = "float32", nodata=np.nan, core_only: bool = False) -> dict:
        return {
            "driver": "GTiff",
            "height": self.core if core_only else self.height,
            "width": self.core if core_only else self.width,
            "count": count,
            "dtype": dtype,
            "crs": self.crs,
            "transform": self.core_transform if core_only else self.transform,
            "nodata": nodata,
            "compress": "deflate",
            "interleave": "band",    # pixel interleave + band-by-band writing leaves dead space in compressed files (2x size, 4x slower)
            "predictor": 3 if np.dtype(dtype).kind == "f" else 2,
            "tiled": True,
            "blockxsize": 256,
            "blockysize": 256,
        }

    def point_pixel(self, lon, lat):
        """(row, col) of points in the halo-padded array."""
        col = np.floor((np.asarray(lon) - self.west) / self.pixel_deg + _EPS).astype(int)
        row = np.floor((self.north - np.asarray(lat)) / self.pixel_deg + _EPS).astype(int)
        return row, col

    def core_point_pixel(self, lon, lat):
        """(row, col) of points in a CORE-ONLY raster (no halo). Points on the tile edge are clipped inside."""
        col = np.floor((np.asarray(lon) - self.lon0) / self.pixel_deg + _EPS).astype(int)
        row = np.floor((self.lat0 + self.tile_deg - np.asarray(lat)) / self.pixel_deg + _EPS).astype(int)
        return np.clip(row, 0, self.core - 1), np.clip(col, 0, self.core - 1)


def make_tile_grid(tile: str, halo: int | None = None) -> TileGrid:
    g = grid_cfg()
    lon0, lat0 = parse_tile_id(tile)
    return TileGrid(tile, lon0, lat0, float(g["pixel_deg"]), float(g["tile_deg"]), int(g["halo_px"] if halo is None else halo))


def warp_to_grid(source, grid: TileGrid, src_transform=None, src_crs=None, src_nodata=None,
                 resampling: Resampling = Resampling.bilinear, dtype=np.float32) -> np.ndarray:
    """Resample a rasterio band (or a NumPy array + its transform/CRS) onto the tile grid. Missing = NaN."""
    dst = np.full((grid.height, grid.width), np.nan, dtype=dtype)
    reproject(
        source=source,
        destination=dst,
        src_transform=src_transform,
        src_crs=src_crs,
        src_nodata=src_nodata,
        dst_transform=grid.transform,
        dst_crs=grid.crs,
        dst_nodata=np.nan,
        resampling=resampling,
    )
    return dst


def warp_dataset_band(ds: "rasterio.io.DatasetReader", band: int, grid: TileGrid,
                      resampling: Resampling = Resampling.bilinear) -> np.ndarray:
    return warp_to_grid(rasterio.band(ds, band), grid, src_nodata=ds.nodata, resampling=resampling)


def first_valid(layers: list[np.ndarray]) -> np.ndarray:
    """Merge layers: each pixel takes the first layer that has a finite value."""
    out = np.full_like(layers[0], np.nan)
    for lyr in layers:
        take = ~np.isfinite(out) & np.isfinite(lyr)
        out[take] = lyr[take]
    return out


def write_layer(path, grid: TileGrid, arrays: dict[str, np.ndarray] | np.ndarray, descriptions: list[str] | None = None,
                core_only: bool = False) -> None:
    """Write one or several float32 bands to a compressed GeoTIFF (atomic: temp file then rename)."""
    import os
    from pathlib import Path

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(arrays, np.ndarray):
        names, stack = ["band1"], [arrays]
    else:
        names, stack = list(arrays.keys()), list(arrays.values())
    names = descriptions or names
    sl = grid.core_slice()
    tmp = path.with_suffix(".part.tif")
    with rasterio.open(tmp, "w", **grid.profile(count=len(stack), core_only=core_only)) as dst:
        for k, (nm, arr) in enumerate(zip(names, stack), start=1):
            dst.write((arr[sl] if core_only else arr).astype(np.float32), k)
            dst.set_band_description(k, nm)
    os.replace(tmp, path)


def read_layer(path, bands: list[int] | None = None) -> tuple[np.ndarray, list[str]]:
    with rasterio.open(path) as src:
        idx = bands or list(range(1, src.count + 1))
        data = src.read(idx).astype(np.float32)
        names = [src.descriptions[i - 1] or f"band{i}" for i in idx]
    return data, names
