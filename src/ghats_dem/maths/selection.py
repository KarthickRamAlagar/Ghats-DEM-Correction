"""Feature screening done on TRAINING rows only (so it can be repeated inside every outer fold without leaking):
  1. drop columns that are mostly missing or constant      2. median-impute      3. drop collinear columns by VIF (greedy)
and diagnostics: numerical rank, condition number, singular values.  PCA/SVD is used for diagnosis, never to build model inputs.
Also the inner block folds used to tune hyper-parameters.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from ghats_dem.maths import linalg
from ghats_dem.processing.features import GROUPS

EXCLUDE = {"wc_class"}          # categorical code, not a number with meaning
ALLOWED = [c for g in GROUPS.values() for c in g if c not in EXCLUDE]


def candidate_columns(df: pd.DataFrame) -> list[str]:
    return [c for c in ALLOWED if c in df.columns]


def screen(df: pd.DataFrame, cols: list[str], max_missing: float = 0.5, min_std: float = 1e-9) -> tuple[list[str], dict]:
    keep, dropped = [], {}
    for c in cols:
        v = pd.to_numeric(df[c], errors="coerce").to_numpy(float)
        if np.isfinite(v).mean() < 1 - max_missing:
            dropped[c] = "mostly_missing"
        elif np.nanstd(v) < min_std:
            dropped[c] = "constant"
        else:
            keep.append(c)
    return keep, dropped


def impute_values(df: pd.DataFrame, cols: list[str]) -> np.ndarray:
    return np.array([np.nanmedian(pd.to_numeric(df[c], errors="coerce").to_numpy(float)) for c in cols])


def matrix(df: pd.DataFrame, cols: list[str], fill: np.ndarray) -> np.ndarray:
    X = df[cols].apply(pd.to_numeric, errors="coerce").to_numpy(float)
    bad = ~np.isfinite(X)
    if bad.any():
        X = np.where(bad, fill[None, :], X)
    return X


def vif(Xs: np.ndarray) -> np.ndarray:
    """Variance inflation factors from the inverse correlation matrix (diagonal)."""
    C = np.corrcoef(Xs, rowvar=False)
    C = np.atleast_2d(C) + 1e-8 * np.eye(Xs.shape[1])
    return np.diag(np.linalg.inv(C))


def drop_collinear(Xs: np.ndarray, cols: list[str], vif_max: float = 20.0) -> tuple[list[int], list[dict]]:
    """Greedy: remove the column with the largest VIF until all are <= vif_max."""
    idx, log = list(range(Xs.shape[1])), []
    while len(idx) > 2:
        v = vif(Xs[:, idx])
        j = int(np.argmax(v))
        if v[j] <= vif_max:
            break
        log.append({"dropped": cols[idx[j]], "vif": float(v[j])})
        idx.pop(j)
    return idx, log


def rank_report(Xs: np.ndarray) -> dict:
    s = linalg.singular_values(Xs)
    return {"n_columns": int(Xs.shape[1]), "numerical_rank": int(linalg.numerical_rank(Xs)), "condition_number": float((s[0] / s[-1]) ** 2) if s[-1] > 0 else float("inf"),
            "explained_variance_top5": (s[:5] ** 2 / (s**2).sum()).round(4).tolist()}


def inner_block_folds(xy_km: np.ndarray, block_xy: np.ndarray, k: int = 4, buffer_km: float = 5.0, seed: int = 0) -> list[tuple[np.ndarray, np.ndarray]]:
    """k folds made of whole 10 km blocks; training rows within buffer_km of the validation rows are removed. Returns (train_idx, val_idx) pairs."""
    keys = pd.factorize(pd.Series(map(tuple, block_xy)))[0]
    nb = keys.max() + 1
    rng = np.random.default_rng(seed)
    fold_of_block = rng.permutation(nb) % k
    fold = fold_of_block[keys]
    out = []
    for f in range(k):
        va = np.where(fold == f)[0]
        tr = np.where(fold != f)[0]
        if len(va) == 0 or len(tr) == 0:
            continue
        d, _ = cKDTree(xy_km[va]).query(xy_km[tr], k=1, distance_upper_bound=buffer_km)
        tr = tr[~np.isfinite(d)]
        out.append((tr, va))
    return out
