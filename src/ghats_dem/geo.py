"""Geodesy and terrain mathematics (plain NumPy / SciPy, no ML).

Why latitude-aware cell sizes: on a degree grid one pixel is ~30.9 m north-south everywhere, but its
east-west width shrinks with cos(latitude): ~30.6 m at 8 N and ~28.6 m at 22 N. A constant 30 m (as in
the plains project) would bias slope by several percent across a 14-degree-long corridor.

Conventions
-----------
* Rasters are north-up: row 0 is the northern edge, rows increase southward.
* gx = dz/dx (positive towards EAST), gy = dz/dy (positive towards NORTH), both in metres per metre.
* slope = arctan(hypot(gx, gy)); aspect = compass direction of steepest DESCENT, degrees clockwise from north.
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage

EARTH_RADIUS_KM = 6371.0088


def meters_per_degree(lat_deg):
    """(metres per degree of longitude, metres per degree of latitude) on the WGS84 ellipsoid."""
    lat = np.radians(np.asarray(lat_deg, dtype=np.float64))
    m_lat = 111132.92 - 559.82 * np.cos(2 * lat) + 1.175 * np.cos(4 * lat) - 0.0023 * np.cos(6 * lat)
    m_lon = 111412.84 * np.cos(lat) - 93.5 * np.cos(3 * lat) + 0.118 * np.cos(5 * lat)
    return m_lon, m_lat


def cell_size_m(lat_deg, pixel_deg: float):
    """(dx, dy) in metres of one pixel centred at lat_deg."""
    m_lon, m_lat = meters_per_degree(lat_deg)
    return pixel_deg * m_lon, pixel_deg * m_lat


def row_latitudes(north_edge: float, n_rows: int, pixel_deg: float) -> np.ndarray:
    """Latitude of every pixel-row centre for a north-up raster whose top edge is north_edge."""
    return north_edge - (np.arange(n_rows) + 0.5) * pixel_deg


def haversine_km(lon1, lat1, lon2, lat2):
    lon1, lat1, lon2, lat2 = map(np.radians, (lon1, lat1, lon2, lat2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(a))


def sinusoidal_km(lon, lat, lon0: float = 80.0):
    """Equal-area sinusoidal projection (km), central meridian lon0. Used for blocks and buffers (distances in km)."""
    lon_r = np.radians(np.asarray(lon, dtype=np.float64) - lon0)
    lat_r = np.radians(np.asarray(lat, dtype=np.float64))
    return EARTH_RADIUS_KM * lon_r * np.cos(lat_r), EARTH_RADIUS_KM * lat_r


# ----------------------------------------------------------------------------- terrain derivatives
def _pad(z: np.ndarray) -> np.ndarray:
    return np.pad(z, 1, mode="edge")


def _neighbours(z: np.ndarray):
    """The eight neighbours of every pixel (edge replicated): a b c / d . f / g h i."""
    p = _pad(z)
    a, b, c = p[:-2, :-2], p[:-2, 1:-1], p[:-2, 2:]
    d, f = p[1:-1, :-2], p[1:-1, 2:]
    g, h, i = p[2:, :-2], p[2:, 1:-1], p[2:, 2:]
    return a, b, c, d, f, g, h, i


def horn_gradients(z: np.ndarray, dx, dy):
    """Horn (1981) 3x3 gradients. dx may be a scalar or a (rows,1) array of E-W cell widths in metres."""
    a, b, c, d, f, g, h, i = _neighbours(z)
    gx = ((c + 2 * f + i) - (a + 2 * d + g)) / (8.0 * dx)
    gy = ((a + 2 * b + c) - (g + 2 * h + i)) / (8.0 * dy)  # north positive: top row minus bottom row
    return gx, gy


def slope_aspect(gx: np.ndarray, gy: np.ndarray):
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    aspect = (np.degrees(np.arctan2(-gx, -gy)) + 360.0) % 360.0
    flat = np.hypot(gx, gy) < 1e-9
    aspect = np.where(flat, np.nan, aspect)
    return slope, aspect


def zevenbergen_thorne_curvature(z: np.ndarray, dx, dy):
    """Profile and plan curvature (1/m), Zevenbergen & Thorne (1987)."""
    z1, z2, z3, z4, z6, z7, z8, z9 = _neighbours(z)
    z5 = z
    D = ((z4 + z6) / 2 - z5) / dx**2
    E = ((z2 + z8) / 2 - z5) / dy**2
    F = (-z1 + z3 + z7 - z9) / (4 * dx * dy)
    G = (z6 - z4) / (2 * dx)
    H = (z2 - z8) / (2 * dy)
    den = G**2 + H**2
    safe = np.where(den < 1e-12, np.nan, den)
    profile = -2 * (D * G**2 + E * H**2 + F * G * H) / safe
    plan = 2 * (D * H**2 + E * G**2 - F * G * H) / safe
    return np.nan_to_num(profile, nan=0.0), np.nan_to_num(plan, nan=0.0)


def riley_tri(z: np.ndarray) -> np.ndarray:
    """Terrain Ruggedness Index, Riley et al. (1999): sqrt of the sum of squared differences to the 8 neighbours (metres)."""
    acc = np.zeros_like(z, dtype=np.float64)
    for nb in _neighbours(z):
        acc += (nb - z) ** 2
    return np.sqrt(acc)


def nan_mean_filter(z: np.ndarray, size: int, min_valid_frac: float = 0.5) -> np.ndarray:
    """Moving-window mean that ignores NaN (needed at coastlines and data gaps)."""
    valid = np.isfinite(z)
    s = ndimage.uniform_filter(np.where(valid, z, 0.0), size=size, mode="nearest")
    n = ndimage.uniform_filter(valid.astype(np.float64), size=size, mode="nearest")
    out = np.where(n >= min_valid_frac, s / np.where(n == 0, 1, n), np.nan)
    return out


def nan_std_filter(z: np.ndarray, size: int, min_valid_frac: float = 0.5) -> np.ndarray:
    m = nan_mean_filter(z, size, min_valid_frac)
    m2 = nan_mean_filter(z * z, size, min_valid_frac)
    return np.sqrt(np.clip(m2 - m * m, 0.0, None))


def local_relief(z: np.ndarray, size: int) -> np.ndarray:
    """max - min inside the window (metres)."""
    zf = np.where(np.isfinite(z), z, np.nan)
    hi = ndimage.maximum_filter(np.where(np.isfinite(zf), zf, -np.inf), size=size, mode="nearest")
    lo = ndimage.minimum_filter(np.where(np.isfinite(zf), zf, np.inf), size=size, mode="nearest")
    out = hi - lo
    return np.where(np.isfinite(out), out, np.nan)


# ----------------------------------------------------------------------------- tile ids
def tile_id(lon0: int, lat0: int) -> str:
    """Tile named by its south-west corner, e.g. N11E076 covers 76-77 E, 11-12 N."""
    return f"N{int(lat0):02d}E{int(lon0):03d}"


def parse_tile_id(tid: str) -> tuple[int, int]:
    """Returns (lon0, lat0)."""
    if len(tid) != 7 or tid[0] != "N" or tid[3] != "E":
        raise ValueError(f"bad tile id: {tid!r} (expected like N11E076)")
    return int(tid[4:]), int(tid[1:3])


def points_tile_ids(lon, lat) -> np.ndarray:
    lon0 = np.floor(np.asarray(lon)).astype(int)
    lat0 = np.floor(np.asarray(lat)).astype(int)
    return np.array([tile_id(a, b) for a, b in zip(lon0, lat0)], dtype=object)
