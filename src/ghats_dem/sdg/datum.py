"""Height datum bridge: the golden table heights (CartoDEM raw_z and ICESat-2 elevation_ref) sit about 93 m below Copernicus GLO-30 heights.

Over open water Copernicus reads 0 m while raw_z reads about -99 m, so the golden heights are measured from the WGS84 ellipsoid, not from mean sea level.
For thresholds such as "land below 5 m above sea level" the heights must be converted:  H_msl = h + N(lat, lon),  N = cop_z - raw_z (the geoid offset).

N is fitted as a smooth quadratic surface in latitude and longitude by Huber-reweighted least squares. The EGM2008 grid would be the exact source;
scripts/check_datum.py compares this fit with it when the PROJ grid is available.
"""
from __future__ import annotations

import numpy as np


def _design(lat, lon):
    x = (np.asarray(lon, float) - 78.3) / 2.1
    y = (np.asarray(lat, float) - 10.8) / 2.8
    return np.c_[np.ones_like(x), x, y, x * y, x * x, y * y]


def fit_offset(lat, lon, cop_z, raw_z, iters: int = 6) -> dict:
    ok = np.isfinite(lat) & np.isfinite(lon) & np.isfinite(cop_z) & np.isfinite(raw_z)
    A, t = _design(lat[ok], lon[ok]), (cop_z - raw_z)[ok]
    w = np.ones(len(t))
    for _ in range(iters):
        sw = np.sqrt(w)
        c, *_ = np.linalg.lstsq(A * sw[:, None], t * sw, rcond=None)
        r = t - A @ c
        s = max(1.4826 * np.median(np.abs(r - np.median(r))), 1e-6)
        k = 1.345 * s
        w = np.where(np.abs(r) <= k, 1.0, k / np.abs(r))
    r = t - A @ c
    return {"coef": [float(v) for v in c], "n": int(ok.sum()), "mean_offset_m": float(t.mean()), "resid_mad_m": float(1.4826 * np.median(np.abs(r - np.median(r)))),
            "corr_with_latitude": float(np.corrcoef(lat[ok], t)[0, 1]), "form": "quadratic in (lon-78.3)/2.1 and (lat-10.8)/2.8"}


def offset(lat, lon, fit: dict) -> np.ndarray:
    return _design(lat, lon) @ np.asarray(fit["coef"])
