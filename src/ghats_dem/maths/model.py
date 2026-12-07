"""MathModel: one object per technique, same interface for all:  fit(df) -> predict(df) / contributions(df) / predict_interval(df) / info().

Target: elevation_error_signed = elevation_ref - raw_z.   Corrected DEM = raw_z + predict(df).

Techniques (no machine learning: closed forms, Levenberg-Marquardt, IRLS, coordinate descent, kriging):
  raw, median_shift, idw, nearest, linear, cubic, spline, kriging_ok     baselines (baselines.py)
  nuth_kaab        horizontal shift + vertical offset              error = dx*gx + dy*gy + dz
  physics          nuth_kaab + canopy bias                         ... - f*canopy_h,  noise sd = a + b*tan(slope) as weights
  ridge            L2 on standardised features, closed form        lambda by inner block CV
  huber            Huber IRLS + L2                                 robust to outliers
  lasso            L1 coordinate descent                           sparse, feature selection (inside folds)
  kernel_ridge     RBF kernel ridge, Nystrom landmarks, Cholesky   non-linear
  physics_ridge    physics, then ridge on what the physics leaves  (ablation of the full model)
  reg_kriging      physics + ridge trend + kriging of the remaining residuals  (the full maths model)
  kernel_xy        RBF kernel ridge on features AND position, separate length scales (product kernel: the feature response changes with place)
  additive_xy      kernel ridge with k = k_features + k_position(ell) + k_position(4 ell): a feature surface plus a multi-scale spatial surface, exactly splittable
  kernel_xy_kriging  kernel_xy, then kriging of what is left, with the same shrink rule as reg_kriging
Intervals: split-conformal by terrain(slope) x roughness group (conformal.py), calibrated on held-out blocks.
Everything is fitted on the rows given to fit(); nothing outside them is looked at (no leakage into outer test strips).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ghats_dem.geo import sinusoidal_km
from ghats_dem.maths import baselines, kriging, selection
from ghats_dem.maths import huber as H
from ghats_dem.maths import lasso as L
from ghats_dem.maths import physics as P
from ghats_dem.maths import ridge as R
from ghats_dem.maths.conformal import GroupConformal
from ghats_dem.maths.kernel import NystromKRR, NystromXY
from ghats_dem.maths.linalg import Standardizer
from ghats_dem.processing.features import feature_group
from ghats_dem.splits import block_ids

TARGET = "elevation_error_signed"
BASELINES = ("raw", "median_shift", "idw", "nearest", "linear", "cubic", "spline", "kriging_ok")
PHYSICS = ("nuth_kaab", "physics")
FEATURE_MODELS = ("ridge", "huber", "lasso", "kernel_ridge")
COMPOSITE = ("physics_ridge", "reg_kriging")
XY_MODELS = ("kernel_xy", "additive_xy", "kernel_xy_kriging")      # use position inside the model (not only through kriging of leftovers)
DATUM = ("datum_rk",)       # second-DEM difference + smooth datum tilt + terrain/vegetation, label-noise weighted, then kriging of the leftovers
ALL_FEATURE = FEATURE_MODELS + XY_MODELS + DATUM
KERNEL_KINDS = ("kernel", "kernel_xy", "additive_xy")
KIND = {"datum_rk": "ridge", "kernel_ridge": "kernel", "kernel_xy": "kernel_xy", "kernel_xy_kriging": "kernel_xy", "additive_xy": "additive_xy"}
KRIGED = ("reg_kriging", "kernel_xy_kriging", "datum_rk")
TECHNIQUES = BASELINES + PHYSICS + FEATURE_MODELS + COMPOSITE + XY_MODELS + DATUM

GRID = {
    "ridge": [{"lam": float(l)} for l in np.logspace(-5, 0, 11)],
    "huber": [{"lam": float(l)} for l in np.logspace(-5, -1, 5)],
    "kernel": [{"lam": l, "gf": g} for l in (1e-4, 1e-3, 1e-2) for g in (0.5, 1.0, 2.0, 4.0)],
    "kernel_xy": [{"lam": l, "gf": g, "ell": e} for l in (1e-3, 1e-2) for g in (0.25, 1.0) for e in (15.0, 40.0, 100.0)],
    "additive_xy": [{"lam": l, "gf": g, "ell": e} for l in (1e-3, 1e-2) for g in (0.25, 1.0) for e in (10.0, 25.0, 60.0)],
}


def _col(df, name, default=0.0):
    return np.nan_to_num(pd.to_numeric(df[name], errors="coerce").to_numpy(float), nan=default) if name in df else np.full(len(df), default)


def _phys_inputs(df):
    gx, gy, hc = _col(df, "grad_east"), _col(df, "grad_north"), _col(df, "canopy_h")
    ts = _col(df, "tan_slope") if "tan_slope" in df else np.tan(np.radians(_col(df, "slope_deg")))
    return gx, gy, hc, ts


FX_GROUP = {"fx_cm": "two_dems", "fx_x": "datum", "fx_y": "datum", "fx_logz": "terrain", "fx_logslope": "terrain", "fx_logtri": "terrain",
            "fx_tree": "land_cover", "fx_canopy": "canopy", "fx_ndvi": "optical", "fx_fab": "two_dems", "fx_aw": "two_dems", "fx_nasa": "two_dems"}
EXTRA_DEMS = {"fx_fab": "fab_z", "fx_aw": "aw_z", "fx_nasa": "nasa_z"}     # optional more independent heights (scripts/fetch_dems_extra.py): used only when the golden dataset has them
RAW_INPUTS = ("cop_z", "raw_z", "tan_slope", "tri", "wc_tree_frac", "canopy_h", "ndvi")   # what the server form asks for (lat/lon come from the map click)


def _num(df, name):
    return pd.to_numeric(df[name], errors="coerce").to_numpy(float) if name in df else np.full(len(df), np.nan)


def raw_inputs(prep_cols) -> list[str]:
    """Raw columns the server form must ask for: the fixed ones plus any extra DEM that was used in fitting."""
    return list(RAW_INPUTS) + [EXTRA_DEMS[c] for c in prep_cols if c in EXTRA_DEMS]


def fusion_frame(df: pd.DataFrame, cols=None) -> pd.DataFrame:
    """Inputs of datum_rk, all computed from columns every golden row (and every map click) already has.
    fx_cm   second DEM (Copernicus GLO-30) minus CartoDEM. It holds the real disagreement between the two DEMs PLUS the smooth geoid/datum surface.
    fx_x/y  position in sinusoidal km / 100. With fx_cm in the same linear model they remove that smooth datum surface (a tilted plane over Tamil Nadu),
            so what is left of fx_cm is the real DEM disagreement.
    fx_fab/fx_aw/fx_nasa  FABDEM, AW3D30, NASADEM minus CartoDEM, only when those columns exist (more independent measurements of the same ground).
    The rest: log height, log slope, log ruggedness, tree share, canopy height, NDVI (log-scaled so a few steep or rugged points cannot dominate).
    cols=None (fitting): optional DEM columns are kept when at least half the rows have them. cols=[...] (predicting): exactly those columns, missing ones NaN."""
    x, y = sinusoidal_km(_num(df, "longitude"), _num(df, "latitude"))
    rz = _num(df, "raw_z")
    cm = _num(df, "cop_z") - rz
    if np.isnan(cm).all() and "cop_minus_carto" in df:
        cm = _num(df, "cop_minus_carto")
    ts = _num(df, "tan_slope")
    if np.isnan(ts).all() and "slope_deg" in df:
        ts = np.tan(np.radians(_num(df, "slope_deg")))
    A = pd.DataFrame({"fx_cm": cm, "fx_x": x / 100.0, "fx_y": y / 100.0, "fx_logz": np.log1p(np.clip(rz + 100.0, 0, None)),
                      "fx_logslope": np.log(np.clip(ts, 0, None) + 1e-3), "fx_logtri": np.log(np.clip(_num(df, "tri"), 0, None) + 0.1),
                      "fx_tree": _num(df, "wc_tree_frac"), "fx_canopy": _num(df, "canopy_h"), "fx_ndvi": _num(df, "ndvi"),
                      **{k: _num(df, c) - rz for k, c in EXTRA_DEMS.items()}})
    if cols is not None:
        return A.reindex(columns=list(cols))
    return A[[c for c in A if c not in EXTRA_DEMS or A[c].notna().mean() >= 0.5]]


def label_noise_weights(df: pd.DataFrame) -> np.ndarray:
    """Training weights from the ICESat-2 ATL08 height uncertainty u of each point: w = 1/(0.3^2 + u^2), scaled to median 1, clipped to [0.1, 10].
    A noisy laser height teaches less than a clean one. Used for fitting only; prediction never needs it."""
    if "h_te_uncertainty" not in df:
        return np.ones(len(df))
    u = np.clip(np.nan_to_num(_num(df, "h_te_uncertainty"), nan=1.0), 0.0, 5.0)
    w = 1.0 / (0.09 + u**2)
    return np.clip(w / np.median(w), 0.1, 10.0)


def _fit_stage(kind, Xs, t, w, hp, seed=0):
    if kind == "ridge":
        f = R.ridge_fit(Xs, t, hp["lam"], w)
        return {"kind": kind, "coef": f["coef"], "my": f["y_mean"], "mx": f["x_mean"], "fit": f}
    if kind == "huber":
        f = H.huber_fit(Xs, t, hp["lam"], w)
        return {"kind": kind, "coef": f["coef"], "my": f["y_mean"], "mx": f["x_mean"], "fit": f}
    if kind == "lasso":
        f = L.lasso_fit(Xs, t, hp["lam"], w)
        return {"kind": kind, "coef": f["coef"], "my": f["y_mean"], "mx": f["x_mean"], "fit": f}
    if kind == "kernel":
        m = NystromKRR(lam=hp["lam"], n_landmarks=300, gamma_factor=hp["gf"], seed=seed).fit(Xs, t - np.average(t, weights=w), w)
        return {"kind": kind, "model": m, "mean": float(np.average(t, weights=w))}
    if kind in ("kernel_xy", "additive_xy"):
        m = NystromXY(lam=hp["lam"], gf=hp["gf"], ell=hp["ell"], m=hp.get("m", 600), mode="product" if kind == "kernel_xy" else "additive", seed=seed).fit(
            Xs, t - np.average(t, weights=w), w)
        return {"kind": kind, "model": m, "mean": float(np.average(t, weights=w))}
    raise ValueError(kind)


def _pred_stage(st, Xs):
    if st["kind"] in KERNEL_KINDS:
        return st["model"].predict(Xs) + st["mean"]
    return st["my"] + (Xs - st["mx"]) @ st["coef"]


class MathModel:
    def __init__(self, technique: str, seed: int = 0, max_train: int = 40000, n_inner: int = 4, buffer_km: float = 5.0, alpha: float = 0.10,
                 intervals: bool = True, weights: bool = True, vif_max: float = 20.0, max_krig: int = 30000):
        if technique not in TECHNIQUES:
            raise ValueError(f"unknown technique {technique}; choose from {TECHNIQUES}")
        self.t, self.seed, self.max_train, self.n_inner, self.buffer_km = technique, seed, max_train, n_inner, buffer_km
        self.alpha, self.intervals, self.weights, self.vif_max, self.max_krig = alpha, intervals, weights, vif_max, max_krig
        self.diag: dict = {}

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _xy(df):
        x, y = sinusoidal_km(df["longitude"].to_numpy(), df["latitude"].to_numpy())
        return np.column_stack([x, y])

    def _prep_fit(self, d):
        if self.t in DATUM:
            A = fusion_frame(d)
            if A["fx_cm"].isna().all():
                raise ValueError("datum_rk needs cop_z (Copernicus GLO-30 height) or cop_minus_carto in the golden dataset")
            cols = list(A.columns)
            fill = np.nanmedian(A.to_numpy(), axis=0)
            X = np.where(np.isnan(A.to_numpy()), fill, A.to_numpy())
            sd = Standardizer().fit(X)
            self.prep = {"cols": cols, "fill": fill, "sd": sd}
            self.diag["features"] = {"kept": cols, "dropped_screen": {}, "dropped_vif": [], **selection.rank_report(sd.transform(X))}
            return sd.transform(X)
        cols, dropped = selection.screen(d, selection.candidate_columns(d))
        fill = selection.impute_values(d, cols)
        X = selection.matrix(d, cols, fill)
        sd = Standardizer().fit(X)
        Xs = sd.transform(X)
        idx, vlog = selection.drop_collinear(Xs, cols, self.vif_max)
        self.prep = {"cols": [cols[i] for i in idx], "fill": fill[idx], "sd": Standardizer()}
        X = X[:, idx]
        self.prep["sd"].fit(X)
        Xs = self.prep["sd"].transform(X)
        self.diag["features"] = {"kept": self.prep["cols"], "dropped_screen": dropped, "dropped_vif": vlog, **selection.rank_report(Xs)}
        return Xs

    def _prep_apply(self, d):
        if self.t in DATUM:
            A = fusion_frame(d, self.prep["cols"]).to_numpy()
            return self.prep["sd"].transform(np.where(np.isnan(A), self.prep["fill"], A))
        return self.prep["sd"].transform(selection.matrix(d, self.prep["cols"], self.prep["fill"]))

    def _weights(self, d, y, ph: P.PhysicsFit | None):
        if self.t in DATUM:
            return label_noise_weights(d) if self.weights else np.ones(len(d))
        if not self.weights or ph is None:
            return np.ones(len(d))
        ts = _phys_inputs(d)[3]
        w = 1.0 / P.noise_sd(ph.noise, ts) ** 2
        w = w / np.median(w)
        return np.clip(w, 0.1, 10.0)

    # ------------------------------------------------------------------ core fit / predict
    def _tune(self, kind, Xs, w, targets, folds):
        gk = "kernel" if kind == "kernel" else kind
        if kind == "lasso":
            lams = L.lasso_path(Xs, targets[0], w, n_lams=40)["lams"]
            grid = [{"lam": float(l)} for l in lams[2::3]]
        else:
            grid = GRID[gk]
        scores = []
        for hp in grid:
            se, n = 0.0, 0
            for (tr, va), t in zip(folds, targets):
                st = _fit_stage(kind, Xs[tr], t[tr], w[tr], hp, self.seed)
                se += float(((t[va] - _pred_stage(st, Xs[va])) ** 2).sum())
                n += len(va)
            scores.append(float(np.sqrt(se / n)))
        j = int(np.argmin(scores))
        self.diag.setdefault("tuning", {})[kind] = {"grid": grid, "inner_rmse": scores, "chosen": grid[j]}
        return grid[j]

    def _core_fit(self, d, y, xy, bxy, tune: bool):
        t = self.t
        S: dict = {}
        use_phys = t in PHYSICS or t in COMPOSITE or (self.weights and t in ALL_FEATURE and t not in DATUM)
        gx, gy, hc, ts = _phys_inputs(d)
        ph = None
        if use_phys:
            ph = P.fit_physics(gx, gy, hc, ts, y, use_canopy=(t != "nuth_kaab"))
            S["phys"] = ph
        if t in BASELINES:
            keep = np.arange(len(d))
            if len(keep) > self.max_krig:
                keep = np.random.default_rng(self.seed).choice(len(d), self.max_krig, replace=False)
            S["xy"], S["e"] = xy[keep], y[keep]
            if t == "median_shift":
                S["median"] = float(np.median(y))
            if t == "kriging_ok":
                _, vg = baselines.kriging(S["xy"], S["e"], S["xy"][:5])
                S["vg"] = vg
                self.diag["variogram"] = {k: v for k, v in vg.items() if k != "all"}
            return S
        if t in PHYSICS:
            return S
        # feature stages
        Xs = self._prep_fit(d) if tune else self._prep_apply(d)
        w = self._weights(d, y, ph if t in ALL_FEATURE else None) if t in ALL_FEATURE else np.ones(len(d))
        if t in ALL_FEATURE:
            kind = KIND.get(t, t)
            target = y
        else:
            kind = "ridge"
            target = y - P.predict_physics(ph, gx, gy, hc)
            w = self._weights(d, y, ph)
        if kind in ("kernel_xy", "additive_xy"):
            Xs = np.hstack([Xs, xy])                         # position rides as the last two columns
        if tune:
            folds = selection.inner_block_folds(xy, bxy, self.n_inner, self.buffer_km, self.seed)
            self._folds = folds
            if t in COMPOSITE:     # physics refitted inside each fold so the ridge never sees an in-sample physics fit of its own validation rows
                targets = []
                for tr, va in folds:
                    pf = P.fit_physics(gx[tr], gy[tr], hc[tr], ts[tr], y[tr])
                    targets.append(y - P.predict_physics(pf, gx, gy, hc))
            else:
                targets = [target] * len(folds)
            if kind in KERNEL_KINDS and len(d) > 15000:        # tune on a subsample, fit on everything
                sub = np.random.default_rng(self.seed).choice(len(d), 15000, replace=False)
                inv = -np.ones(len(d), int)
                inv[sub] = np.arange(15000)
                f2 = [(inv[tr][inv[tr] >= 0], inv[va][inv[va] >= 0]) for tr, va in folds]
                self.hp = self._tune(kind, Xs[sub], w[sub], [x[sub] for x in targets], f2)
            else:
                self.hp = self._tune(kind, Xs, w, targets, folds)
        S["stage"] = _fit_stage(kind, Xs, target, w, self.hp, self.seed)
        S["w_train"] = w
        if t in KRIGED:
            res = target - _pred_stage(S["stage"], Xs)
            keep = np.arange(len(d))
            if len(keep) > self.max_krig:
                keep = np.random.default_rng(self.seed + 1).choice(len(d), self.max_krig, replace=False)
            mu = float(res[keep].mean())
            emp = kriging.empirical_variogram(xy[keep], res[keep] - mu, 60.0)
            vg = kriging.fit_variogram(emp)
            S.update({"kxy": xy[keep], "kres": res[keep] - mu, "kmu": mu, "vg": vg})
            if tune:
                self.kshrink = self._kriging_shrink(xy, res - mu, vg)
            S["kshrink"] = self.kshrink
            self.diag["variogram"] = {k: v for k, v in vg.items() if k != "all"}
        return S

    def _kriging_shrink(self, xy, res, vg, n_val: int = 4000) -> float:
        """s in [0,1] minimising sum (res - s*kriged)^2 over the inner block folds (closed form s = <res,k>/<k,k>): kriging can only be switched off, not hurt."""
        ks, rs = [], []
        rng = np.random.default_rng(self.seed + 3)
        for tr, va in self._folds:
            va = va if len(va) <= n_val else rng.choice(va, n_val, replace=False)
            tr = tr if len(tr) <= self.max_krig else rng.choice(tr, self.max_krig, replace=False)
            k = kriging.ordinary_kriging(xy[tr], res[tr] - res[tr].mean(), xy[va], vg, max_dist_km=3 * vg["range_km"])[0]
            ks.append(k)
            rs.append(res[va])
        k, r = np.concatenate(ks), np.concatenate(rs)
        den = float(k @ k)
        s_hat = float(k @ r) / den if den > 0 else 0.0
        se = float(np.sqrt(np.sum(k**2 * (r - s_hat * k) ** 2))) / den if den > 0 else 0.0      # sandwich standard error of s_hat
        s = float(np.clip(s_hat - 1.64 * se, 0.0, 1.0))                                           # lower 95 % bound: kriging stays on only if its gain is real
        self.diag["kriging_shrink"] = s
        self.diag["kriging_shrink_raw"] = {"s_hat": s_hat, "se": se}
        return s

    def _core_predict(self, S, d, xy) -> dict:
        t = self.t
        n = len(d)
        parts: dict[str, np.ndarray] = {}
        gx, gy, hc, _ = _phys_inputs(d)
        if t == "raw":
            parts["no_correction"] = np.zeros(n)
        elif t == "median_shift":
            parts["constant_shift"] = np.full(n, S["median"])
        elif t in BASELINES:
            name = "kriging" if t == "kriging_ok" else t
            kw = {"max_lag_km": 60.0} if name == "kriging" else {}
            if name == "kriging":
                kk = kriging.ordinary_kriging(S["xy"], S["e"] - S["e"].mean(), xy, S["vg"], max_dist_km=3 * S["vg"]["range_km"])[0] + S["e"].mean()
                parts["spatial_interpolation"] = kk
            else:
                parts["spatial_interpolation"] = baselines.predict_baseline(name, S["xy"], S["e"], xy, **kw)
            lo, hi = np.quantile(S["e"], [0.005, 0.995])           # thin-plate splines and cubics extrapolate wildly: stay inside the training range
            parts["spatial_interpolation"] = np.clip(parts["spatial_interpolation"], lo, hi)
        elif t in PHYSICS:
            parts.update(P.physics_terms(S["phys"], gx, gy, hc))
        else:
            if t in COMPOSITE:
                parts.update(P.physics_terms(S["phys"], gx, gy, hc))
            Xs = self._prep_apply(d)
            st = S["stage"]
            if st["kind"] in ("kernel_xy", "additive_xy"):
                Xs = np.hstack([Xs, xy])
            if st["kind"] == "additive_xy":
                pp = st["model"].parts(Xs)
                parts["baseline"] = pp["baseline"] + st["mean"]
                parts["feature_surface"] = pp["feature_surface"]
                parts["spatial_surface"] = pp["spatial_surface"]
            elif st["kind"] in KERNEL_KINDS:
                parts["kernel_nonlinear"] = _pred_stage(st, Xs)
            else:
                parts["baseline"] = np.full(n, st["my"])
                contrib = (Xs - st["mx"]) * st["coef"]
                groups = {}
                for j, c in enumerate(self.prep["cols"]):
                    groups.setdefault(FX_GROUP.get(c) or feature_group(c), []).append(j)
                for g, js in groups.items():
                    parts[f"{g}_features"] = contrib[:, js].sum(1)
            if t in KRIGED:
                kk = kriging.ordinary_kriging(S["kxy"], S["kres"], xy, S["vg"], max_dist_km=3 * S["vg"]["range_km"])[0]
                parts["spatial_residual_kriging"] = S["kshrink"] * kk + S["kmu"]
        return parts

    # ------------------------------------------------------------------ public API
    def fit(self, df: pd.DataFrame) -> "MathModel":
        df = df.reset_index(drop=True)
        if len(df) > self.max_train:
            df = df.iloc[np.sort(np.random.default_rng(self.seed).choice(len(df), self.max_train, replace=False))].reset_index(drop=True)
        y = df[TARGET].to_numpy(float)
        xy = self._xy(df)
        bx, by = block_ids(df["longitude"].to_numpy(), df["latitude"].to_numpy(), 10.0)
        bxy = np.column_stack([bx, by])
        self.state = self._core_fit(df, y, xy, bxy, tune=True)
        self.diag["n_train"] = int(len(df))
        if self.t == "ridge":
            self.diag["solver_check"] = self._solver_check(df, y)
        self.conf = None
        if self.intervals:
            self._calibrate(df, y, xy, bxy)
        return self

    def _calibrate(self, df, y, xy, bxy, frac: float = 0.2):
        keys = pd.factorize(pd.Series(map(tuple, bxy)))[0]
        rng = np.random.default_rng(self.seed + 7)
        cal_blocks = rng.permutation(keys.max() + 1)[: max(1, int(frac * (keys.max() + 1)))]
        cal = np.isin(keys, cal_blocks)
        from scipy.spatial import cKDTree
        tr = np.where(~cal)[0]
        dist, _ = cKDTree(xy[cal]).query(xy[tr], k=1, distance_upper_bound=self.buffer_km)
        tr = tr[~np.isfinite(dist)]
        if cal.sum() < 200 or len(tr) < 200:
            return
        full_state, full_prep = self.state, getattr(self, "prep", None)
        d_tr = df.iloc[tr].reset_index(drop=True)
        S = self._core_fit(d_tr, y[tr], xy[tr], bxy[tr], tune=False) if self.t not in ALL_FEATURE + COMPOSITE else self._core_fit_notune(d_tr, y[tr], xy[tr])
        dc = df.iloc[np.where(cal)[0]].reset_index(drop=True)
        pred = sum(self._core_predict(S, dc, xy[cal]).values())
        res = y[cal] - pred
        rough = _col(dc, "relief_5x5") if "relief_5x5" in dc else _col(dc, "tri")
        self.conf = GroupConformal(alpha=self.alpha).fit(_col(dc, "slope_deg"), rough, res)
        self.state, self.prep = full_state, full_prep
        self.diag["conformal"] = self.conf.table().to_dict("records")
        self.diag["conformal_n_calibration"] = int(cal.sum())

    def _core_fit_notune(self, d, y, xy):
        return self._core_fit(d, y, xy, None, tune=False)

    def predict_parts(self, df: pd.DataFrame) -> dict:
        df = df.reset_index(drop=True)
        return self._core_predict(self.state, df, self._xy(df))

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        return np.sum(list(self.predict_parts(df).values()), axis=0)

    def contributions(self, df: pd.DataFrame) -> pd.DataFrame:
        """Exact additive breakdown of the prediction (columns sum to predict(df))."""
        return pd.DataFrame(self.predict_parts(df))

    def predict_interval(self, df: pd.DataFrame, level: float | None = None) -> tuple[np.ndarray, np.ndarray]:
        if self.conf is None:
            raise RuntimeError("fit with intervals=True (and enough rows) to get intervals")
        df = df.reset_index(drop=True)
        rough = _col(df, "relief_5x5") if "relief_5x5" in df else _col(df, "tri")
        return self.predict(df), self.conf.half_width(_col(df, "slope_deg"), rough)

    def info(self) -> dict:
        out = dict(self.diag)
        out["technique"] = self.t
        if "phys" in getattr(self, "state", {}):
            ph = self.state["phys"]
            out["physics"] = {"params": ph.params, "stderr": ph.stderr, "noise": {k: v for k, v in ph.noise.items() if not k.startswith("bin_")}, "checks": ph.checks,
                              "iterations": len(ph.history)}
        st = getattr(self, "state", {}).get("stage")
        if st and st["kind"] not in KERNEL_KINDS:
            out["coefficients"] = dict(zip(self.prep["cols"], map(float, st["coef"])))
            out["n_nonzero"] = int((np.abs(st["coef"]) > 1e-12).sum())
            out["solver"] = {k: v for k, v in st["fit"].get("info", {}).items() if not isinstance(v, (list, np.ndarray))}
        return out

    def _solver_check(self, df, y, n: int = 4000) -> dict:
        """Ridge by Cholesky, SVD, gradient descent and Newton on the same data and lambda: they must give the same coefficients."""
        Xs = self._prep_apply(df)
        idx = np.random.default_rng(self.seed).choice(len(df), min(n, len(df)), replace=False)
        X, t = Xs[idx], y[idx]
        lam = self.hp["lam"]
        a = R.ridge_fit(X, t, lam, method="cholesky")["coef"]
        b = R.ridge_fit(X, t, lam, method="svd")["coef"]
        g = R.gradient_descent(X, t, lam, max_iter=5000)
        nw = R.newton(X, t, lam)
        return {"lambda": lam, "cholesky_vs_svd": float(np.abs(a - b).max()), "gd_vs_cholesky": float(np.abs(g["coef"] - a).max()), "gd_converged": bool(g["converged"]),
                "gd_iterations": len(g["history"]) - 1, "newton_vs_cholesky": float(np.abs(nw["coef"] - a).max()), "newton_iterations": len(nw["history"]) - 1}
