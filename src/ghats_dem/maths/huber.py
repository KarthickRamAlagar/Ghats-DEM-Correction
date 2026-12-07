"""Huber regression by iteratively re-weighted least squares (IRLS).

rho(r) = r^2/2 for |r| <= delta, delta(|r| - delta/2) beyond. delta = c * s with s the robust scale 1.4826 * MAD of the residuals
(recomputed every iteration), c = 1.345 (95 percent efficiency under Gaussian noise). Weight of a point: min(1, delta / |r|).
"""
from __future__ import annotations

import numpy as np

from ghats_dem.maths import linalg, ridge as R


def huber_loss(r: np.ndarray, delta: float) -> np.ndarray:
    a = np.abs(r)
    return np.where(a <= delta, 0.5 * r**2, delta * (a - 0.5 * delta))


def mad_scale(r: np.ndarray) -> float:
    return float(1.4826 * np.median(np.abs(r - np.median(r))))


def huber_fit(X, y, lam: float, w=None, c: float = 1.345, max_iter: int = 100, tol: float = 1e-8) -> dict:
    X, y = np.asarray(X, float), np.asarray(y, float)
    base = np.ones(len(y)) if w is None else np.asarray(w, float)
    fit = R.ridge_fit(X, y, lam, base)
    hist, conv = [], False
    for it in range(1, max_iter + 1):
        resid = y - fit["intercept"] - X @ fit["coef"]
        s = max(mad_scale(resid), 1e-9)
        delta = c * s
        rw = np.minimum(1.0, delta / np.maximum(np.abs(resid), 1e-12))
        new = R.ridge_fit(X, y, lam, base * rw)
        change = float(np.max(np.abs(new["coef"] - fit["coef"]))) if len(new["coef"]) else 0.0
        loss = float((base * huber_loss(resid, delta)).sum() / base.sum())
        hist.append({"iter": it, "loss": loss, "delta": delta, "param_change": change, "downweighted": int((rw < 1).sum())})
        fit = new
        if change < tol * (1 + float(np.abs(fit["coef"]).max() if len(fit["coef"]) else 0)):
            conv = True
            break
    fit["weights"] = rw
    fit["info"].update({"irls_iterations": len(hist), "converged": conv, "delta": delta, "scale": s, "c": c})
    fit["history"] = hist
    return fit
