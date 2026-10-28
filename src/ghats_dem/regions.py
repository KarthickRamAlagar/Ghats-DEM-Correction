"""Region geometry: corridors, 1-degree tiles, and which region a point belongs to."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import shapely
from shapely.geometry import LineString, MultiLineString, box
from shapely.ops import unary_union

from ghats_dem.config import grid_cfg, load_regions_cfg
from ghats_dem.geo import tile_id


@dataclass
class Region:
    key: str
    name: str
    buffer_deg: float
    n_strips: int
    lines: list[LineString]
    polygon: "shapely.Polygon"
    centerline: MultiLineString = field(repr=False, default=None)

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        return self.polygon.bounds  # (west, south, east, north)

    @property
    def lat_range(self) -> tuple[float, float]:
        b = self.bounds
        return b[1], b[3]


def build_regions(cfg: dict | None = None) -> dict[str, Region]:
    cfg = cfg or load_regions_cfg()
    out: dict[str, Region] = {}
    for key, r in cfg["regions"].items():
        lines = [LineString([tuple(p) for p in cl["points"]]) for cl in r["centerlines"]]
        poly = unary_union([ln.buffer(float(r["buffer_deg"])) for ln in lines])
        out[key] = Region(key, r.get("name", key), float(r["buffer_deg"]), int(r.get("strips", 5)), lines, poly, MultiLineString(lines))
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
    inside = np.zeros((len(keys), lon.size), dtype=bool)
    dist = np.full((len(keys), lon.size), np.inf)
    pts = shapely.points(lon, lat)
    for i, k in enumerate(keys):
        inside[i] = shapely.contains_xy(regions[k].polygon, lon, lat)
        dist[i] = np.where(inside[i], shapely.distance(regions[k].centerline, pts), np.inf)
    best = np.argmin(dist, axis=0)
    out = np.array([keys[b] for b in best], dtype=object)
    out[~inside.any(axis=0)] = ""
    return out


def points_in_polygon(lon, lat, poly) -> np.ndarray:
    return shapely.contains_xy(poly, np.asarray(lon, dtype=float), np.asarray(lat, dtype=float))
