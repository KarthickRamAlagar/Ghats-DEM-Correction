"""Lasso by cyclic coordinate descent on standardised features, with a warm-started path.

Objective (weights sum to 1):  sum_i w_i (y_i - a - x_i.b)^2 / 2 + lam * ||b||_1.  Covariance updates make a sweep cost O(p^2),
independent of the number of rows. lam_max = max_j |x_j'W y| is the smallest lambda that sends every coefficient to zero.
"""
from __future__ import annotations

import numpy as np


def soft_threshold(z: float, t: float) -> float:
    return np.sign(z) * max(abs(z) - t, 0.0)


def lasso_cd(G: np.ndarray, c: np.ndarray, lam: float, b0: np.ndarray | None = None, max_sweeps: int = 2000, tol: float = 1e-10) -> tuple[np.ndarray, int, bool]:
    """Coordinate descent on the Gram form: minimise 0.5 b'Gb - c'b + lam |b|_1."""
    p = len(c)
    b = np.zeros(p) if b0 is None else b0.copy()
    for sweep in range(1, max_sweeps + 1):
        delta = 0.0
        for j in range(p):
            if G[j, j] <= 1e-18:
                continue
            rj = c[j] - G[j] @ b + G[j, j] * b[j]
            new = soft_threshold(rj, lam) / G[j, j]
            delta = max(delta, abs(new - b[j]))
            b[j] = new
        if delta < tol:
            return b, sweep, True
    return b, max_sweeps, False


def gram(X, y, w=None):
    X, y = np.asarray(X, float), np.asarray(y, float)
    w = np.ones(len(y)) if w is None else np.asarray(w, float)
    w = w / w.sum()
    mx, my = (w[:, None] * X).sum(0), float((w * y).sum())
    Xc = X - mx
    return (Xc * w[:, None]).T @ Xc, (Xc * w[:, None]).T @ (y - my), mx, my


def lasso_path(X, y, w=None, n_lams: int = 40, ratio: float = 1e-3) -> dict:
    G, c, mx, my = gram(X, y, w)
    lam_max = float(np.abs(c).max())
    lams = lam_max * np.logspace(0, np.log10(ratio), n_lams)
    coefs, sweeps = [], []
    b = np.zeros(len(c))
    for lam in lams:
        b, sw, ok = lasso_cd(G, c, lam, b)
        coefs.append(b.copy())
        sweeps.append(sw)
    coefs = np.array(coefs)
    return {"lams": lams, "coefs": coefs, "n_nonzero": (np.abs(coefs) > 1e-12).sum(1), "sweeps": sweeps, "x_mean": mx, "y_mean": my, "lam_max": lam_max}


def lasso_fit(X, y, lam: float, w=None) -> dict:
    G, c, mx, my = gram(X, y, w)
    b, sw, ok = lasso_cd(G, c, lam)
    return {"coef": b, "intercept": my - float(mx @ b), "x_mean": mx, "y_mean": my, "info": {"lam": float(lam), "sweeps": sw, "converged": ok,
            "n_nonzero": int((np.abs(b) > 1e-12).sum())}}
