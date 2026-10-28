"""Pure statistics used by the EDA scripts (no file access, so every function is unit-tested).

Conventions: the target is elevation_error_signed = elevation_ref - raw_z (metres). LE90 = the 90th percentile of |error|
(empirical, no normality assumption). NMAD = 1.4826 * median(|e - median(e)|), robust to the outliers ICESat-2 always has.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import curve_fit
from scipy.spatial.distance import pdist


def target_summary(e) -> dict:
    e = np.asarray(e, dtype=float)
    e = e[np.isfinite(e)]
    if e.size == 0:
        return {"n": 0}
    med = float(np.median(e))
    return {
        "n": int(e.size), "mean": float(e.mean()), "median": med, "std": float(e.std(ddof=1)) if e.size > 1 else 0.0,
        "rmse": float(np.sqrt(np.mean(e**2))), "mae": float(np.mean(np.abs(e))),
        "nmad": float(1.4826 * np.median(np.abs(e - med))), "le90": float(np.quantile(np.abs(e), 0.9)),
        "p01": float(np.quantile(e, 0.01)), "p05": float(np.quantile(e, 0.05)), "p95": float(np.quantile(e, 0.95)), "p99": float(np.quantile(e, 0.99)),
        "skew": float(pd.Series(e).skew()) if e.size > 2 else 0.0, "kurtosis": float(pd.Series(e).kurt()) if e.size > 3 else 0.0,
    }


def histogram(x, bins: int = 50, clip: tuple[float, float] | None = None) -> dict:
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    if clip:
        x = np.clip(x, *clip)
    c, edges = np.histogram(x, bins=bins)
    return {"counts": c.tolist(), "edges": edges.tolist()}


def binned_error(df: pd.DataFrame, col: str, edges, target: str) -> list[dict]:
    """Error statistics inside bins of `col` (slope, canopy height, uncertainty, elevation ...)."""
    d = df[[col, target]].dropna()
    cut = pd.cut(d[col], bins=list(edges), include_lowest=True)
    out = []
    for iv, g in d.groupby(cut, observed=True):
        s = target_summary(g[target])
        out.append({"bin": f"{iv.left:g}-{iv.right:g}", "lo": float(iv.left), "hi": float(iv.right), **{k: s[k] for k in ("n", "median", "rmse", "nmad", "le90")}})
    return out


def correlations(df: pd.DataFrame, features: list[str], target: str) -> list[dict]:
    rows = []
    y = df[target]
    for f in features:
        d = pd.concat([df[f], y], axis=1).dropna()
        if len(d) < 10 or d[f].nunique() < 2:
            continue
        rows.append({"feature": f, "n": int(len(d)), "pearson": float(d[f].corr(d[target])), "spearman": float(d[f].corr(d[target], method="spearman"))})
    return sorted(rows, key=lambda r: -abs(r["spearman"]))


def _standardised_matrix(df: pd.DataFrame, features: list[str]) -> tuple[np.ndarray, list[str]]:
    d = df[features].dropna()
    keep = [f for f in features if d[f].std() > 0]
    x = d[keep].to_numpy(float)
    return (x - x.mean(0)) / x.std(0), keep


def vif(df: pd.DataFrame, features: list[str]) -> list[dict]:
    """Variance inflation factors = diagonal of the inverse correlation matrix (tiny ridge keeps exact duplicates finite)."""
    z, keep = _standardised_matrix(df, features)
    if len(keep) < 2:
        return []
    r = np.corrcoef(z, rowvar=False) + 1e-8 * np.eye(len(keep))
    v = np.diag(np.linalg.inv(r))
    return sorted(({"feature": f, "vif": float(x)} for f, x in zip(keep, v)), key=lambda r_: -r_["vif"])


def pca_svd(df: pd.DataFrame, features: list[str], n_keep: int = 10) -> dict:
    z, keep = _standardised_matrix(df, features)
    if len(keep) < 2:
        return {}
    _, s, vt = np.linalg.svd(z, full_matrices=False)
    ev = s**2 / (len(z) - 1)
    ratio = ev / ev.sum()
    k = min(n_keep, len(keep))
    return {"explained_ratio": ratio[:k].tolist(), "cumulative": np.cumsum(ratio)[:k].tolist(),
            "components_to_95pct": int(np.searchsorted(np.cumsum(ratio), 0.95) + 1),
            "loadings_pc1": dict(zip(keep, vt[0].tolist())), "condition_number": float(s[0] / s[-1]) if s[-1] > 0 else float("inf")}


def empirical_variogram(x_km, y_km, v, n_bins: int = 25, max_lag_km: float | None = None, subsample: int = 3000, seed: int = 42) -> dict:
    """Classical (Matheron) semivariogram gamma(h) = 0.5 * mean((v_i - v_j)^2) over pairs in each distance bin."""
    x, y, v = (np.asarray(a, float) for a in (x_km, y_km, v))
    ok = np.isfinite(x) & np.isfinite(y) & np.isfinite(v)
    x, y, v = x[ok], y[ok], v[ok]
    if len(v) > subsample:
        idx = np.random.default_rng(seed).choice(len(v), subsample, replace=False)
        x, y, v = x[idx], y[idx], v[idx]
    if len(v) < 20:
        return {"lags_km": [], "gamma": [], "counts": []}
    d = pdist(np.c_[x, y])
    g = 0.5 * pdist(v[:, None], "sqeuclidean")
    mx = max_lag_km or float(np.quantile(d, 0.5))
    edges = np.linspace(0, mx, n_bins + 1)
    which = np.digitize(d, edges) - 1
    lags, gam, cnt = [], [], []
    for b in range(n_bins):
        m = which == b
        if m.sum() >= 30:
            lags.append(float(d[m].mean())); gam.append(float(g[m].mean())); cnt.append(int(m.sum()))
    return {"lags_km": lags, "gamma": gam, "counts": cnt, "n_points_used": int(len(v)), "variance": float(v.var())}


def fit_exponential_variogram(lags, gamma, counts) -> dict:
    """gamma(h) = nugget + psill * (1 - exp(-h / a)); weighted least squares, weights = pairs / gamma^2 (Cressie 1985).
    The practical range is 3a: beyond it, points are effectively independent -> use it to size the CV buffer."""
    h, g, n = (np.asarray(a, float) for a in (lags, gamma, counts))
    if len(h) < 4:
        return {"ok": False}
    sigma = g / np.sqrt(np.maximum(n, 1))                        # curve_fit weights by 1/sigma: sigma_i = gamma_i / sqrt(N_i)
    f = lambda hh, nug, ps, a: nug + ps * (1 - np.exp(-hh / a))  # noqa: E731
    try:
        p, _ = curve_fit(f, h, g, p0=[g.min(), max(g.max() - g.min(), 1e-6), h.max() / 3], sigma=np.maximum(sigma, 1e-12),
                         bounds=([0, 1e-12, 1e-3], [np.inf, np.inf, np.inf]), maxfev=20000)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)}
    nug, ps, a = (float(v) for v in p)
    return {"ok": True, "nugget": nug, "partial_sill": ps, "range_param_km": a, "practical_range_km": 3 * a,
            "nugget_fraction": nug / (nug + ps)}


def grid_aggregate(df: pd.DataFrame, target: str, cell_deg: float = 0.05, min_n: int = 5) -> list[dict]:
    c = pd.DataFrame({"gx": np.floor(df["longitude"] / cell_deg).astype(int), "gy": np.floor(df["latitude"] / cell_deg).astype(int), "e": df[target]})
    g = c.groupby(["gx", "gy"])["e"].agg(["size", "median", "std"]).reset_index()
    g = g[g["size"] >= min_n]
    return [{"lon": float((r.gx + 0.5) * cell_deg), "lat": float((r.gy + 0.5) * cell_deg), "n": int(r["size"]), "median": float(r["median"]),
             "std": None if pd.isna(r["std"]) else float(r["std"])} for _, r in g.iterrows()]


def missingness(df: pd.DataFrame, features: list[str]) -> list[dict]:
    return sorted(({"feature": f, "missing_fraction": float(df[f].isna().mean())} for f in features if f in df), key=lambda r: -r["missing_fraction"])
