"""All routes. Contract kept close to the earlier app so the client's pages work: same paths, same response keys, extra fields only."""
from __future__ import annotations

import json

import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import state

router = APIRouter(prefix="/api")


def _need_model():
    e = state.engine()
    if e is None:
        raise HTTPException(status_code=503, detail=f"Fitted model not found at {state.MODEL_PATH}. Run: uv run python scripts/train_final_maths.py")
    return e


@router.get("/health")
def health():
    return {"status": "ok", "model_loaded": state.engine() is not None, "results_available": state.maths_results() is not None,
            "comparison_available": state.compare_results() is not None, "golden_rows": state.golden_rows(), "region": "Tamil Nadu"}


# ---------------------------------------------------------------- evaluation data
@router.get("/maths/results")
def maths_results():
    d = state.maths_results()
    if d is None:
        raise HTTPException(status_code=404, detail="No evaluation results yet. Run scripts/run_maths_evaluation.py")
    return d


@router.get("/maths/compare")
def maths_compare():
    d = state.compare_results()
    if d is None:
        raise HTTPException(status_code=404, detail="No Maths-versus-ML run yet. Run scripts/run_maths_evaluation.py --ml --out data/final/maths_vs_ml")
    return d


# ---------------------------------------------------------------- model facts
@router.get("/model/info")
def model_info():
    e = _need_model()
    a, v = e.art, e.art["validated"]
    return {"model_version": a["version"], "algorithm": f"Maths engine: {a['technique']} (physics + ridge + kriging of residuals)" if a["technique"] == "reg_kriging" else f"Maths engine: {a['technique']}",
            "created_utc": a["created_utc"], "n_features": len(a["feature_cols"]), "training_rows": a["n_train"],
            "frozen_strip_rmse": v["rmse"], "frozen_strip_mae": v.get("mae"), "raw_dem_rmse_same_strip": v["raw_rmse"], "improvement_vs_raw_pct": v["improvement_pct"],
            "validation_design": "Five latitude strips; the frozen strip was never used for fitting, tuning or choosing the technique.",
            "known_limits": ["Only validated against ICESat-2 ground heights inside Tamil Nadu.", "Hills above 300 m are 6.6% of the data: corrections there are less certain.",
                             "Gross outliers (7% of ICESat-2 points) were removed before fitting."], "region": a["region"]}


@router.get("/model/metrics")
def model_metrics():
    return maths_results()


@router.get("/model/features")
def model_features():
    e = _need_model()
    return {"feature_order": e.feature_order(), "typical_values": {k: float(v) for k, v in e.medians.items()}}


@router.get("/model/contributions/global")
@router.get("/model/shap/global")
def global_contrib():
    return _need_model().global_importance()


class ExplainRequest(BaseModel):
    features: dict
    latitude: float | None = None
    longitude: float | None = None
    top_k: int = 10


@router.post("/model/explain")
def explain(req: ExplainRequest):
    e = _need_model()
    unknown = [k for k in req.features if k not in set(e.feature_order()) | {"raw_z", "grad_east", "grad_north", "tan_slope", "slope_deg", "canopy_h", "relief_5x5", "tri"}]
    if unknown:
        raise HTTPException(status_code=422, detail=f"unknown features: {unknown}")
    return e.explain(req.features, req.latitude, req.longitude, min(max(req.top_k, 1), 40))


# ---------------------------------------------------------------- prediction
class TechnicalRequest(BaseModel):
    feature_values: dict
    latitude: float | None = None
    longitude: float | None = None


class AreaRequest(BaseModel):
    latitude: float
    longitude: float
    year: int | None = None


@router.get("/predict/available-years")
def available_years():
    from ghats_dem import config
    tiles = list((config.DATA_INTERIM / "features").glob("features_*.tif")) if (config.DATA_INTERIM / "features").exists() else []
    return {"available_years": [], "default_year": None, "feature_tiles": len(tiles),
            "note": "Features are one stack per tile (golden layer period 2018 to 2026); no per-year rasters."}


@router.get("/predict/technical/defaults")
def technical_defaults():
    """Typical values for the input form. From the fitted model when there is one; otherwise the medians of the golden dataset, so the form still opens."""
    e = state.engine()
    if e is not None:
        return {"defaults": {k: float(v) for k, v in e.medians.items()}, "feature_order": e.feature_order(), "source": "fitted model"}
    d = state.golden_medians()
    if d is None:
        raise HTTPException(status_code=503, detail="No fitted model and no golden dataset found. Run: uv run python scripts/train_final_maths.py")
    return {"defaults": d, "feature_order": list(d), "source": "golden dataset medians (no fitted model yet: prediction needs scripts/train_final_maths.py)"}


@router.post("/predict/technical")
def predict_technical(req: TechnicalRequest):
    return _need_model().correct(req.feature_values, req.latitude, req.longitude)


def tile_for(lat: float, lon: float) -> str:
    return f"N{int(np.floor(lat)):02d}E{int(np.floor(lon)):03d}"


@router.post("/predict/area")
def predict_area(req: AreaRequest):
    import rasterio
    from ghats_dem import config
    e = _need_model()
    path = config.features_path(tile_for(req.latitude, req.longitude))
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"No feature data for tile {tile_for(req.latitude, req.longitude)}: the point is outside Tamil Nadu or the tile is not built")
    with rasterio.open(path) as src:
        r, c = src.index(req.longitude, req.latitude)
        if not (0 <= r < src.height and 0 <= c < src.width):
            raise HTTPException(status_code=400, detail="Coordinates fall outside the study area")
        names = [d or f"band{i + 1}" for i, d in enumerate(src.descriptions)]
        px = src.read(window=((r, r + 1), (c, c + 1)))[:, 0, 0]
    values = {n: (float(v) if np.isfinite(v) else None) for n, v in zip(names, px)}
    if values.get("raw_z") is None:
        raise HTTPException(status_code=400, detail="No CartoDEM height at this pixel (water or nodata)")
    out = e.correct(values, req.latitude, req.longitude)
    half = out.get("interval_half_width_m")
    risk = "Low" if half is not None and half < 3 else "Medium" if half is not None and half < 5 else "High"
    raw = values["raw_z"]
    resp = {"latitude": req.latitude, "longitude": req.longitude, "raw_elevation": raw, "predicted_correction": out["predicted_error"],
            "corrected_elevation": raw + out["predicted_error"], "risk_level": risk, "is_reliable": out["is_reliable"],
            "message": f"This area shows {risk.lower()} elevation uncertainty. The corrected height is an estimate from the Maths engine: use the interval before planning.",
            "contributions": out["contributions"], "model_version": out["model_version"]}
    for k in ("interval_lower", "interval_upper"):
        if k in out:
            resp[k] = out[k]
    if "interval_lower" in out:
        resp["corrected_interval"] = [raw + out["interval_lower"], raw + out["interval_upper"]]
    return resp


@router.post("/predict/describe-it")
def describe_it():
    """The plain-language input assistant needs a language model; it is not part of the Maths build."""
    raise HTTPException(status_code=501, detail="The text-description assistant is not available in the Maths build. Enter the feature values directly.")


@router.get("/sdg/version")
def version():
    """Code and model version printed in the footer of every PDF report. A missing piece is null, never guessed."""
    import subprocess
    from datetime import datetime, timezone
    from paths import ROOT
    def git(*a):
        try:
            return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, timeout=5).stdout.strip() or None
        except Exception:
            return None
    dirty = git("status", "--porcelain")
    e = state.engine()
    return {"git_commit": git("rev-parse", "HEAD"), "uncommitted_files": len(dirty.splitlines()) if dirty is not None else None,
            "model_version": e.art.get("version") if e else None,
            "manifest_created_utc": datetime.now(timezone.utc).isoformat()}
