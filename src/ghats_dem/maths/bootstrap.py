"""Paired block bootstrap of RMSE differences with Holm correction.

Rows in one 10 km block are not independent (neighbouring ICESat-2 segments share the same terrain and error), so whole blocks are resampled.
For each technique the per-block sums of squared residuals are computed once; each replicate draws block counts and re-adds them (vectorised).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def block_sums(truth: np.ndarray, preds: dict[str, np.ndarray], block_key: np.ndarray):
    codes, uniq = pd.factorize(block_key)
    nb = len(uniq)
    n = np.bincount(codes, minlength=nb).astype(float)
    sse = {k: np.bincount(codes, weights=(truth - p) ** 2, minlength=nb) for k, p in preds.items()}
    return n, sse


def paired_bootstrap(n: np.ndarray, sse: dict[str, np.ndarray], reference: str, reps: int = 1000, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    nb = len(n)
    cnt = rng.multinomial(nb, np.full(nb, 1.0 / nb), size=reps).astype(float)          # reps x blocks
    den = cnt @ n
    rm = {k: np.sqrt((cnt @ v) / den) for k, v in sse.items()}
    ref = rm[reference]
    rows = []
    for k, v in rm.items():
        point = float(np.sqrt(sse[k].sum() / n.sum()))
        d = v - ref
        lo, hi = np.quantile(d, [0.025, 0.975])
        p = float(min(1.0, 2 * min((d >= 0).mean(), (d <= 0).mean()) + 1.0 / reps)) if k != reference else 1.0
        rows.append({"technique": k, "rmse": point, "rmse_ci_low": float(np.quantile(v, 0.025)), "rmse_ci_high": float(np.quantile(v, 0.975)),
                     "reference": reference, "delta_vs_reference": point - float(np.sqrt(sse[reference].sum() / n.sum())), "delta_ci_low": float(lo), "delta_ci_high": float(hi), "p_value": p})
    out = pd.DataFrame(rows)
    out["p_holm"] = holm(out["p_value"].to_numpy(), mask=(out["technique"] != reference).to_numpy())
    out["significantly_better"] = (out["delta_ci_high"] < 0) & (out["p_holm"] < 0.05)
    return out.sort_values("rmse").reset_index(drop=True)


def holm(p: np.ndarray, mask: np.ndarray | None = None) -> np.ndarray:
    p = np.asarray(p, float)
    mask = np.ones(len(p), bool) if mask is None else mask
    idx = np.where(mask)[0]
    order = idx[np.argsort(p[idx])]
    m = len(order)
    adj = p.copy()
    run = 0.0
    for r, i in enumerate(order):
        run = max(run, (m - r) * p[i])
        adj[i] = min(1.0, run)
    return adj
