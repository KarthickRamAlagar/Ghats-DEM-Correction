"""Point filtering and dataset audit. Thresholds come from config/pipeline.yaml (never hard-coded)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ghats_dem import config


def apply_point_filters(df: pd.DataFrame, flt: dict | None = None) -> tuple[pd.DataFrame, list[dict]]:
    """Apply the ICESat-2 screening rules one by one; returns (kept points, step-by-step report)."""
    flt = flt or config.load_pipeline_cfg()["icesat2"]["filters"]
    steps: list[dict] = []
    keep = pd.Series(True, index=df.index)

    def step(name: str, cond: pd.Series, active: bool = True):
        nonlocal keep
        before = int(keep.sum())
        if active:
            keep &= cond.fillna(False)
        steps.append({"filter": name, "active": bool(active), "removed": before - int(keep.sum()), "remaining": int(keep.sum())})

    el = df["elevation_ref"]
    step("elevation range", (el >= flt["elevation_min_m"]) & (el <= flt["elevation_max_m"]))
    step("terrain_flg good", df["terrain_flg"] == flt["terrain_flg_good"], active=flt.get("terrain_flg_good") is not None and df["terrain_flg"].notna().any())
    step("h_te_uncertainty", df["h_te_uncertainty"] <= (flt["max_h_te_uncertainty_m"] or np.inf),
         active=flt.get("max_h_te_uncertainty_m") is not None and df["h_te_uncertainty"].notna().any())
    step("n_te_photons", df["n_te_photons"] >= (flt["min_n_te_photons"] or 0),
         active=flt.get("min_n_te_photons") is not None and df["n_te_photons"].notna().any())
    step("strong beams only", df["beam_strength"] == "strong",
         active=bool(flt.get("strong_beams_only")) and (df["beam_strength"] != "unknown").any())
    step("layer_flag == 0", df["layer_flag"] == 0, active=bool(flt.get("require_layer_flag_zero")) and df["layer_flag"].notna().any())
    return df[keep].copy(), steps


def flag_gross_outliers(df: pd.DataFrame, k: float = 5.0) -> pd.Series:
    """True where the error is more than k robust standard deviations (1.4826*MAD) from the median. Flag only, never deleted."""
    e = df[config.TARGET_COLUMN]
    med = e.median()
    mad = (e - med).abs().median()
    return (e - med).abs() > k * 1.4826 * max(mad, 1e-6)


def error_by_uncertainty_tier(df: pd.DataFrame, edges=(0, 1, 2, 5, 10, 20, np.inf)) -> list[dict]:
    """How the raw DEM error changes with ICESat-2's own uncertainty: lets you pick a threshold with evidence."""
    if "h_te_uncertainty" not in df or df["h_te_uncertainty"].isna().all():
        return []
    tiers = pd.cut(df["h_te_uncertainty"], bins=list(edges))
    out = []
    for tier, g in df.groupby(tiers, observed=True):
        e = g[config.TARGET_COLUMN].dropna()
        if len(e):
            out.append({"tier_m": str(tier), "n": int(len(e)), "median_error": float(e.median()),
                        "rmse": float(np.sqrt((e**2).mean())), "p90_abs": float(e.abs().quantile(0.9))})
    return out


def datum_check_by_tile(df: pd.DataFrame, max_abs: float) -> pd.DataFrame:
    """Median error per tile. A median far from zero (> max_abs metres) means a vertical-datum mismatch, not DEM error."""
    g = df.groupby("tile_id")[config.TARGET_COLUMN].agg(["count", "median"]).reset_index()
    g["suspect_datum"] = g["median"].abs() > max_abs
    return g


def audit_dataset(df: pd.DataFrame) -> dict:
    """Plain-numbers summary written to outputs/ so every later claim can be traced to it."""
    e = df[config.TARGET_COLUMN]
    feat_cols = [c for c in df.columns if c not in ("granule_id", "source_date", "region", "tile_id", "beam_strength", "ground_track", "datum_mode")]
    na = (df[feat_cols].isna().mean() * 100).round(2).sort_values(ascending=False)
    rep = {
        "rows": int(len(df)),
        "by_region": df["region"].value_counts().to_dict() if "region" in df else {},
        "by_year": df["source_year"].value_counts().sort_index().to_dict() if "source_year" in df else {},
        "target": {"mean": float(e.mean()), "median": float(e.median()), "std": float(e.std()),
                   "rmse_raw": float(np.sqrt((e**2).mean())), "mae_raw": float(e.abs().mean()),
                   "le90_empirical": float(e.abs().quantile(0.9)), "min": float(e.min()), "max": float(e.max())},
        "percent_missing_by_column": {k: float(v) for k, v in na.items() if v > 0},
        "constant_columns": [c for c in feat_cols if df[c].nunique(dropna=True) <= 1],
        "uncertainty_tiers": error_by_uncertainty_tier(df),
    }
    if "region" in df:
        rep["target_by_region"] = {r: {"n": int(len(g)), "rmse_raw": float(np.sqrt((g[config.TARGET_COLUMN] ** 2).mean())),
                                       "median": float(g[config.TARGET_COLUMN].median())} for r, g in df.groupby("region")}
    return rep
