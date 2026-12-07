"""Physics terms of the DEM error, fitted by nonlinear least squares.

error = elevation_ref - raw_z  =  dx*gx + dy*gy + dz  -  f*Hc        (all in metres)
  Nuth-Kaab horizontal shift  dx*gx + dy*gy  (gx, gy = DEM gradients east/north; dx, dy = shift in metres) and vertical offset dz
  canopy bias                 -f * Hc, Hc = canopy height, 0 <= f <= 1 = share of the canopy the sensor sees as ground
  slope-dependent noise       sd(error) = a + b * tan(slope): used as weights 1/sd^2 in the fit

The shift is also written in the classic polar form  a*(cos(b)*gx + sin(b)*gy) + c  (a = shift length, b = direction), fitted by
Levenberg-Marquardt from the linear start; it must reach the same optimum, which is reported as a solver check.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ghats_dem.maths.huber import huber_loss, mad_scale
from ghats_dem.maths.linalg import cholesky_solve
from ghats_dem.maths.lm import levenberg_marquardt


@dataclass
class PhysicsFit:
    params: dict
    stderr: dict
    noise: dict
    use_canopy: bool
    history: list = field(default_factory=list)
    checks: dict = field(default_factory=dict)


def design(gx, gy, hc, use_canopy: bool):
    cols = [gx, gy, np.ones_like(gx)] + ([-hc] if use_canopy else [])
    return np.column_stack(cols)


def fit_noise_model(tan_slope, resid, n_bins: int = 12, floor: float = 0.5) -> dict:
    """RMS of the residuals in slope bins, then sd = a + b*tan(slope) with a, b >= 0 by LM on the bin values (weighted by bin size)."""
    t, r = np.asarray(tan_slope, float), np.asarray(resid, float)
    ok = np.isfinite(t) & np.isfinite(r)
    t, r = t[ok], r[ok]
    edges = np.unique(np.quantile(t, np.linspace(0, 1, n_bins + 1)))
    which = np.clip(np.digitize(t, edges[1:-1]), 0, len(edges) - 2)
    tm, rms, n = [], [], []
    for k in range(len(edges) - 1):
        m = which == k
        if m.sum() >= 20:
            tm.append(t[m].mean())
            rms.append(np.sqrt((r[m] ** 2).mean()))
            n.append(m.sum())
    tm, rms, n = np.array(tm), np.array(rms), np.array(n, float)
    if len(tm) < 3:
        return {"a": float(np.sqrt((r**2).mean())), "b": 0.0, "floor": floor, "bins": 0}
    sw = np.sqrt(n / n.sum())
    res = levenberg_marquardt(lambda p: sw * (p[0] + p[1] * tm - rms), lambda p: np.column_stack([sw, sw * tm]),
                              np.array([rms.min(), 0.0]), bounds=([0.0, 0.0], [np.inf, np.inf]))
    return {"a": float(res.x[0]), "b": float(res.x[1]), "floor": floor, "bins": len(tm), "iterations": res.n_iter,
            "bin_tan_slope": tm.tolist(), "bin_rms": rms.tolist()}


def noise_sd(noise: dict, tan_slope) -> np.ndarray:
    return np.maximum(noise["a"] + noise["b"] * np.nan_to_num(np.asarray(tan_slope, float), nan=0.0), noise["floor"])


def _wls(A, y, w):
    Aw = A * np.sqrt(w)[:, None]
    return cholesky_solve(Aw.T @ Aw, Aw.T @ (y * np.sqrt(w)))[0]


def fit_physics(gx, gy, hc, tan_slope, err, use_canopy: bool = True, outer: int = 4, huber_c: float = 1.345, use_noise: bool = True) -> PhysicsFit:
    """Alternate (fit terms with weights) <-> (refit noise model and Huber weights) `outer` times; final fit by bounded LM."""
    gx, gy, hc, ts, err = (np.nan_to_num(np.asarray(v, float)) for v in (gx, gy, hc, tan_slope, err))
    use_canopy = use_canopy and float(np.abs(hc).max()) > 0
    A = design(gx, gy, hc, use_canopy)
    w = np.ones(len(err))
    noise = {"a": 1.0, "b": 0.0, "floor": 0.5}
    for _ in range(outer):
        beta = _wls(A, err, w)
        r = err - A @ beta
        noise = fit_noise_model(ts, r) if use_noise else noise
        sd = noise_sd(noise, ts)
        z = r / sd
        delta = huber_c * max(mad_scale(z), 1e-9)
        w = np.minimum(1.0, delta / np.maximum(np.abs(z), 1e-12)) / sd**2
    sw = np.sqrt(w / w.mean())
    lo = [-np.inf] * 3 + ([0.0] if use_canopy else [])
    hi = [np.inf] * 3 + ([1.0] if use_canopy else [])
    res = levenberg_marquardt(lambda p: sw * (A @ p - err), lambda p: A * sw[:, None], np.clip(beta, lo, hi), bounds=(lo, hi))
    names = ["dx_m", "dy_m", "dz_m"] + (["canopy_f"] if use_canopy else [])
    params = dict(zip(names, map(float, res.x)))
    se = dict(zip(names, map(float, res.stderr)))
    # polar form (a, b, c) by LM from the linear start: the same optimum reached through a nonlinear parametrisation
    a0, b0 = float(np.hypot(res.x[0], res.x[1])), float(np.arctan2(res.x[1], res.x[0]))
    y2 = err + (hc * res.x[3] if use_canopy else 0.0)

    def f(p):
        return sw * (p[0] * (np.cos(p[1]) * gx + np.sin(p[1]) * gy) + p[2] - y2)

    def J(p):
        return sw[:, None] * np.column_stack([np.cos(p[1]) * gx + np.sin(p[1]) * gy, p[0] * (-np.sin(p[1]) * gx + np.cos(p[1]) * gy), np.ones_like(gx)])

    pol = levenberg_marquardt(f, J, np.array([0.5 * a0 + 0.1, b0 + 0.3, res.x[2] + 0.1]))
    params.update({"shift_m": float(pol.x[0]), "shift_bearing_rad": float(pol.x[1])})
    checks = {"polar_dx_diff_m": float(abs(pol.x[0] * np.cos(pol.x[1]) - res.x[0])), "polar_dy_diff_m": float(abs(pol.x[0] * np.sin(pol.x[1]) - res.x[1])),
              "polar_converged": bool(pol.converged), "polar_iterations": pol.n_iter}
    return PhysicsFit(params, se, noise, use_canopy, res.history, checks)


def predict_physics(fit: PhysicsFit, gx, gy, hc) -> np.ndarray:
    p = fit.params
    out = p["dx_m"] * np.nan_to_num(gx) + p["dy_m"] * np.nan_to_num(gy) + p["dz_m"]
    if fit.use_canopy:
        out = out - p["canopy_f"] * np.nan_to_num(hc)
    return out


def physics_terms(fit: PhysicsFit, gx, gy, hc) -> dict:
    """The additive parts of the physics prediction, for the exact breakdown shown to the user."""
    p = fit.params
    t = {"shift_east": p["dx_m"] * np.nan_to_num(gx), "shift_north": p["dy_m"] * np.nan_to_num(gy), "vertical_offset": np.full(len(gx), p["dz_m"])}
    if fit.use_canopy:
        t["canopy_bias"] = -p["canopy_f"] * np.nan_to_num(hc)
    return t
