"""Kernel ridge regression with a Nystrom approximation (rows are too many for the full n x n kernel).

m landmarks L (random rows). K_mm = U diag(e) U'. Feature map Phi(x) = k(x, L) U diag(e)^-1/2 gives Phi Phi' ~ K, then ordinary ridge on Phi.
RBF kernel k(a, b) = exp(-gamma ||a - b||^2); gamma = gamma_factor / (2 * median pairwise distance^2) of a subsample.
"""
from __future__ import annotations

import numpy as np

from ghats_dem.maths import ridge as R


def rbf(A: np.ndarray, B: np.ndarray, gamma: float) -> np.ndarray:
    d2 = (A**2).sum(1)[:, None] + (B**2).sum(1)[None, :] - 2 * A @ B.T
    return np.exp(-gamma * np.maximum(d2, 0.0))


def median_gamma(X: np.ndarray, rng: np.random.Generator, n: int = 1500) -> float:
    s = X[rng.choice(len(X), min(n, len(X)), replace=False)]
    d2 = (s**2).sum(1)[:, None] + (s**2).sum(1)[None, :] - 2 * s @ s.T
    med = float(np.median(d2[np.triu_indices(len(s), 1)]))
    return 1.0 / (2 * max(med, 1e-12))


class NystromKRR:
    def __init__(self, lam: float = 1e-2, n_landmarks: int = 300, gamma_factor: float = 1.0, seed: int = 0, eig_floor: float = 1e-10):
        self.lam, self.m, self.gf, self.seed, self.floor = lam, n_landmarks, gamma_factor, seed, eig_floor

    def _phi(self, X: np.ndarray, chunk: int = 50000) -> np.ndarray:
        out = [rbf(X[i:i + chunk], self.L_, self.gamma_) @ self.T_ for i in range(0, len(X), chunk)]
        return np.vstack(out)

    def fit(self, X, y, w=None) -> "NystromKRR":
        X, y = np.asarray(X, float), np.asarray(y, float)
        rng = np.random.default_rng(self.seed)
        self.gamma_ = self.gf * median_gamma(X, rng)
        self.L_ = X[rng.choice(len(X), min(self.m, len(X)), replace=False)]
        e, U = np.linalg.eigh(rbf(self.L_, self.L_, self.gamma_))
        keep = e > self.floor * e.max()
        self.T_ = U[:, keep] / np.sqrt(e[keep])
        self.n_eig_ = int(keep.sum())
        self.fit_ = R.ridge_fit(self._phi(X), y, self.lam, w)
        return self

    def predict(self, X) -> np.ndarray:
        return self._phi(np.asarray(X, float)) @ self.fit_["coef"] + self.fit_["intercept"]


class NystromXY:
    """Kernel ridge on [features | position] with a separate length scale for each, by Nystrom features.

    Z = [Xs (p standardised features) | x_km y_km] (the LAST TWO columns are position).
      mode "product":   k = exp(-gf*g0*||xf-xf'||^2) * exp(-||xy-xy'||^2 / (2 ell^2))   a smooth surface whose feature response changes with place
                        (what a position-aware tree ensemble does with its splits);
      mode "additive":  k = k_feat + k_xy(ell) + k_xy(4 ell)   features and a multi-scale spatial surface, added: more stable away from the data,
                        and exactly splittable into a feature part and a spatial part.
    The kernel sum is exact in the feature map (Phi1 Phi1' + Phi2 Phi2' = K1 + K2), so one ridge on stacked blocks solves it.
    """

    def __init__(self, lam=1e-2, gf=1.0, ell=40.0, m=600, mode="product", seed=0, eig_floor=1e-10):
        self.lam, self.gf, self.ell, self.m, self.mode, self.seed, self.floor = lam, gf, ell, m, mode, seed, eig_floor

    def _scaled(self, Z):
        xf, xy = Z[:, :-2], Z[:, -2:]
        if self.mode == "product":
            return [np.hstack([np.sqrt(self.g_f_) * xf, xy / (np.sqrt(2) * self.ell)])]
        return [np.sqrt(self.g_f_) * xf, xy / (np.sqrt(2) * self.ell), xy / (np.sqrt(2) * 4 * self.ell)]

    def _phi_blocks(self, Z, chunk=40000):
        blocks = self._scaled(np.asarray(Z, float))
        outs = []
        for B, L, T in zip(blocks, self.L_, self.T_):
            outs.append(np.vstack([rbf(B[i:i + chunk], L, 1.0) @ T for i in range(0, len(B), chunk)]))
        return outs

    def fit(self, Z, y, w=None):
        Z, y = np.asarray(Z, float), np.asarray(y, float)
        rng = np.random.default_rng(self.seed)
        self.g_f_ = self.gf * median_gamma(Z[:, :-2], rng)
        self.L_, self.T_ = [], []
        for B in self._scaled(Z):
            L = B[rng.choice(len(B), min(self.m, len(B)), replace=False)]
            e, U = np.linalg.eigh(rbf(L, L, 1.0))
            keep = e > self.floor * e.max()
            self.L_.append(L)
            self.T_.append(U[:, keep] / np.sqrt(e[keep]))
        blocks = self._phi_blocks(Z)
        self.sizes_ = [b.shape[1] for b in blocks]
        self.fit_ = R.ridge_fit(np.hstack(blocks), y, self.lam, w)
        return self

    def predict(self, Z):
        return np.hstack(self._phi_blocks(Z)) @ self.fit_["coef"] + self.fit_["intercept"]

    def parts(self, Z):
        """Additive mode: exact split {baseline, feature_surface, spatial_surface} adding to predict(Z)."""
        blocks = self._phi_blocks(Z)
        cs = np.split(self.fit_["coef"], np.cumsum(self.sizes_)[:-1])
        mx = np.split(self.fit_["x_mean"], np.cumsum(self.sizes_)[:-1])
        contrib = [(b - m) @ c for b, m, c in zip(blocks, mx, cs)]
        return {"baseline": np.full(len(Z), self.fit_["y_mean"]), "feature_surface": contrib[0], "spatial_surface": sum(contrib[1:])}
