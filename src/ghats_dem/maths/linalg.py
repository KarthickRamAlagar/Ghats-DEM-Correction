"""Small linear-algebra helpers used by every solver."""
from __future__ import annotations

import numpy as np
from scipy import linalg as sla


class Standardizer:
    """Column mean and standard deviation learned on TRAINING rows only; constant columns get scale 1."""

    def fit(self, X: np.ndarray, w: np.ndarray | None = None) -> "Standardizer":
        X = np.asarray(X, float)
        w = np.ones(len(X)) if w is None else np.asarray(w, float)
        sw = w.sum()
        self.mean_ = (w[:, None] * X).sum(0) / sw
        var = (w[:, None] * (X - self.mean_) ** 2).sum(0) / sw
        self.scale_ = np.where(var > 1e-24, np.sqrt(var), 1.0)
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        return (np.asarray(X, float) - self.mean_) / self.scale_

    def fit_transform(self, X, w=None):
        return self.fit(X, w).transform(X)


def cholesky_solve(A: np.ndarray, b: np.ndarray, jitter: float = 0.0) -> tuple[np.ndarray, float]:
    """Solve A x = b for symmetric positive (semi)definite A. Returns (x, jitter_used); jitter grows only if the factorisation fails."""
    scale = max(float(np.trace(A)) / len(A), 1e-12)
    j = jitter
    for _ in range(8):
        try:
            c = sla.cho_factor(A + j * np.eye(len(A)), lower=True, check_finite=False)
            return sla.cho_solve(c, b, check_finite=False), j
        except sla.LinAlgError:
            j = max(j * 10, 1e-12 * scale)
    x = sla.lstsq(A, b)[0]
    return x, float("nan")


def singular_values(X: np.ndarray) -> np.ndarray:
    return np.linalg.svd(np.asarray(X, float), compute_uv=False)


def condition_number(X: np.ndarray) -> float:
    """kappa(X'X) = (s_max / s_min)^2 from the singular values of X (infinite when X is rank deficient)."""
    s = singular_values(X)
    return float((s[0] / s[-1]) ** 2) if s[-1] > 0 else float("inf")


def numerical_rank(X: np.ndarray, tol: float | None = None) -> int:
    s = singular_values(X)
    tol = tol if tol is not None else s[0] * max(X.shape) * np.finfo(float).eps
    return int((s > tol).sum())


def weighted_center(X, y, w):
    """Weighted column means; returns centred copies. w must sum to 1 for the usual (1/N) objective."""
    mx = (w[:, None] * X).sum(0)
    my = float((w * y).sum())
    return X - mx, y - my, mx, my
