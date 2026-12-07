"""Sentinel-2 L2A dry-season median composite per 1-degree tile (Microsoft Planetary Computer, no login).

Differences from the plains project (and why):
  * Plains: one least-cloudy scene per grid cell per year, 75% of labels matched to a later year.
    Ghats: ONE static multi-year composite (all dry seasons in config), clearly labelled as such.
  * Cloud, cloud shadow, terrain shadow and snow are removed with the scene classification layer (SCL).
  * Reflectance uses the scale/offset published with each asset (processing baseline 04.00 added an
    offset of -1000 DN in 2022; ignoring it biases every index).
  * The median is computed from a disk-backed stack in row chunks, so a 1-degree tile needs ~1 GB of
    RAM instead of ~10 GB.
"""
from __future__ import annotations

import re
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Callable, Iterable

import numpy as np
import planetary_computer
import pystac_client
import rasterio
from rasterio.warp import Resampling

from ghats_dem.config import load_pipeline_cfg
from ghats_dem.grid import TileGrid, warp_dataset_band
from ghats_dem.io_utils import get_logger, retry

log = get_logger("sentinel2")
PC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
_MGRS_RE = re.compile(r"_T(\d{2}[A-Z]{3})_")


def open_catalog():
    """UNSIGNED catalogue: file links are signed one by one right before each read (see _href).
    sign_inplace signed every link once when a tile started; the Planetary Computer token lives ~45 min and a signed link cannot be
    re-signed, so any tile still reading after that failed with WarpOperationError (seen at exactly 45m02s on two different runs)."""
    return pystac_client.Client.open(PC_URL)


def _href(item, key: str) -> str:
    """Link of one asset with a fresh token (the library caches tokens and renews them when under a minute is left)."""
    return planetary_computer.sign_url(item.assets[key].href)


# ----------------------------------------------------------------------------- seasons
def season_windows(years: Iterable[int], months: list[int]) -> list[tuple[str, str]]:
    """Date windows for a cyclic run of months. [12,1,2,3] with year Y -> 1 Dec (Y-1) .. 31 Mar Y."""
    ms = sorted(set(months))
    if not ms:
        raise ValueError("season_months is empty")
    # find the first month of the cyclic run (the month whose predecessor is not in the set)
    start = next((m for m in ms if ((m - 2) % 12) + 1 not in ms), ms[0])
    run, m = [start], start
    while True:
        m = m % 12 + 1
        if m in ms and m not in run:
            run.append(m)
        else:
            break
    wraps = run[-1] < run[0]
    last = run[-1]
    out = []
    for y in years:
        y0 = y - 1 if wraps else y
        d0 = date(y0, run[0], 1)
        nxt_y, nxt_m = (y, last + 1) if last < 12 else (y + 1, 1)
        d1 = date(nxt_y, nxt_m, 1).toordinal() - 1
        out.append((d0.isoformat(), date.fromordinal(d1).isoformat()))
    return out


# ----------------------------------------------------------------------------- scene selection
def mgrs_of(item) -> str:
    v = item.properties.get("s2:mgrs_tile")
    if v:
        return str(v)
    m = _MGRS_RE.search(item.id)
    return m.group(1) if m else "unknown"


def select_scenes(items: list, max_per_mgrs: int) -> list:
    """Keep the lowest-cloud scenes of every Sentinel-2 granule square (so one square cannot crowd out the others)."""
    groups: dict[str, list] = defaultdict(list)
    for it in items:
        groups[mgrs_of(it)].append(it)
    chosen = []
    for g in groups.values():
        g.sort(key=lambda i: i.properties.get("eo:cloud_cover", 100.0))
        chosen.extend(g[:max_per_mgrs])
    return chosen


def search_scenes(grid: TileGrid, catalog=None, cfg: dict | None = None) -> list:
    cfg = cfg or load_pipeline_cfg()["sentinel2"]
    catalog = catalog or open_catalog()
    found = {}
    for d0, d1 in season_windows(cfg["years"], cfg["season_months"]):
        res = retry(
            lambda d0=d0, d1=d1: list(catalog.search(
                collections=[cfg["collection"]], bbox=grid.bounds, datetime=f"{d0}/{d1}",
                query={"eo:cloud_cover": {"lt": cfg["max_cloud_pct"]}}).items()),
            what=f"STAC search S2 {grid.tile_id} {d0}", logger=log)
        for it in res:
            found[it.id] = it
    return select_scenes(list(found.values()), cfg["max_scenes_per_mgrs"])


# ----------------------------------------------------------------------------- reading
def scale_offset(item, asset_key: str) -> tuple[float, float]:
    """Reflectance = DN*scale + offset, from the asset's raster:bands metadata, else the documented defaults."""
    try:
        rb = item.assets[asset_key].extra_fields.get("raster:bands", [{}])[0]
        if "scale" in rb:
            return float(rb["scale"]), float(rb.get("offset", 0.0))
    except Exception:  # noqa: BLE001
        pass
    dt = item.datetime.date() if item.datetime else date(2020, 1, 1)
    return 1e-4, (-0.1 if dt >= date(2022, 1, 25) else 0.0)


def read_scl_valid(item, grid: TileGrid, valid_classes: list[int]) -> np.ndarray:
    """Boolean validity mask on the tile grid from the scene classification layer (nearest neighbour)."""
    with rasterio.open(_href(item, "SCL")) as ds:
        scl = warp_dataset_band(ds, 1, grid, resampling=Resampling.nearest)
    return np.isin(scl, valid_classes)  # NaN (no coverage) is never in the list -> invalid


def read_band(item, band: str, grid: TileGrid) -> np.ndarray:
    scale, off = scale_offset(item, band)
    with rasterio.open(_href(item, band)) as ds:
        dn = warp_dataset_band(ds, 1, grid, resampling=Resampling.bilinear)
    dn[dn <= 0] = np.nan  # DN 0 = no data
    return (dn * scale + off).astype(np.float32)


# ----------------------------------------------------------------------------- compositing
def median_composite(n_layers: int, shape: tuple[int, int], layer_iter: Callable[[], Iterable[np.ndarray]],
                     tmp_dir: Path | None = None, chunk_rows: int = 256) -> tuple[np.ndarray, np.ndarray]:
    """nanmedian over layers, memory-bounded.

    layer_iter() yields n_layers float arrays (NaN = invalid). They are written to a disk-backed float16 stack
    (reflectance has 3-4 significant digits, float16 is enough), then the median is taken in row chunks.
    Returns (median float32, number_of_valid_observations int16).
    """
    tmp_dir = Path(tmp_dir) if tmp_dir else Path(tempfile.gettempdir())
    tmp_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=tmp_dir, suffix=".stack.npy", delete=False) as tf:
        path = tf.name
    try:
        stack = np.lib.format.open_memmap(path, mode="w+", dtype=np.float16, shape=(n_layers, *shape))
        k = 0
        for lyr in layer_iter():
            stack[k] = lyr.astype(np.float16)
            k += 1
        if k != n_layers:
            raise RuntimeError(f"layer_iter produced {k} layers, expected {n_layers}")
        stack.flush()
        med = np.full(shape, np.nan, dtype=np.float32)
        nobs = np.zeros(shape, dtype=np.int16)
        import warnings

        for r0 in range(0, shape[0], chunk_rows):
            block = np.asarray(stack[:, r0:r0 + chunk_rows, :], dtype=np.float32)
            nobs[r0:r0 + chunk_rows] = np.isfinite(block).sum(axis=0)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN slices -> NaN, which is what we want
                med[r0:r0 + chunk_rows] = np.nanmedian(block, axis=0)
        del stack
        return med, nobs
    finally:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:   # Windows refuses to delete a file that is still memory-mapped (e.g. after an error): leave it, never mask the real error
            log.warning(f"could not delete temporary file {path}; delete it by hand")


def composite_tile(grid: TileGrid, items: list, bands: list[str], valid_classes: list[int],
                   tmp_dir: Path | None = None, min_valid_frac: float = 0.02) -> dict[str, np.ndarray]:
    """{band: median reflectance, 's2_nobs': valid observation count} for one tile.

    Scenes whose cloud-free pixels cover less than `min_valid_frac` of the tile are dropped after the (cheap) mask read:
    they would add network time and almost no data.
    """
    if not items:
        raise ValueError("no scenes to composite")
    masks, kept = [], []
    for k, it in enumerate(items, start=1):
        m = read_scl_valid(it, grid, valid_classes)
        frac = float(m.mean())
        if frac >= min_valid_frac:
            masks.append(m); kept.append(it)
        log.info(f"  {grid.tile_id} mask {k}/{len(items)} {mgrs_of(it)} usable {frac:.0%}{'' if frac >= min_valid_frac else ' -> dropped'}")
    if not kept:
        raise ValueError("no scene has usable pixels on this tile")
    items = kept
    out: dict[str, np.ndarray] = {}
    nobs_ref = None
    for b in bands:
        def gen(b=b):
            for k, (it, m) in enumerate(zip(items, masks), start=1):
                a = read_band(it, b, grid)
                a[~m] = np.nan
                if k % 6 == 0 or k == len(items):
                    log.info(f"  {grid.tile_id} {b}: scene {k}/{len(items)}")
                yield a
        med, nobs = median_composite(len(items), (grid.height, grid.width), gen, tmp_dir)
        out[b] = med
        nobs_ref = nobs if nobs_ref is None else np.minimum(nobs_ref, nobs)
    out["s2_nobs"] = nobs_ref.astype(np.float32)
    return out
