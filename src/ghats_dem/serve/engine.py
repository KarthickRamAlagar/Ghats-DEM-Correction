"""MathsEngine: loads the fitted Maths model and answers one-point or many-point correction requests.

Everything here is arithmetic on the fitted model: the correction is the sum of named terms (shift, terrain, optical, ..., kriged residual),
so the explanation is exact. No SHAP and no black box.
"""
from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ghats_dem.maths.model import EXTRA_DEMS, FX_GROUP, feature_group, fusion_frame
from ghats_dem.serve import extra_dems

EXTRA_DEM_COLS = set(EXTRA_DEMS.values())

# columns the model reads besides its selected features (physics terms, intervals, kriging coordinates)
CORE_COLS = ["raw_z", "grad_east", "grad_north", "tan_slope", "slope_deg", "canopy_h", "relief_5x5", "tri", "latitude", "longitude"]
LABELS = {"shift_east": "Horizontal shift (east)", "shift_north": "Horizontal shift (north)", "vertical_offset": "Vertical offset", "canopy_bias": "Canopy bias", "constant_shift": "Constant shift", "slope_aspect_trend": "Slope-aspect trend", "canopy_offset": "Canopy offset", "baseline": "Baseline",
          "terrain_features": "Terrain", "optical_features": "Vegetation and optical", "land_cover_features": "Land cover", "two_dems_features": "Second DEM",
          "radar_features": "Radar", "canopy_features": "Canopy height", "datum_features": "Datum surface (geoid tilt)", "spatial_residual_kriging": "Spatial residual (kriging)", "kernel_nonlinear": "Nonlinear terms", "feature_surface": "Feature surface", "spatial_surface": "Spatial surface"}


class MathsEngine:
    def __init__(self, art: dict):
        self.art = art
        self.model = art["model"]
        self.medians: dict = art["medians"]
        self.q: dict = art["quantiles"]
        self.cols: list[str] = art["feature_cols"]

    @classmethod
    def load(cls, path: Path | str) -> "MathsEngine":
        return cls(joblib.load(path))

    # ------------------------------------------------------------------ inputs
    def feature_order(self) -> list[str]:
        return list(self.cols)

    def _frame(self, values: dict, lat: float | None, lon: float | None) -> pd.DataFrame:
        row = {}
        extra = [c for c in dict.fromkeys(self.cols) if c in EXTRA_DEM_COLS] if self.model.t == "datum_rk" else []
        for c in dict.fromkeys(self.cols + CORE_COLS):
            if c in extra:
                continue
            v = values.get(c)
            row[c] = float(v) if v is not None and np.isfinite(float(v)) else float(self.medians.get(c, 0.0))
        for c in extra:                                    # AW3D30 / NASADEM / FABDEM: given, else read from the cached tile, else neutral
            v = values.get(c)
            if (v is None or not np.isfinite(float(v))) and lat is not None and lon is not None:
                v = extra_dems.sample_point(c, float(lat), float(lon))
            if v is not None and np.isfinite(float(v)):
                row[c] = float(v)
            else:
                # Missing: use "the typical difference to CartoDEM", NOT the typical height. Filling the height with its median would make
                # (map - CartoDEM) hundreds of metres off at a hill and push the correction far from the truth.
                fx = [k for k, col in EXTRA_DEMS.items() if col == c][0]
                prep = self.model.prep
                row[c] = row["raw_z"] + float(prep["fill"][list(prep["cols"]).index(fx)])
        # derived terms the form may leave out: keep them consistent with the inputs actually given
        if values.get("tan_slope") is None and values.get("slope_deg") is not None:
            row["tan_slope"] = float(np.tan(np.radians(float(values["slope_deg"]))))
        c = self.art.get("centre", {"latitude": 11.0, "longitude": 78.5})
        row["latitude"] = float(lat) if lat is not None else float(c["latitude"])
        row["longitude"] = float(lon) if lon is not None else float(c["longitude"])
        return pd.DataFrame([row])

    def _outside(self, df: pd.DataFrame) -> list[str]:
        out = []
        for c in self.cols:
            lo, hi = self.q.get(c, (None, None))
            if lo is not None and not (lo <= float(df[c].iloc[0]) <= hi):
                out.append(c)
        return out

    # ------------------------------------------------------------------ correction
    def correct(self, values: dict, lat: float | None = None, lon: float | None = None) -> dict:
        df = self._frame(values, lat, lon)
        parts = {k: float(v[0]) for k, v in self.model.predict_parts(df).items()}
        located = lat is not None and lon is not None
        if not located:
            parts.pop("spatial_residual_kriging", None)      # no position, no spatial term
        pred = float(sum(parts.values()))
        half = float(self.model.predict_interval(df)[1][0]) if self.model.conf is not None else None
        outside = self._outside(df)
        v = self.art["validated"]
        res = {
            "predicted_error": round(pred, 4),
            "model_used": f"Maths engine ({self.art['technique']})",
            "is_reliable": len(outside) == 0,
            "validated_rmse": v["rmse"], "validated_mae": v.get("mae"),
            "model_version": self.art["version"],
            "contributions": {LABELS.get(k, k): round(x, 4) for k, x in parts.items()},
            "spatial_term_applied": located,
            "validated_on": "frozen strip scored once (spatial hold-out)",
        }
        if half is not None:
            res.update({"interval_lower": round(pred - half, 4), "interval_upper": round(pred + half, 4), "interval_half_width_m": round(half, 3),
                        "interval_method": "split-conformal by slope and roughness group, nominal 90%"})
        if outside:
            res["warning"] = ("These inputs lie outside the range seen in fitting (" + ", ".join(outside[:4]) + (", ..." if len(outside) > 4 else "")
                              + "). The correction is an extrapolation: treat it with caution.")
        return res

    def correct_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        """Many points at once (tiles). df needs the model's columns; returns correction and interval half width."""
        parts = self.model.predict_parts(df.reset_index(drop=True))
        pred = np.sum(list(parts.values()), axis=0)
        half = self.model.predict_interval(df.reset_index(drop=True))[1] if self.model.conf is not None else np.full(len(df), np.nan)
        return pd.DataFrame({"correction": pred, "half_width": half})

    # ------------------------------------------------------------------ explanation
    def explain(self, values: dict, lat: float | None = None, lon: float | None = None, top_k: int = 10) -> dict:
        df = self._frame(values, lat, lon)
        parts = {k: float(v[0]) for k, v in self.model.predict_parts(df).items()}
        if lat is None or lon is None:
            parts.pop("spatial_residual_kriging", None)
        st = self.model.state.get("stage")
        feats = []
        if st is not None and st["kind"] not in ("kernel", "kernel_xy", "additive_xy"):
            Xs = self.model._prep_apply(df)
            contrib = (Xs - st["mx"]) * st["coef"]
            src = fusion_frame(df, self.model.prep["cols"]) if self.model.t == "datum_rk" else df        # datum_rk reads engineered columns built from the raw inputs
            for j, c in enumerate(self.model.prep["cols"]):
                feats.append({"feature": c, "group": FX_GROUP.get(c) or feature_group(c), "value": float(src[c].iloc[0]), "contribution_m": float(contrib[0, j])})
            feats.sort(key=lambda t: -abs(t["contribution_m"]))
        return {"prediction": float(sum(parts.values())),
                "terms": [{"term": LABELS.get(k, k), "contribution_m": round(x, 4)} for k, x in parts.items()],
                "top_features": feats[:top_k],
                "note": "Terms add up exactly to the prediction. Feature contributions are standardised coefficient times the input's distance from its training mean."}

    def global_importance(self) -> dict:
        return self.art.get("global_importance", {})
