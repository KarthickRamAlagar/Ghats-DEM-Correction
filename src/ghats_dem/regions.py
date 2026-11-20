"""Region geometry: corridors, 1-degree tiles, and which region a point belongs to."""
from __future__ import annotations

import json
import math
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import LineString, MultiLineString, box
from shapely.ops import unary_union

from ghats_dem.config import PROJECT_ROOT, grid_cfg, load_regions_cfg
from ghats_dem.geo import tile_id


@dataclass
class Region:
    key: str
    name: str
    buffer_deg: float
    n_strips: int
    lines: list[LineString]
    polygon: "shapely.Polygon"
    centerline: MultiLineString | None = field(repr=False, default=None)   # None for a region defined by a boundary polygon

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        return self.polygon.bounds  # (west, south, east, north)

    @property
    def lat_range(self) -> tuple[float, float]:
        b = self.bounds
        return b[1], b[3]


def _plain(text: str) -> str:
    """'Tamil Nādu' -> 'tamil nadu': geoBoundaries spells names with accents."""
    return "".join(c for c in unicodedata.normalize("NFKD", str(text)) if not unicodedata.combining(c)).strip().lower()


@lru_cache(maxsize=8)
def _boundary_polygon(path: str, prop: str, value: str, fallback_box: tuple, simplify_deg: float):
    p = Path(path)
    if not p.exists():
        import logging
        logging.getLogger("regions").warning(f"boundary file {p} not found: using the rough box {fallback_box} instead (check config/regions.yaml)")
        return box(*fallback_box)
    feats = [f for f in json.loads(p.read_text(encoding="utf-8"))["features"] if _plain(f["properties"].get(prop, "")) == _plain(value)]
    if not feats:
        raise ValueError(f"no feature with {prop} = {value!r} in {p}")
    geom = unary_union([shapely.geometry.shape(f["geometry"]) for f in feats])
    geom = unary_union([g for g in getattr(geom, "geoms", [geom]) if g.geom_type in ("Polygon", "MultiPolygon")])
    return geom


def build_regions(cfg: dict | None = None) -> dict[str, Region]:
    """Regions from config/regions.yaml. A region is either crest-line corridors (centerlines + buffer) or a boundary polygon."""
    cfg = cfg or load_regions_cfg()
    out: dict[str, Region] = {}
    for key, r in cfg["regions"].items():
        buf = float(r["buffer_deg"])
        if "boundary" in r:
            b = r["boundary"]
            geom = _boundary_polygon(str(PROJECT_ROOT / b["geojson"]), b["property"], b["value"], tuple(b["fallback_box"]), float(b.get("simplify_deg", 0)))
            poly = geom.buffer(buf)
            if float(b.get("simplify_deg", 0)) > 0:
                poly = poly.simplify(float(b["simplify_deg"]))
            out[key] = Region(key, r.get("name", key), buf, int(r.get("strips", 5)), [], poly, None)
            continue
        lines = [LineString([tuple(p) for p in cl["points"]]) for cl in r["centerlines"]]
        poly = unary_union([ln.buffer(buf) for ln in lines])
        out[key] = Region(key, r.get("name", key), buf, int(r.get("strips", 5)), lines, poly, MultiLineString(lines))
    return out


def tiles_for_polygon(poly, tile_deg: float = 1.0) -> list[str]:
    """Ids of every tile whose square touches the polygon."""
    minx, miny, maxx, maxy = poly.bounds
    out = []
    for lon0 in range(math.floor(minx), math.ceil(maxx)):
        for lat0 in range(math.floor(miny), math.ceil(maxy)):
            if poly.intersects(box(lon0, lat0, lon0 + tile_deg, lat0 + tile_deg)):
                out.append(tile_id(lon0, lat0))
    return out


def tiles_by_region(regions: dict[str, Region] | None = None) -> dict[str, list[str]]:
    regions = regions or build_regions()
    td = float(grid_cfg()["tile_deg"])
    return {k: tiles_for_polygon(r.polygon, td) for k, r in regions.items()}


def all_tiles(regions: dict[str, Region] | None = None) -> list[str]:
    """Union of every region's tiles (the Nilgiri junction tiles belong to both, but are processed once)."""
    seen: dict[str, None] = {}
    for tiles in tiles_by_region(regions).values():
        for t in tiles:
            seen[t] = None
    return sorted(seen)


def union_polygon(regions: dict[str, Region] | None = None):
    regions = regions or build_regions()
    return unary_union([r.polygon for r in regions.values()])


def assign_region(lon, lat, regions: dict[str, Region] | None = None) -> np.ndarray:
    """Region key per point; '' if outside both corridors. Points inside BOTH corridors go to the nearer crest line."""
    regions = regions or build_regions()
    lon = np.asarray(lon, dtype=float)
    lat = np.asarray(lat, dtype=float)
    keys = list(regions)
    if len(keys) == 1:                                   # one region: inside or not, no distance needed (fast)
        out = np.full(lon.size, "", dtype=object)
        out[shapely.contains_xy(regions[keys[0]].polygon, lon, lat)] = keys[0]
        return out
    inside = np.zeros((len(keys), lon.size), dtype=bool)
    dist = np.full((len(keys), lon.size), np.inf)
    pts = shapely.points(lon, lat)
    for i, k in enumerate(keys):
        inside[i] = shapely.contains_xy(regions[k].polygon, lon, lat)
        dist[i] = np.where(inside[i], shapely.distance(regions[k].centerline, pts) if regions[k].centerline is not None else 0.0, np.inf)
    best = np.argmin(dist, axis=0)
    out = np.array([keys[b] for b in best], dtype=object)
    out[~inside.any(axis=0)] = ""
    return out


def points_in_polygon(lon, lat, poly) -> np.ndarray:
    return shapely.contains_xy(poly, np.asarray(lon, dtype=float), np.asarray(lat, dtype=float))
