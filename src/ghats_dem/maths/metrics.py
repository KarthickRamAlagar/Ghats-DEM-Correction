"""Accuracy metrics for a correction.  truth = elevation_error_signed (ref - raw_z); pred = predicted error.
After correction the remaining error is  r = truth - pred  (the raw DEM has pred = 0, so its r is the raw error)."""
from __future__ import annotations

import numpy as np

Z90 = 1.6449
Z95 = 1.96


def nmad(r) -> float:
    r = np.asarray(r, float)
    return float(1.4826 * np.median(np.abs(r - np.median(r))))


def summarise(truth, pred) -> dict:
    t, p = np.asarray(truth, float), np.asarray(pred, float)
    ok = np.isfinite(t) & np.isfinite(p)
    t, p = t[ok], p[ok]
    r = t - p
    a = np.abs(r)
    rmse = float(np.sqrt(np.mean(r**2)))
    rmse0 = float(np.sqrt(np.mean(t**2)))
    sst = float(((t - t.mean()) ** 2).sum())
    return {"n": int(len(t)), "rmse": rmse, "mae": float(a.mean()), "median_ae": float(np.median(a)), "nmad": nmad(r), "bias": float(r.mean()),
            "le90": float(np.quantile(a, 0.90)), "le95": float(np.quantile(a, 0.95)), "le90_gauss": Z90 * rmse, "le95_gauss": Z95 * rmse,
            "rmse_raw": rmse0, "rmse_reduction_pct": 100.0 * (1.0 - rmse / rmse0) if rmse0 > 0 else float("nan"),
            "r2": float(1.0 - (r**2).sum() / sst) if sst > 0 else float("nan")}


def interval_coverage(truth, pred, half_width) -> dict:
    r = np.abs(np.asarray(truth, float) - np.asarray(pred, float))
    h = np.asarray(half_width, float)
    ok = np.isfinite(r) & np.isfinite(h)
    return {"coverage": float((r[ok] <= h[ok]).mean()), "mean_half_width": float(h[ok].mean()), "n": int(ok.sum())}


def morans_i(xy, values, k: int = 8) -> dict:
    """Moran's I of residuals on a k-nearest-neighbour graph (row-standardised); z from the normal approximation under randomisation."""
    from scipy.spatial import cKDTree
    v = np.asarray(values, float)
    ok = np.isfinite(v)
    xy, v = np.asarray(xy)[ok], v[ok]
    n = len(v)
    if n < k + 2:
        return {"I": float("nan"), "z": float("nan"), "n": n}
    _, idx = cKDTree(xy).query(xy, k=k + 1)
    idx = idx[:, 1:]
    z = v - v.mean()
    den = (z**2).sum()
    I = float((z * z[idx].mean(1)).sum() / den) if den > 0 else float("nan")
    # W is row-standardised so S0 = n; variance by the standard approximation  Var(I) ~ 1/(n-1) * (1 + 1/k) / 2 (rough but fine for ranking before/after)
    var = (1.0 / (n - 1)) * (1.0 / k + 0.5 / k) + 1e-12
    return {"I": I, "z": float((I + 1.0 / (n - 1)) / np.sqrt(var)), "n": n}
