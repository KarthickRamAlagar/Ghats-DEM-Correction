"""MLModel: gradient boosting, random forest and a small neural net, run through EXACTLY the same protocol as MathModel.

Same inputs (selection.candidate_columns -> screen -> impute -> standardise -> VIF filter), same training subsample (max_train),
same inner 4-fold block CV with a 5 km buffer for hyper-parameter tuning (training rows only), same split-conformal intervals,
same outer strips. It inherits MathModel so nothing in the protocol can differ by accident.

  ml_gbm      HistGradientBoostingRegressor                       terrain/optical/radar features only (same inputs as the Maths models)
  ml_gbm_xy   same + sinusoidal x, y coordinates                  the strongest realistic ML (can learn spatial structure, like kriging)
  ml_rf       RandomForestRegressor
  ml_mlp      MLPRegressor (2 hidden layers, early stopping)

Each fitted model records fit_seconds, tuning_seconds and the number of model fits in the tuning grid.
"""
from __future__ import annotations

import time

import numpy as np

from ghats_dem.maths import selection
from ghats_dem.maths.linalg import Standardizer
from ghats_dem.maths.model import MathModel

ML_TECHNIQUES = ("ml_gbm", "ml_gbm_xy", "ml_rf", "ml_mlp")

GRID = {
    "ml_gbm": [{"learning_rate": lr, "max_leaf_nodes": ml, "min_samples_leaf": 50, "max_iter": 300} for lr in (0.05, 0.1) for ml in (15, 31)],
    "ml_rf": [{"min_samples_leaf": msl, "max_features": mf} for msl in (5, 20, 50) for mf in (0.33, 0.7)],
    "ml_mlp": [{"hidden": h, "alpha": a} for h in ((64, 64), (128, 64)) for a in (1e-4, 1e-2)],
}
GRID["ml_gbm_xy"] = GRID["ml_gbm"]


def _make(t, hp, seed):
    from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
    from sklearn.neural_network import MLPRegressor
    if t in ("ml_gbm", "ml_gbm_xy"):
        return HistGradientBoostingRegressor(learning_rate=hp["learning_rate"], max_leaf_nodes=hp["max_leaf_nodes"], min_samples_leaf=hp["min_samples_leaf"],
                                             max_iter=hp["max_iter"], random_state=seed)
    if t == "ml_rf":
        return RandomForestRegressor(n_estimators=150, min_samples_leaf=hp["min_samples_leaf"], max_features=hp["max_features"], max_samples=0.5, n_jobs=-1, random_state=seed)
    if t == "ml_mlp":
        return MLPRegressor(hidden_layer_sizes=tuple(hp["hidden"]), alpha=hp["alpha"], early_stopping=True, max_iter=200, random_state=seed)
    raise ValueError(t)


class MLModel(MathModel):
    def __init__(self, technique: str, **kw):
        if technique not in ML_TECHNIQUES:
            raise ValueError(f"unknown ML technique {technique}; choose from {ML_TECHNIQUES}")
        super().__init__("raw", **kw)
        self.t = technique
        self.diag["fit_seconds"] = 0.0

    def _X(self, d, xy, fit):
        Xs = self._prep_fit(d) if fit else self._prep_apply(d)
        if self.t == "ml_gbm_xy":
            if fit:
                self._xysd = Standardizer().fit(xy)
            Xs = np.column_stack([Xs, self._xysd.transform(xy)])
        return Xs

    def _core_fit(self, d, y, xy, bxy, tune: bool):
        t0 = time.time()
        X = self._X(d, xy, fit=tune)
        if tune:
            folds = selection.inner_block_folds(xy, bxy, self.n_inner, self.buffer_km, self.seed)
            grid, scores = GRID[self.t], []
            for hp in grid:
                se, n = 0.0, 0
                for tr, va in folds:
                    m = _make(self.t, hp, self.seed).fit(X[tr], y[tr])
                    se += float(((y[va] - m.predict(X[va])) ** 2).sum())
                    n += len(va)
                scores.append(float(np.sqrt(se / n)))
            self.hp = grid[int(np.argmin(scores))]
            self.diag.setdefault("tuning", {})[self.t] = {"grid": grid, "inner_rmse": scores, "chosen": self.hp}
            self.diag["tuning_seconds"] = round(time.time() - t0, 2)
            self.diag["tuning_model_fits"] = len(grid) * len(folds)
        model = _make(self.t, self.hp, self.seed).fit(X, y)
        if tune:
            self.diag["fit_seconds"] = round(time.time() - t0, 2)
        return {"model": model}

    def _core_predict(self, S, d, xy):
        return {"ml_prediction": S["model"].predict(self._X(d, xy, fit=False))}
