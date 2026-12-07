"""Turns an evaluation run directory (data/final/maths, data/final/maths_vs_ml) into the JSON the client reads.

The schema matches client/public/data/maths_results.json, so the Evaluation page works from the file alone or from the server.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

STAGES = {"cv": "Outer cross-validation", "frozen": "Frozen strip (scored once)", "hills_to_plains": "Hills to plains", "plains_to_hills": "Plains to hills"}
TECH_META = {
 "raw": {
  "group": "baseline",
  "description": "No correction: the CartoDEM as supplied."
 },
 "median_shift": {
  "group": "baseline",
  "description": "Subtract one constant, the median training error."
 },
 "idw": {
  "group": "interp",
  "description": "Inverse-distance weighting of nearby errors."
 },
 "nearest": {
  "group": "interp",
  "description": "Error of the nearest training point."
 },
 "linear": {
  "group": "interp",
  "description": "Linear interpolation of the error surface."
 },
 "cubic": {
  "group": "interp",
  "description": "Cubic interpolation of the error surface."
 },
 "spline": {
  "group": "interp",
  "description": "Thin-plate spline interpolation of the error surface."
 },
 "kriging_ok": {
  "group": "interp",
  "description": "Ordinary kriging with a fitted variogram."
 },
 "nuth_kaab": {
  "group": "physics",
  "description": "Co-registration model: shift plus a slope-aspect term."
 },
 "physics": {
  "group": "physics",
  "description": "Levenberg-Marquardt fit of shift, slope-aspect and canopy terms, with noise-weighted Huber reweighting."
 },
 "ridge": {
  "group": "residual",
  "description": "Ridge regression of the error on terrain, optical and radar features (Cholesky/SVD solve)."
 },
 "huber": {
  "group": "residual",
  "description": "Robust regression by iteratively reweighted least squares."
 },
 "lasso": {
  "group": "residual",
  "description": "L1-penalised regression by coordinate descent."
 },
 "kernel_ridge": {
  "group": "residual",
  "description": "Kernel ridge with a Nystrom approximation (300 landmarks)."
 },
 "kernel_xy": {
  "group": "residual",
  "description": "Kernel ridge on features and position with separate length scales (product kernel): the feature response changes with place."
 },
 "additive_xy": {
  "group": "residual",
  "description": "Kernel ridge with a feature surface plus a multi-scale spatial surface added together; splits exactly into the two parts."
 },
 "kernel_xy_kriging": {
  "group": "residual",
  "description": "kernel_xy, then kriging of what is left, with the shrink rule of reg_kriging."
 },
 "physics_ridge": {
  "group": "residual",
  "description": "Physics terms first, then ridge on what the physics leaves over."
 },
 "reg_kriging": {
  "group": "residual",
  "description": "Physics + ridge, then kriging of the remaining residual, scaled by a data-driven shrink factor."
 },
 "datum_rk": {
  "group": "residual",
  "description": "Copernicus-minus-CartoDEM difference with a smooth datum tilt, terrain and vegetation, weighted by laser-height quality, then kriging of the leftovers (added after the first evaluation run)."
 }
}


def _f(v, nd=3):
    return None if v is None or (isinstance(v, float) and not np.isfinite(v)) else round(float(v), nd)


def _seconds_per_fold(run: Path) -> dict:
    p = run / "model_info.json"
    if not p.exists():
        return {}
    df = pd.DataFrame(json.loads(p.read_text(encoding="utf-8")))
    return df.groupby("technique")["seconds"].mean().round(1).to_dict()


def build_results(run: Path, rows_total: int | None = None, outliers_pct: float | None = None, strips: list[dict] | None = None) -> dict:
    run = Path(run)
    m = pd.read_csv(run / "metrics.csv")
    boot = pd.read_csv(run / "bootstrap.csv")
    summ = json.loads((run / "summary.json").read_text(encoding="utf-8"))
    secs = _seconds_per_fold(run)
    techs = [t for t in TECH_META if t in set(m["technique"])]
    stages = {}
    for st, label in STAGES.items():
        g = m[m["stage"] == st].sort_values("rmse")
        if g.empty:
            continue
        stages[st] = {"label": label, "n": int(g["n"].max()), "rows": [
            {"technique": r.technique, "rmse": _f(r.rmse), "red": _f(r.rmse_reduction_pct), "nmad": _f(r.nmad), "le90": _f(r.le90), "r2": _f(r.r2)} for r in g.itertuples()]}
    sig = boot.sort_values("rmse")
    out = {
        "region": "Tamil Nadu",
        "source": (f"Real golden layer, {rows_total:,} rows" + (f" ({outliers_pct:.2f}% gross outliers removed)" if outliers_pct is not None else "") if rows_total else "Real golden layer")
                  + ". Up to 40,000 training rows per fit and up to 60,000 scored rows per fold.",
        "stages": stages,
        "bootstrap": {"reference": str(boot["reference"].iloc[0]), "rows": [
            {"technique": r.technique, "rmse": _f(r.rmse), "delta": _f(r.delta_vs_reference), "lo": _f(r.delta_ci_low), "hi": _f(r.delta_ci_high), "p": _f(r.p_holm), "sig": bool(r.significantly_better)} for r in sig.itertuples()]},
        "techniques": [{"id": t, **TECH_META[t], "seconds_per_fold": secs.get(t)} for t in techs],
        "selected": summ.get("best_maths_technique"),
        "selection_rule": "Lowest pooled outer-CV RMSE among non-baseline Maths techniques. The frozen strip is not used to choose.",
        "split": {"strips": strips or []},
        "ml": None,
    }
    return out


def build_compare(run: Path) -> dict | None:
    """Maths-versus-ML payload from a --ml run directory; None if the ML arm is not in that run."""
    run = Path(run)
    if not (run / "metrics.csv").exists():
        return None
    m = pd.read_csv(run / "metrics.csv")
    ml_t = sorted(t for t in m["technique"].unique() if str(t).startswith("ml_"))
    if not ml_t:
        return None
    summ = json.loads((run / "summary.json").read_text(encoding="utf-8"))
    res = {"metrics": m, "best_maths_technique": summ.get("best_maths_technique"), "best_ml_technique": summ.get("best_ml_technique")}
    for k in ("timing", "interval_coverage"):
        if (run / f"{k}.csv").exists():
            res[k] = pd.read_csv(run / f"{k}.csv")
    from ghats_dem.ml.verdict import verdict
    v = verdict(res, [])
    stages = {}
    for st in STAGES:
        g = m[(m["stage"] == st) & m["technique"].isin(ml_t)].sort_values("rmse")
        if len(g):
            stages[st] = {"rows": [{"technique": r.technique, "rmse": _f(r.rmse), "red": _f(r.rmse_reduction_pct), "nmad": _f(r.nmad), "le90": _f(r.le90), "r2": _f(r.r2)} for r in g.itertuples()]}
    timing = None
    if "timing" in res:
        t = res["timing"].set_index("technique")
        mt, mlt = res["best_maths_technique"], res["best_ml_technique"]
        if mt in t.index and mlt in t.index:
            timing = {"maths": _f(t.loc[mt, "fit_s"] + t.loc[mt, "predict_s"], 1), "ml": _f(t.loc[mlt, "fit_s"] + t.loc[mlt, "predict_s"], 1)}
    return {"maths_contender": res["best_maths_technique"], "ml_contender": res["best_ml_technique"], "timing": timing,
            "verdict": v.to_dict("records") if len(v) else [], "ml": {"stages": stages}}
