"""Tamil Nadu districts from geoBoundaries ADM2, plus small helpers shared by the preparation scripts."""
from __future__ import annotations

import json
import math
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import shape

from ghats_dem import config


@dataclass
class District:
    id: str
    name: str
    geom: object

    @property
    def bounds(self):
        return self.geom.bounds


def norm_name(text) -> str:
    """'Kancheepuram' / 'KANCHIPURAM ' -> lower-case letters only, accents removed."""
    t = "".join(c for c in unicodedata.normalize("NFKD", str(text)) if not unicodedata.combining(c))
    return re.sub(r"[^a-z]", "", t.lower())


def find_boundary_file(level: str, folder: Path | None = None) -> Path:
    folder = folder or config.external_dir("boundaries", "geoboundaries")
    hits = [p for p in sorted(folder.glob("*.geojson")) if level.upper() in p.name.upper()]
    if not hits:
        raise FileNotFoundError(f"no {level} geojson in {folder} (found: {[p.name for p in folder.glob('*')]})")
    return hits[0]


UNION_TERRITORIES = ("Puducherry", "Karaikal", "Mahe", "Yanam")        # enclaves inside or beside Tamil Nadu that are not part of the state


def load_districts(state_polygon=None, adm2_path: Path | None = None, min_share: float = 0.5, exclude=UNION_TERRITORIES) -> list[District]:
    """ADM2 features that lie (at least `min_share` of their area) inside the state polygon, without the Union Territory enclaves."""
    if state_polygon is None:
        from ghats_dem.regions import build_regions, union_polygon
        state_polygon = union_polygon(build_regions())
    path = adm2_path or find_boundary_file("ADM2")
    feats = json.loads(Path(path).read_text(encoding="utf-8"))["features"]
    out = []
    for f in feats:
        g = shape(f["geometry"])
        if g.is_empty or not g.intersects(state_polygon) or norm_name(f["properties"].get("shapeName", "")) in {norm_name(e) for e in exclude}:
            continue
        share = g.intersection(state_polygon).area / g.area if g.area > 0 else 0
        if share >= min_share:
            p = f["properties"]
            out.append(District(str(p.get("shapeID", p.get("shapeName"))), str(p.get("shapeName", p.get("shapeID"))), g))
    return sorted(out, key=lambda d: d.name)


def assign_points(districts: list[District], x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Index of the district containing each point (-1 = none)."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    idx = np.full(len(x), -1, dtype=np.int32)
    for i, d in enumerate(districts):
        w, s, e, n = d.bounds
        cand = np.where((idx < 0) & (x >= w) & (x <= e) & (y >= s) & (y <= n))[0]
        if len(cand):
            inside = shapely.contains_xy(d.geom, x[cand], y[cand])
            idx[cand[inside]] = i
    return idx


def pixel_area_km2(lat, dx_deg: float, dy_deg: float):
    """Area of a lat/lon pixel in km2 (spherical, good to well under 1 percent here)."""
    lat = np.asarray(lat, float)
    return (dx_deg * 111.32 * np.cos(np.radians(lat))) * (dy_deg * 110.57)


def match_names(names, districts: list[District], cutoff: float = 0.8) -> dict:
    """Map each name in `names` to a district name (exact on letters, else fuzzy); unmatched -> None."""
    import difflib
    keys = {norm_name(d.name): d.name for d in districts}
    out = {}
    for n in dict.fromkeys(names):
        k = norm_name(n)
        if k in keys:
            out[n] = keys[k]
            continue
        close = difflib.get_close_matches(k, list(keys), n=1, cutoff=cutoff)
        out[n] = keys[close[0]] if close else None
    return out


def pick(columns, *candidates):
    """First column whose lower-case name equals or contains one of the candidates (in order)."""
    low = {c: str(c).strip().lower() for c in columns}
    for cand in candidates:
        for c, l in low.items():
            if l == cand:
                return c
    for cand in candidates:
        for c, l in low.items():
            if cand in l:
                return c
    return None
