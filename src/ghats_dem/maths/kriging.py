"""Spatial statistics: empirical semivariogram, weighted-least-squares model fit (Levenberg-Marquardt), ordinary kriging with a local neighbourhood.

Coordinates are kilometres (equal-area projection), so ranges are in km. Variogram models: spherical, exponential, gaussian, each with
nugget c0, partial sill c1 and range a.  The WLS fit minimises sum_k N_k (g_k - gamma(h_k))^2 / gamma(h_k)^2 (Cressie 1985).
"""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.distance import pdist

from ghats_dem.maths.lm import levenberg_marquardt


def gamma_model(h, kind: str, c0: float, c1: float, a: float):
    h = np.asarray(h, float)
    a = max(a, 1e-9)
    if kind == "spherical":
        g = np.where(h < a, c0 + c1 * (1.5 * h / a - 0.5 * (h / a) ** 3), c0 + c1)
    elif kind == "exponential":
        g = c0 + c1 * (1 - np.exp(-3 * h / a))
    elif kind == "gaussian":
        g = c0 + c1 * (1 - np.exp(-3 * (h / a) ** 2))
    else:
        raise ValueError(kind)
    return np.where(h <= 0, 0.0, g)


def empirical_variogram(xy: np.ndarray, r: np.ndarray, max_lag_km: float, n_bins: int = 20, max_points: int = 4000, seed: int = 0) -> dict:
    rng = np.random.default_rng(seed)
    if len(xy) > max_points:
        idx = rng.choice(len(xy), max_points, replace=False)
        xy, r = xy[idx], r[idx]
    h = pdist(xy)
    d2 = pdist(r[:, None], metric="sqeuclidean")
    edges = np.linspace(0, max_lag_km, n_bins + 1)
    which = np.digitize(h, edges) - 1
    ok = (which >= 0) & (which < n_bins)
    cnt = np.bincount(which[ok], minlength=n_bins)
    sg = np.bincount(which[ok], weights=d2[ok], minlength=n_bins)
    hs = np.bincount(which[ok], weights=h[ok], minlength=n_bins)
    good = cnt >= 10
    return {"h": hs[good] / cnt[good], "gamma": 0.5 * sg[good] / cnt[good], "n": cnt[good], "max_lag_km": max_lag_km}


def fit_variogram(emp: dict, kinds=("spherical", "exponential", "gaussian")) -> dict:
    """Fit every model type by weighted LM; return the one with the smallest weighted misfit (all fits are kept under 'all')."""
    h, g, n = emp["h"], emp["gamma"], emp["n"]
    vmax = max(float(g.max()), 1e-12)
    best, allfits = None, {}
    for kind in kinds:
        def fun(p, kind=kind):
            m = np.maximum(gamma_model(h, kind, *p), 1e-12)
            return np.sqrt(n) * (g - m) / m

        def jac(p, kind=kind):
            J = np.empty((len(h), 3))
            for j in range(3):
                dp = np.zeros(3)
                dp[j] = 1e-6 * max(abs(p[j]), 1e-3)
                J[:, j] = (fun(p + dp) - fun(p - dp)) / (2 * dp[j])
            return J

        x0 = np.array([0.1 * vmax, 0.9 * vmax, emp["max_lag_km"] / 3])
        res = levenberg_marquardt(fun, jac, x0, bounds=([0, 1e-9 * vmax, 1e-3], [vmax * 2, vmax * 4, emp["max_lag_km"] * 3]), max_iter=100)
        fit = {"kind": kind, "nugget": float(res.x[0]), "psill": float(res.x[1]), "range_km": float(res.x[2]), "misfit": float(2 * res.cost),
               "iterations": res.n_iter, "converged": res.converged}
        allfits[kind] = fit
        if best is None or fit["misfit"] < best["misfit"]:
            best = fit
    return {**best, "all": allfits}


def ordinary_kriging(xy_train: np.ndarray, r_train: np.ndarray, xy_new: np.ndarray, vg: dict, k: int = 24, max_dist_km: float | None = None,
                     batch: int = 5000) -> tuple[np.ndarray, np.ndarray]:
    """Ordinary kriging from the k nearest training points. Returns (prediction, kriging variance). Points with no neighbour get (mean, sill)."""
    tree = cKDTree(xy_train)
    k = min(k, len(xy_train))
    pred = np.full(len(xy_new), float(r_train.mean()))
    var = np.full(len(xy_new), vg["nugget"] + vg["psill"])
    kind, c0, c1, a = vg["kind"], vg["nugget"], vg["psill"], vg["range_km"]
    for s in range(0, len(xy_new), batch):
        q = xy_new[s:s + batch]
        d, idx = tree.query(q, k=k)
        d, idx = d.reshape(len(q), -1), idx.reshape(len(q), -1)
        P = xy_train[idx]                                              # (B, k, 2)
        D = np.linalg.norm(P[:, :, None, :] - P[:, None, :, :], axis=3)
        # the nugget is a discontinuity at h = 0+ only: gamma(0) = 0 on the diagonal, c0 + ... off the diagonal
        Gm = gamma_model(D, kind, c0, c1, a)
        B, kk = idx.shape
        A = np.zeros((B, kk + 1, kk + 1))
        A[:, :kk, :kk] = Gm
        A[:, :kk, kk] = A[:, kk, :kk] = 1.0
        rhs = np.ones((B, kk + 1))
        rhs[:, :kk] = gamma_model(d, kind, c0, c1, a)
        A[:, np.arange(kk), np.arange(kk)] += 1e-9 * (c0 + c1)          # keeps near-duplicate points from making the system singular
        sol = np.linalg.solve(A, rhs[:, :, None])[:, :, 0]
        wts, mu = sol[:, :kk], sol[:, kk]
        pr = (wts * r_train[idx]).sum(1)
        v = (wts * rhs[:, :kk]).sum(1) + mu
        far = np.zeros(B, bool) if max_dist_km is None else d[:, 0] > max_dist_km
        pred[s:s + B] = np.where(far, r_train.mean(), pr)
        var[s:s + B] = np.where(far, c0 + c1, np.maximum(v, 0.0))
    return pred, var
