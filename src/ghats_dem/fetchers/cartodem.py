"""CartoDEM (the DEM we correct).

CartoDEM tiles are downloaded BY HAND from the ISRO Bhuvan / Bhoonidhi portal (there is no download API).
This module does everything around that manual step:

  1. writes a checklist of the 1-degree tiles you need (with tile-centre coordinates for the portal search)
  2. indexes the GeoTIFFs you placed in data/raw/cartodem/tiles/
  3. reports which needed tiles are missing or only partly covered
  4. reads any tile window from the downloaded files and aligns it to the shared 30 m grid

The files can have any names, sizes or tile layout: coverage is decided from their real bounds.
"""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import rasterio
from shapely.geometry import box
from shapely.ops import unary_union

from ghats_dem.config import DATA_RAW, load_pipeline_cfg
from ghats_dem.geo import parse_tile_id
from ghats_dem.grid import TileGrid, first_valid, make_tile_grid, warp_dataset_band
from ghats_dem.io_utils import atomic_write_text, write_json


def tile_dir() -> Path:
    cfg = load_pipeline_cfg()["cartodem"]
    return DATA_RAW.parent / cfg["tile_dir"]


def write_checklist(tiles: list[str], tiles_by_region: dict[str, list[str]], out_csv: Path) -> Path:
    """One row per needed tile, with the centre coordinate to type into the portal search."""
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    region_of: dict[str, list[str]] = {}
    for reg, ts in tiles_by_region.items():
        for t in ts:
            region_of.setdefault(t, []).append(reg)
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["tile_id", "centre_lat", "centre_lon", "regions", "downloaded"])
        for t in tiles:
            lon0, lat0 = parse_tile_id(t)
            w.writerow([t, lat0 + 0.5, lon0 + 0.5, "+".join(region_of.get(t, [])), ""])
    return out_csv


def index_tiles(directory: Path | None = None, index_path: Path | None = None) -> list[dict]:
    """Read the bounds of every .tif in the folder once and cache them (so per-tile work never reopens all files)."""
    directory = directory or tile_dir()
    files = sorted(list(Path(directory).glob("*.tif")) + list(Path(directory).glob("*.tiff")))
    entries = []
    for p in files:
        try:
            with rasterio.open(p) as ds:
                b = ds.bounds
                entries.append({
                    "path": str(p), "name": p.name,
                    "west": b.left, "south": b.bottom, "east": b.right, "north": b.top,
                    "crs": str(ds.crs), "width": ds.width, "height": ds.height, "count": ds.count,
                    "nodata": ds.nodata, "res_x": ds.res[0], "res_y": ds.res[1],
                })
        except Exception as e:  # noqa: BLE001 - a corrupt download must not stop the indexing
            entries.append({"path": str(p), "name": p.name, "error": f"{type(e).__name__}: {e}"})
    if index_path:
        write_json(index_path, entries)
    return entries


def _entry_box(e: dict):
    return box(e["west"], e["south"], e["east"], e["north"])


def coverage_report(tiles: list[str], entries: list[dict]) -> dict:
    """Fraction of each needed tile covered by the union of downloaded files. Assumes lon/lat (EPSG:4326) files."""
    good = [e for e in entries if "error" not in e]
    bad = [e for e in entries if "error" in e]
    union = unary_union([_entry_box(e) for e in good]) if good else None
    rows = {}
    for t in tiles:
        lon0, lat0 = parse_tile_id(t)
        sq = box(lon0, lat0, lon0 + 1, lat0 + 1)
        frac = 0.0 if union is None else float(union.intersection(sq).area / sq.area)
        rows[t] = round(frac, 4)
    missing = [t for t, f in rows.items() if f < 0.001]
    partial = [t for t, f in rows.items() if 0.001 <= f < 0.98]
    return {
        "n_files": len(good), "n_unreadable_files": len(bad), "unreadable": [e["name"] for e in bad],
        "n_tiles_needed": len(tiles), "n_complete": sum(1 for f in rows.values() if f >= 0.98),
        "missing": missing, "partial": partial, "coverage": rows,
        "non_wgs84_files": [e["name"] for e in good if e["crs"] not in ("EPSG:4326",)],
    }


def read_dem_tile(grid: TileGrid, entries: list[dict] | None = None) -> np.ndarray | None:
    """CartoDEM heights on the tile grid (metres, NaN where there is no data). None if no file touches the tile."""
    cfg = load_pipeline_cfg()["cartodem"]
    entries = entries if entries is not None else index_tiles()
    sq = box(*grid.bounds)
    hit = [e for e in entries if "error" not in e and _entry_box(e).intersects(sq)]
    if not hit:
        return None
    layers = []
    for e in hit:
        with rasterio.open(e["path"]) as ds:
            arr = warp_dataset_band(ds, 1, grid)
        arr[arr == np.float32(cfg["nodata"])] = np.nan
        layers.append(arr)
    dem = first_valid(layers)
    dem[(dem < cfg["valid_min_m"]) | (dem > cfg["valid_max_m"])] = np.nan
    return dem
