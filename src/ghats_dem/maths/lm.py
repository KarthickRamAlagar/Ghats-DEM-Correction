"""Levenberg-Marquardt for small nonlinear least-squares problems, with box bounds, a convergence history and standard errors.

Minimises 0.5 * ||r(x)||^2. Marquardt scaling (damping * diag(J'J)) so parameters of very different size are treated fairly.
Bounds are enforced by clipping the trial point (projected LM), which is enough for the 4-6 parameter physics fits here.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ghats_dem.maths.linalg import cholesky_solve


@dataclass
class LMResult:
    x: np.ndarray
    cost: float
    converged: bool
    n_iter: int
    history: list = field(default_factory=list)       # one dict per iteration: iter, cost, grad_norm, damping
    stderr: np.ndarray | None = None
    sigma2: float | None = None


def levenberg_marquardt(fun, jac, x0, bounds=None, max_iter: int = 200, gtol: float = 1e-10, xtol: float = 1e-12,
                        ftol: float = 1e-14, damping0: float = 1e-3) -> LMResult:
    x = np.asarray(x0, float).copy()
    lo, hi = (np.full(len(x), -np.inf), np.full(len(x), np.inf)) if bounds is None else (np.asarray(bounds[0], float), np.asarray(bounds[1], float))
    x = np.clip(x, lo, hi)
    r = fun(x)
    cost = 0.5 * float(r @ r)
    lam = damping0
    hist, converged = [], False
    for it in range(1, max_iter + 1):
        J = jac(x)
        g = J.T @ r
        free = ~(((x <= lo) & (g > 0)) | ((x >= hi) & (g < 0)))          # parameters pinned on a bound by the gradient do not move
        gn = float(np.abs(g[free]).max()) if free.any() else 0.0
        hist.append({"iter": it - 1, "cost": cost, "grad_norm": gn, "damping": lam})
        if gn < gtol:
            converged = True
            break
        A = J.T @ J
        accepted = False
        for _ in range(30):
            M = A + lam * np.diag(np.maximum(np.diag(A), 1e-12))
            step = np.zeros(len(x))
            if free.any():
                step[free], _ = cholesky_solve(M[np.ix_(free, free)], -g[free])
            xn = np.clip(x + step, lo, hi)
            rn = fun(xn)
            cn = 0.5 * float(rn @ rn)
            if np.isfinite(cn) and cn < cost:
                dx, dc = float(np.abs(xn - x).max()), cost - cn
                x, r, cost, accepted = xn, rn, cn, True
                lam = max(lam / 3.0, 1e-12)
                break
            lam *= 4.0
        if not accepted:
            converged = True                                                # no downhill step exists at machine precision
            break
        if dx < xtol * (1 + np.abs(x).max()) or dc < ftol * (1 + cost):
            converged = True
            break
    J = jac(x)
    dof = max(len(r) - len(x), 1)
    sigma2 = 2 * cost / dof
    try:
        cov = sigma2 * np.linalg.inv(J.T @ J)
        se = np.sqrt(np.maximum(np.diag(cov), 0))
    except np.linalg.LinAlgError:
        se = np.full(len(x), np.nan)
    hist.append({"iter": len(hist), "cost": cost, "grad_norm": float(np.abs(J.T @ r).max()), "damping": lam})
    return LMResult(x, cost, converged, len(hist) - 1, hist, se, sigma2)
