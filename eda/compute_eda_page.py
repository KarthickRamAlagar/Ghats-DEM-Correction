"""EDA page data (one pass): box plots, histograms, per-group correlations, correlation with the target, 5 000-point scatter sample,
square grid + hexbin density, Moran's scatter, empirical variogram. Output: eda/precomputed/*.json (read by server/eda_routes.py).

    uv run python eda/compute_eda_page.py            # real golden dataset (flagged gross outliers kept, as in the other EDA files)
    uv run python eda/compute_eda_page.py --golden data/final/golden_sample_10k.parquet     # quick check on the sample
"""
from __future__ import annotations

import argparse
import math

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from scipy.spatial.distance import pdist

from _common import save
from ghats_dem import config
from ghats_dem.extra_dem_features import add_derived, extend
from ghats_dem.feature_groups import FEATURE_DICTIONARY, FEATURE_GROUPS, get_all_group_keys, get_features_by_group

extend(FEATURE_GROUPS, FEATURE_DICTIONARY)         # the "Global height maps" group (AW3D30, NASADEM, FABDEM and their differences)

T = config.TARGET_COLUMN
SEED = 42
CELL = 0.05
SPATIAL_COLS = ["raw_z", T, "ndvi", "slope_deg"]


def boxplot(s: pd.Series):
    v = s.dropna()
    if len(v) == 0:
        return None
    q1, med, q3 = (float(np.percentile(v, p)) for p in (25, 50, 75))
    iqr = q3 - q1
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    inside = v[(v >= lo) & (v <= hi)]
    return {"min": float(v.min()), "lower_whisker": float(inside.min()) if len(inside) else q1, "q1": q1, "median": med, "q3": q3,
            "upper_whisker": float(inside.max()) if len(inside) else q3, "max": float(v.max()), "outlier_count": int(((v < lo) | (v > hi)).sum()),
            "n_valid": int(len(v)), "n_missing": int(len(s) - len(v)), "missing_pct": round(100 * (len(s) - len(v)) / len(s), 2)}


def histogram(s: pd.Series, bins: int = 40):
    v = s.dropna()
    if len(v) == 0:
        return None
    c, e = np.histogram(v, bins=bins)
    return {"bin_edges": [float(x) for x in e], "counts": [int(x) for x in c], "n_valid": int(len(v)), "n_missing": int(len(s) - len(v))}


def cell_stats(g: pd.DataFrame) -> dict:
    return {f"{c}_mean": (float(g[c].mean()) if g[c].notna().any() else None) for c in SPATIAL_COLS if c in g}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=None)
    a = ap.parse_args()
    df = pd.read_parquet(a.golden or config.GOLDEN_DATASET)
    add_derived(df)                                  # height-map differences and disagreement, built here, not stored in the golden file
    cols = [c for c in FEATURE_DICTIONARY if c in df.columns and df[c].notna().any()]
    print(f"{len(df):,} rows, {len(cols)} features present")

    save("boxplot_stats.json", {c: boxplot(df[c]) for c in cols if boxplot(df[c])})
    save("histograms.json", {c: histogram(df[c]) for c in cols if histogram(df[c])})

    groups = {}
    for g in get_all_group_keys():
        fs = [f for f in get_features_by_group(g) if f in cols and df[f].nunique() > 1]
        if len(fs) >= 2:
            groups[g] = {"features": fs, "matrix": df[fs].corr().fillna(0).values.round(4).tolist()}
    save("correlations_by_group.json", groups)
    tc = {c: (round(float(df[c].corr(df[T])), 4) if pd.notna(df[c].corr(df[T])) else None) for c in cols if c != T}
    save("correlation_with_target.json", dict(sorted(tc.items(), key=lambda kv: -abs(kv[1]) if kv[1] is not None else 1)))

    rng = np.random.default_rng(SEED)
    idx = rng.choice(len(df), size=min(5000, len(df)), replace=False)
    smp = df.iloc[idx]
    cl = lambda v: None if pd.isna(v) else float(v)
    save("scatter_samples.json", {"target_column": T, "target_values": [cl(v) for v in smp[T]],
                                  "features": {c: [cl(v) for v in smp[c]] for c in cols if c != T}})

    west, south = float(df["longitude"].min()), float(df["latitude"].min())
    g2 = df.assign(_c=((df["longitude"] - west) / CELL).astype(int), _r=((df["latitude"] - south) / CELL).astype(int))
    cells = [{"lat_center": south + (r + .5) * CELL, "lon_center": west + (c + .5) * CELL, "point_count": int(len(g)), **cell_stats(g)}
             for (r, c), g in g2.groupby(["_r", "_c"])]
    save("spatial_grid.json", {"cell_size_deg": CELL, "cells": cells})
    q = (math.sqrt(3) / 3 * df["longitude"] - df["latitude"] / 3) / CELL
    r = (2 / 3 * df["latitude"]) / CELL
    h2 = df.assign(_q=np.round(q).astype(int), _h=np.round(r).astype(int))
    hexes = [{"lon_center": CELL * (math.sqrt(3) * qq + math.sqrt(3) / 2 * rr), "lat_center": CELL * 1.5 * rr, "point_count": int(len(g)), **cell_stats(g)}
             for (qq, rr), g in h2.groupby(["_q", "_h"])]
    save("spatial_hexbin.json", {"hex_radius_deg": CELL, "cells": hexes})

    xy = df[["longitude", "latitude"]].to_numpy()
    z = df["raw_z"].to_numpy(dtype=float)
    z = z - np.nanmean(z)
    _, nb = cKDTree(xy).query(xy, k=9)
    lag = z[nb[:, 1:]].mean(axis=1)
    pi = rng.choice(len(df), size=min(5000, len(df)), replace=False)
    save("morans_scatter.json", {"value_column": "raw_z", "x_own_value": [float(v) for v in z[pi]], "y_neighbor_average": [float(v) for v in lag[pi]],
                                 "note": "x = point's own height (mean-centred), y = mean of its 8 nearest neighbours. A rising diagonal means similar values sit near each other."})

    d = df.dropna(subset=[T])
    s = d.iloc[rng.choice(len(d), size=min(3000, len(d)), replace=False)]
    xy_km = np.c_[s["longitude"].to_numpy() * 111.0 * np.cos(np.deg2rad(s["latitude"].mean())), s["latitude"].to_numpy() * 111.0]
    dist = pdist(xy_km)
    dd = pdist(s[T].to_numpy().reshape(-1, 1), "sqeuclidean")
    edges = np.linspace(0, np.percentile(dist, 95), 21)
    bi = np.digitize(dist, edges) - 1
    pts = [{"distance_km": round(float(dist[bi == i].mean()), 2), "semivariance": round(float(dd[bi == i].mean() / 2), 4), "n_pairs": int((bi == i).sum())}
           for i in range(20) if (bi == i).any()]
    save("variogram.json", {"value_column": T, "points": pts,
                            "note": "Semivariance rises with distance then flattens; the distance where it flattens (the range) is the evidence for the spatial-block size used in cross-validation."})


if __name__ == "__main__":
    main()
