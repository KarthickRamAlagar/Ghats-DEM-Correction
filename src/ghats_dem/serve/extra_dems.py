"""Height of the extra 30 m maps (AW3D30, NASADEM, FABDEM) at one map click, read from the tiles that scripts/fetch_dems_extra.py cached.

The feature rasters behind the map click do not carry these maps, so a request would otherwise reach the model without them. Reading only a 2 x 2 pixel
window keeps a click fast. Returns None when the tile is not on disk, the point is outside it or the pixels are voids: the engine then uses the neutral value.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

COLUMNS = {"aw_z": "aw", "nasa_z": "nasa", "fab_z": "fab"}


def _cache_dir(src: str) -> Path:
    from ghats_dem import config
    return Path(config.DATA_INTERIM) / "dems_extra" / src


def _tile_file(src: str, lat: float, lon: float) -> Path:
    la, lo = math.floor(lat), math.floor(lon)
    ns, ew = f"{'N' if la >= 0 else 'S'}{abs(la):02d}", f"{'E' if lo >= 0 else 'W'}{abs(lo):03d}"
    if src == "fab":
        return _cache_dir(src) / f"{ns}{ew}_FABDEM_V1-0.tif"
    if src == "aw":
        return _cache_dir(src) / f"ALPSMLC30_{'N' if la >= 0 else 'S'}{abs(la):03d}{ew}_DSM.tif"
    return _cache_dir(src) / f"NASADEM_HGT_{ns.lower()}{ew.lower()}.tif"


def sample_point(column: str, lat: float, lon: float) -> float | None:
    """Bilinear height (m) of one extra map at lat/lon, or None."""
    src = COLUMNS.get(column)
    if src is None:
        return None
    p = _tile_file(src, lat, lon)
    if not p.exists():
        return None
    try:
        import rasterio
        from rasterio.windows import Window
        with rasterio.open(p) as r:
            t, nod, H, W = r.transform, r.nodata, r.height, r.width
            c = (lon - t.c) / t.a - 0.5
            rr = (lat - t.f) / t.e - 0.5
            c0, r0 = math.floor(c), math.floor(rr)
            if not (0 <= c0 and c0 + 1 < W and 0 <= r0 and r0 + 1 < H):
                return None
            a = r.read(1, window=Window(c0, r0, 2, 2)).astype("float64")
        a[(a < -500) | (a > 9000)] = np.nan
        if nod is not None:
            a[a == nod] = np.nan
        fc, fr = c - c0, rr - r0
        w = np.array([[(1 - fr) * (1 - fc), (1 - fr) * fc], [fr * (1 - fc), fr * fc]])
        ok = np.isfinite(a)
        if not ok.any():
            return None
        return float((a[ok] * w[ok]).sum() / w[ok].sum())          # a void neighbour just drops out of the weighted mean
    except Exception:  # noqa: BLE001  (a bad tile must not break a map click)
        return None
