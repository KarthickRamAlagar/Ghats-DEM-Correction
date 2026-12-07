"""Observed-flood frequency from Copernicus GFM scenes on a fixed lat/lon grid per focus box.

For every scene that touches a box: read the ensemble flood extent (1 flooded, 0 dry, 255 no data) re-projected onto the box grid,
mask pixels listed in the exclusion layer when one is found, and add to two counters. Frequency = flooded / valid observations.
Pixels flooded in at least `permanent_share` of their observations are permanent water, not event flooding.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT
from rasterio.warp import transform_bounds

LAYER_TOKENS = r"ensemble_flood_extent|ensemble_flood|flood_extent|exclusion_mask|exclusion_layer|exclusion|advisory_flags|advflag"


@dataclass
class BoxGrid:
    name: str
    bbox: tuple          # W S E N
    res_deg: float

    @property
    def width(self) -> int:
        return int(round((self.bbox[2] - self.bbox[0]) / self.res_deg))

    @property
    def height(self) -> int:
        return int(round((self.bbox[3] - self.bbox[1]) / self.res_deg))

    @property
    def transform(self):
        return from_origin(self.bbox[0], self.bbox[3], self.res_deg, self.res_deg)


def stem_key(name: str) -> str:
    """File name with the layer word removed, so the flood-extent and exclusion files of one scene share a key."""
    s = Path(name).stem.lower()
    s = re.sub(LAYER_TOKENS, "", s)
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def _pairs_from_items(gfm_dir: Path) -> dict[str, Path]:
    """flood-extent file -> exclusion file, read from items.csv (written by the GFM fetch). One exclusion mask is shared by many scenes of
    a tile, so it is downloaded once and its name does not match the scene names: items.csv is the only exact pairing."""
    f = Path(gfm_dir) / "items.csv"
    if not f.exists():
        return {}
    import csv

    out: dict[str, Path] = {}
    with open(f, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            fe, ex = (r.get("ensemble_flood_extent") or "").strip(), (r.get("exclusion_mask") or "").strip()
            if fe and ex:
                a, b = Path(gfm_dir) / fe.replace("\\", "/"), Path(gfm_dir) / ex.replace("\\", "/")
                if b.exists():
                    out[str(a.resolve())] = b
    return out


def list_scenes(gfm_dir: Path) -> list[dict]:
    """One row per flood-extent file: path, date (from the year/month folders and the name), exclusion path if any.
    Pairing order: items.csv (exact), then a shared file name (fallback for folders without items.csv)."""
    flood_dir = Path(gfm_dir) / "ensemble_flood_extent"
    excl_dir = Path(gfm_dir) / "exclusion_mask"
    excl = {}
    if excl_dir.exists():
        for p in excl_dir.rglob("*.tif"):
            excl[stem_key(p.name)] = p
    exact = _pairs_from_items(gfm_dir)
    rows = []
    for p in sorted(flood_dir.rglob("*.tif")) if flood_dir.exists() else []:
        m = re.search(r"(20\d{2})(\d{2})(\d{2})", p.name)
        date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else f"{p.parent.parent.name}-{p.parent.name}-01"
        ex = exact.get(str(p.resolve())) or excl.get(stem_key(p.name))
        rows.append({"path": p, "date": date, "key": stem_key(p.name), "exclusion": ex, "paired_by": "items.csv" if str(p.resolve()) in exact else ("name" if ex else "none")})
    return rows


def _read_on_grid(path: Path, grid: BoxGrid, nodata_out: int = 255):
    """Layer re-projected onto the box grid (nearest); None when the file does not touch the box."""
    with rasterio.open(path) as src:
        if src.crs is None:
            return None
        w, s, e, n = transform_bounds(src.crs, "EPSG:4326", *src.bounds, densify_pts=21)
        bw, bs, be, bn = grid.bbox
        if e <= bw or w >= be or n <= bs or s >= bn:
            return None
        src_nd = src.nodata if src.nodata is not None else 255
        with WarpedVRT(src, crs="EPSG:4326", transform=grid.transform, width=grid.width, height=grid.height,
                       resampling=Resampling.nearest, nodata=nodata_out, src_nodata=src_nd) as vrt:
            return vrt.read(1)


def scene_masks(scene: dict, grid: BoxGrid):
    """(flooded, valid) boolean arrays on the box grid, or None if the scene misses the box or has no valid pixel."""
    a = _read_on_grid(scene["path"], grid)
    if a is None:
        return None
    valid = a != 255
    if scene.get("exclusion") is not None:
        x = _read_on_grid(scene["exclusion"], grid)
        if x is not None:
            valid &= x != 1                       # 1 = excluded (radar shadow, dense vegetation, ...): flood state unknown there
    if not valid.any():
        return None
    return (a == 1) & valid, valid


def summarise(flood_count, valid_count, min_obs: int = 3, permanent_share: float = 0.9):
    """freq (NaN where fewer than min_obs observations), permanent-water mask, and the event-only frequency."""
    v = valid_count.astype("float32")
    with np.errstate(invalid="ignore", divide="ignore"):
        freq = np.where(valid_count >= min_obs, flood_count / np.maximum(v, 1), np.nan).astype("float32")
    perm = (freq >= permanent_share)
    event = np.where(perm, np.nan, freq).astype("float32")
    return freq, perm.astype("uint8"), event


def write_box_tif(path: Path, grid: BoxGrid, flood_count, valid_count, freq, perm, event) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    bands = [freq, event, flood_count.astype("float32"), valid_count.astype("float32"), perm.astype("float32")]
    names = ["frequency", "event_frequency", "flood_count", "valid_count", "permanent_water"]
    prof = dict(driver="GTiff", height=grid.height, width=grid.width, count=len(bands), dtype="float32", crs="EPSG:4326",
                transform=grid.transform, nodata=np.nan, compress="deflate", tiled=True, blockxsize=256, blockysize=256)
    with rasterio.open(path, "w", **prof) as dst:
        for i, (b, n) in enumerate(zip(bands, names), 1):
            dst.write(b, i)
            dst.set_band_description(i, n)
