"""Tamil Nadu boundary and district polygons.

Boundary: config/boundaries/tamil_nadu.geojson (built by the fetch step). District polygons: the geoBoundaries ADM2 India file under
data/external/boundaries, keeping the districts whose representative point lies inside the state. If no ADM2 file is found the state is cut into
0.5 degree zones, so every table still works and is labelled "zone" instead of "district".
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from shapely import contains_xy
from shapely.geometry import box, shape
from shapely.ops import unary_union

TN_BBOX = (76.2, 8.0, 80.4, 13.6)      # W, S, E, N


def _features(path: Path):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    return d["features"] if d.get("type") == "FeatureCollection" else [d]


def load_boundary(root: Path):
    """(shapely geometry, source text). Falls back to the bounding box."""
    p = Path(root) / "config" / "boundaries" / "tamil_nadu.geojson"
    if p.exists():
        try:
            g = unary_union([shape(f["geometry"]) for f in _features(p)])
            if not g.is_empty:
                return g, f"{p.name}"
        except Exception:
            pass
    return box(*TN_BBOX), "bounding box (config/boundaries/tamil_nadu.geojson not found)"


def _find_adm2(root: Path):
    base = Path(root) / "data" / "external" / "boundaries"
    if not base.exists():
        return None
    cands = [p for p in base.rglob("*.geojson") if "ADM2" in p.name.upper() and ("IND" in p.name.upper() or "INDIA" in p.name.upper())]
    cands += [p for p in base.rglob("*.geojson") if "ADM2" in p.name.upper() and p not in cands and "NPL" not in p.name.upper()]
    return sorted(cands, key=lambda p: p.stat().st_size, reverse=True)[0] if cands else None


def load_districts(root: Path, boundary=None):
    """list of dicts {name, geom, kind}. kind is 'district' or 'zone'."""
    boundary = boundary if boundary is not None else load_boundary(root)[0]
    f = _find_adm2(root)
    out = []
    if f is not None:
        for ft in _features(f):
            g = shape(ft["geometry"])
            if not g.is_valid:
                g = g.buffer(0)
            if boundary.buffer(0.02).contains(g.representative_point()):
                name = (ft.get("properties") or {}).get("shapeName") or (ft.get("properties") or {}).get("name") or f"district {len(out) + 1}"
                out.append({"name": str(name), "geom": g.intersection(boundary.buffer(0.05)) if not g.within(boundary.buffer(0.05)) else g, "kind": "district"})
    if len(out) >= 10:
        return out, str(f.name)
    out = []
    w, s, e, n = boundary.bounds
    step = 0.5
    for i, x in enumerate(np.arange(math.floor(w * 2) / 2, e, step)):
        for j, y in enumerate(np.arange(math.floor(s * 2) / 2, n, step)):
            cell = box(x, y, x + step, y + step).intersection(boundary)
            if not cell.is_empty and cell.area > 0.02:
                out.append({"name": f"Zone {y:.1f}N {x:.1f}E", "geom": cell, "kind": "zone"})
    return out, "0.5 degree zones (no ADM2 file found)"


def area_km2(g) -> float:
    c = g.centroid.y
    return float(g.area * 111.32 * math.cos(math.radians(c)) * 110.57)


def assign(lon: np.ndarray, lat: np.ndarray, districts) -> np.ndarray:
    """index of the district holding each point (-1 = none). Districts do not overlap, so the first hit wins."""
    idx = np.full(len(lon), -1, dtype=np.int32)
    for k, d in enumerate(districts):
        free = idx < 0
        if not free.any():
            break
        hit = contains_xy(d["geom"], lon[free], lat[free])
        sub = np.flatnonzero(free)
        idx[sub[hit]] = k
    return idx


def simplified_geojson(districts, tol: float = 0.004) -> dict:
    feats = []
    for k, d in enumerate(districts):
        g = d["geom"].simplify(tol, preserve_topology=True)
        feats.append({"type": "Feature", "properties": {"id": k, "name": d["name"], "kind": d["kind"], "area_km2": round(area_km2(d["geom"]), 1)}, "geometry": json.loads(json.dumps(g.__geo_interface__))})
    return {"type": "FeatureCollection", "features": feats}
