"""Split-conformal prediction intervals by group (terrain class x roughness bin).

On held-out calibration residuals, the half-width of a group is the ceil((n+1)(1-alpha))/n empirical quantile of |residual|.
A group with fewer than `min_group` calibration points borrows the global quantile. Coverage is then CHECKED on data not used here.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

SLOPE_EDGES = (0.0, 2.0, 8.0, 20.0, 90.0)           # degrees: flat, gentle, moderate, steep
SLOPE_NAMES = ("flat", "gentle", "moderate", "steep")


def conformal_quantile(abs_res: np.ndarray, alpha: float) -> float:
    n = len(abs_res)
    if n == 0:
        return float("nan")
    q = min(np.ceil((n + 1) * (1 - alpha)) / n, 1.0)
    return float(np.quantile(abs_res, q, method="higher"))


def make_groups(slope_deg, roughness, rough_edges) -> np.ndarray:
    s = np.clip(np.digitize(np.nan_to_num(slope_deg, nan=0.0), SLOPE_EDGES[1:-1]), 0, len(SLOPE_NAMES) - 1)
    r = np.clip(np.digitize(np.nan_to_num(roughness, nan=0.0), rough_edges), 0, len(rough_edges))
    return np.array([f"{SLOPE_NAMES[a]}|r{b}" for a, b in zip(s, r)])


class GroupConformal:
    def __init__(self, alpha: float = 0.10, min_group: int = 50, n_rough: int = 3):
        self.alpha, self.min_group, self.n_rough = alpha, min_group, n_rough

    def fit(self, slope_deg, roughness, residual) -> "GroupConformal":
        roughness = np.asarray(roughness, float)
        self.rough_edges_ = np.nanquantile(roughness, np.linspace(0, 1, self.n_rough + 1)[1:-1])
        g = make_groups(slope_deg, roughness, self.rough_edges_)
        a = np.abs(np.asarray(residual, float))
        self.global_ = conformal_quantile(a, self.alpha)
        self.q_, self.n_ = {}, {}
        for k in np.unique(g):
            m = g == k
            self.n_[k] = int(m.sum())
            self.q_[k] = conformal_quantile(a[m], self.alpha) if m.sum() >= self.min_group else self.global_
        return self

    def half_width(self, slope_deg, roughness) -> np.ndarray:
        g = make_groups(slope_deg, np.asarray(roughness, float), self.rough_edges_)
        return np.array([self.q_.get(k, self.global_) for k in g])

    def table(self) -> pd.DataFrame:
        return pd.DataFrame({"group": list(self.q_), "n_calibration": [self.n_[k] for k in self.q_], "half_width_m": list(self.q_.values())})
