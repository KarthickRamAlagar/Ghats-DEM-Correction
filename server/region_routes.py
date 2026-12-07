"""Study region: the Tamil Nadu boundary and where the ICESat-2 reference points are (so maps show the whole state, not one box)."""
from __future__ import annotations

import json
import math

import numpy as np
from fastapi import APIRouter

from paths import DATA_FINAL, GOLDEN, ROOT

router = APIRouter(prefix="/api/region", tags=["region"])
_cache: dict = {}


def _boundary():
    if "b" not in _cache:
        from ghats_dem.sdg import geo
        g, src = geo.load_boundary(ROOT)
        _cache["b"] = (json.loads(json.dumps(g.simplify(0.003, preserve_topology=True).__geo_interface__)), src, list(g.bounds))
    return _cache["b"]


def _density():
    """Reference-point counts on a 0.1 degree grid, from the golden dataset. Cached on disk (export/density_grid.json)."""
    cp = DATA_FINAL / "export" / "density_grid.json"
    if cp.exists() and (not GOLDEN.exists() or cp.stat().st_mtime >= GOLDEN.stat().st_mtime):
        return json.loads(cp.read_text(encoding="utf-8"))
    if not GOLDEN.exists():
        return None
    import pyarrow.parquet as pq
    t = pq.read_table(GOLDEN, columns=["latitude", "longitude"]).to_pandas()
    step = 0.1
    iy, ix = np.floor(t["latitude"].to_numpy() / step).astype(int), np.floor(t["longitude"].to_numpy() / step).astype(int)
    key, cnt = np.unique(iy.astype(np.int64) * 10000 + ix, return_counts=True)
    cells = [[round((k // 10000 + 0.5) * step, 3), round((k % 10000 + 0.5) * step, 3), int(c)] for k, c in zip(key, cnt)]
    out = {"step_deg": step, "n_points": int(len(t)), "cells": cells}
    cp.parent.mkdir(parents=True, exist_ok=True)
    cp.write_text(json.dumps(out), encoding="utf-8")
    return out


def _focus_boxes() -> dict:
    try:
        import yaml
        cfg = yaml.safe_load((ROOT / "config" / "external.yaml").read_text(encoding="utf-8"))
        return {k: list(map(float, v)) for k, v in (cfg.get("gfm", {}).get("focus_boxes") or {}).items()}
    except Exception:
        return {}


@router.get("/tamil-nadu")
def tamil_nadu():
    geom, src, b = _boundary()
    return {"name": "Tamil Nadu", "bbox": {"west": b[0], "south": b[1], "east": b[2], "north": b[3]}, "boundary": {"type": "Feature", "properties": {"name": "Tamil Nadu"}, "geometry": geom},
            "boundary_source": src, "reference_points": _density(), "focus_boxes": _focus_boxes()}


_COLS = ["latitude", "longitude", "raw_z", "elevation_ref", "elevation_error_signed", "cop_z", "slope_deg", "band_B02", "band_B03", "band_B04", "band_B08", "ndvi", "wc_class", "source_year"]
_nn: dict = {}


def _tree():
    if not GOLDEN.exists():
        return None
    m = GOLDEN.stat().st_mtime
    if _nn.get("m") != m:
        import pyarrow.parquet as pq
        from scipy.spatial import cKDTree
        names = pq.ParquetFile(GOLDEN).schema_arrow.names
        t = pq.read_table(GOLDEN, columns=[c for c in _COLS if c in names]).to_pandas()
        if "is_gross_outlier" in names:
            keep = ~pq.read_table(GOLDEN, columns=["is_gross_outlier"]).to_pandas()["is_gross_outlier"].to_numpy()
            t = t[keep].reset_index(drop=True)
        k = math.cos(math.radians(11.0))
        _nn.update({"m": m, "df": t, "k": k, "tree": cKDTree(np.c_[t["latitude"].to_numpy(), t["longitude"].to_numpy() * k])})
    return _nn


@router.get("/nearest")
def nearest(lat: float, lon: float):
    """The nearest ICESat-2 reference point in the golden dataset to a clicked place (real values, with the distance). Replaces any illustrative reading."""
    from fastapi import HTTPException
    n = _tree()
    if n is None:
        raise HTTPException(status_code=404, detail="Golden dataset not found: data/final/golden_dataset.parquet")
    d, i = n["tree"].query([lat, lon * n["k"]])
    r = n["df"].iloc[int(i)]
    km = float(d) * 111.2
    f = lambda c, nd=2: (None if c not in r or r[c] != r[c] else round(float(r[c]), nd))
    return {"distance_km": round(km, 2), "latitude": f("latitude", 5), "longitude": f("longitude", 5), "raw_z": f("raw_z"), "elevation_ref": f("elevation_ref"), "error_m": f("elevation_error_signed"),
            "cop_z": f("cop_z"), "slope_deg": f("slope_deg"), "ndvi": f("ndvi", 3), "land_cover_class": f("wc_class", 0), "year": f("source_year", 0),
            "bands": {"Blue": f("band_B02", 4), "Green": f("band_B03", 4), "Red": f("band_B04", 4), "NIR": f("band_B08", 4)},
            "note": "Heights in the golden table are measured from the ellipsoid (about 93 m below mean sea level in Tamil Nadu): compare them with each other, not with a map height."}
