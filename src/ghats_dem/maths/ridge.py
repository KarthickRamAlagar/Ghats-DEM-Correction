"""Ridge regression three ways (they must agree: that agreement is a numerical check reported in the evaluation)
and the iterative solvers used as a cross-check.

Objective, with weights w normalised to sum 1 and an unpenalised intercept:
    J(b) = sum_i w_i (y_i - a - x_i.b)^2 + lam * ||b||^2
Closed form: b = (Xw'Xw + lam I)^-1 Xw'yw  (Xw = sqrt(w) * centred X).  Features are expected standardised.
"""
from __future__ import annotations

import numpy as np

from ghats_dem.maths import linalg


def prepare(X, y, w=None):
    """Centre with weighted means and fold sqrt(weights) in. Returns Xw, yw, x_mean, y_mean."""
    X, y = np.asarray(X, float), np.asarray(y, float)
    w = np.ones(len(y)) if w is None else np.asarray(w, float)
    w = w / w.sum()
    mx, my = (w[:, None] * X).sum(0), float((w * y).sum())
    sw = np.sqrt(w)
    return (X - mx) * sw[:, None], (y - my) * sw, mx, my


def ridge_fit(X, y, lam: float, w=None, method: str = "cholesky") -> dict:
    Xw, yw, mx, my = prepare(X, y, w)
    p = Xw.shape[1]
    info = {"method": method, "lam": float(lam)}
    if method == "cholesky":
        b, jit = linalg.cholesky_solve(Xw.T @ Xw + lam * np.eye(p), Xw.T @ yw)
        info["jitter"] = jit
    elif method == "svd":
        U, s, Vt = np.linalg.svd(Xw, full_matrices=False)
        b = Vt.T @ ((s / (s**2 + lam)) * (U.T @ yw))
    else:
        raise ValueError(method)
    sv = np.linalg.svd(Xw, compute_uv=False) if p else np.array([1.0])
    info["condition_number"] = float((sv[0] / sv[-1]) ** 2) if sv[-1] > 0 else float("inf")      # kappa(Xw'Xw)
    return {"coef": b, "intercept": my - float(mx @ b), "x_mean": mx, "y_mean": my, "info": info}


def ridge_path(X, y, lams, w=None) -> np.ndarray:
    """Coefficients for many lambdas from ONE SVD: row k is the solution for lams[k]."""
    Xw, yw, _, _ = prepare(X, y, w)
    U, s, Vt = np.linalg.svd(Xw, full_matrices=False)
    uty = U.T @ yw
    return np.array([Vt.T @ ((s / (s**2 + l)) * uty) for l in lams])


def objective(Xw, yw, b, lam) -> float:
    r = yw - Xw @ b
    return float(r @ r + lam * b @ b)


def gradient_descent(X, y, lam: float, w=None, max_iter: int = 20000, tol: float = 1e-9) -> dict:
    """Plain gradient descent with the optimal fixed step 1/L, L = largest eigenvalue of the Hessian 2(Xw'Xw + lam I)."""
    Xw, yw, mx, my = prepare(X, y, w)
    H = 2 * (Xw.T @ Xw + lam * np.eye(Xw.shape[1]))
    L = float(np.linalg.eigvalsh(H)[-1])
    b = np.zeros(Xw.shape[1])
    hist = []
    for k in range(max_iter + 1):
        g = 2 * (Xw.T @ (Xw @ b - yw) + lam * b)
        gn = float(np.linalg.norm(g))
        hist.append({"iter": k, "loss": objective(Xw, yw, b, lam), "grad_norm": gn})
        if gn < tol * max(1.0, float(np.linalg.norm(Xw.T @ yw))):
            break
        b = b - g / L
    return {"coef": b, "intercept": my - float(mx @ b), "history": hist, "converged": gn < tol * max(1.0, float(np.linalg.norm(Xw.T @ yw))), "step": 1.0 / L}


def newton(X, y, lam: float, w=None, max_iter: int = 20, tol: float = 1e-12) -> dict:
    """Newton's method: on a quadratic it lands on the minimum in one step (the history shows it)."""
    Xw, yw, mx, my = prepare(X, y, w)
    H = 2 * (Xw.T @ Xw + lam * np.eye(Xw.shape[1]))
    b = np.zeros(Xw.shape[1])
    hist = []
    for k in range(max_iter + 1):
        g = 2 * (Xw.T @ (Xw @ b - yw) + lam * b)
        gn = float(np.linalg.norm(g))
        hist.append({"iter": k, "loss": objective(Xw, yw, b, lam), "grad_norm": gn})
        if gn < tol:
            break
        step, _ = linalg.cholesky_solve(H, g)
        b = b - step
    return {"coef": b, "intercept": my - float(mx @ b), "history": hist, "converged": gn < max(tol, 1e-9)}
