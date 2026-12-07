"""Elevation Correction page: before/after maps of the corrected DEM and the per-point validation, from the Maths model.

Maps come from scripts/apply_correction_tile.py (data/final/corrected_rasters/). Images are drawn here and served from this server (no external image host).
Per-point validation uses the OUT-OF-FOLD predictions of the Maths evaluation (every point predicted by a model that never saw its latitude strip / 10 km block).
"""
from __future__ import annotations

import io
import json
import os
import threading
from functools import lru_cache

import numpy as np
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

import state
from paths import DATA_FINAL

router = APIRouter(prefix="/api/dem", tags=["dem"])
RASTERS = DATA_FINAL / "corrected_rasters"
PNG = RASTERS / "png"
WIDTH = 1400
ERROR_THRESHOLD_M = 3.0
_RENDER = threading.Lock()   # matplotlib is not thread-safe; the full-state map asks for many tiles at once
DEMO_TILE = os.environ.get("GHATS_DEMO_TILE", "N10E078")


def _tiles() -> list[str]:
    return sorted(p.stem.replace("corrected_dem_", "") for p in RASTERS.glob("corrected_dem_*.tif")) if RASTERS.exists() else []


def hillshade(z, pixel_m, azimuth=315.0, altitude=45.0):
    az, alt = np.radians(360.0 - azimuth + 90), np.radians(altitude)
    dy, dx = np.gradient(np.where(np.isfinite(z), z, np.nanmean(z)), pixel_m)
    slope, aspect = np.arctan(np.hypot(dx, dy)), np.arctan2(-dx, dy)
    return np.clip(np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect), 0, 1)


def _read(kind: str, tile: str):
    import rasterio
    p = RASTERS / f"{kind}_{tile}.tif"
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"{p.name} not found: run  uv run python scripts/apply_correction_tile.py --tile {tile}")
    with rasterio.open(p) as s:
        a = s.read(1, masked=True).astype("float32").filled(np.nan)
        return a, s.bounds, abs(s.transform.a), abs(s.transform.e)


def _png(fig) -> bytes:
    import matplotlib.pyplot as plt
    b = io.BytesIO()
    fig.savefig(b, format="png", dpi=110, bbox_inches="tight", pad_inches=0, transparent=True)
    plt.close(fig)
    return b.getvalue()


def render(kind: str, tile: str) -> bytes:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    if kind in ("raw_dem", "corrected_dem"):
        z, b, dx, dy = _read(kind, tile)
        lat = 0.5 * (b.top + b.bottom)
        pm = dy * 111_000
        img, cmap, kw = hillshade(z, pm), "gray", dict(vmin=0, vmax=1)
        img = np.where(np.isfinite(z), img, np.nan)
    elif kind == "difference":
        a, b, dx, dy = _read("raw_dem", tile)
        c, *_ = _read("corrected_dem", tile)
        img, cmap = c - a, "RdBu_r"
        lim = float(np.nanpercentile(np.abs(img), 98)) or 1.0
        kw = dict(vmin=-lim, vmax=lim)
    elif kind == "confidence":
        img, b, dx, dy = _read("confidence", tile)
        cmap, kw = "viridis", dict(vmin=0, vmax=float(np.nanpercentile(img, 98)) if np.isfinite(img).any() else 1.0)
    else:
        raise HTTPException(status_code=404, detail="unknown image kind")
    h, w = img.shape
    fig, ax = plt.subplots(figsize=(10, 10 * h / w))
    ax.imshow(img, cmap=cmap, origin="upper", interpolation="nearest", **kw)
    ax.axis("off")
    fig.tight_layout(pad=0)
    return _png(fig)


@router.get("/available-tiles")
def available_tiles():
    return {"tiles": _tiles(), "default": DEMO_TILE if DEMO_TILE in _tiles() else (_tiles() or [None])[0]}


@router.get("/available-years")
def available_years():
    return {"available_years": [], "tiles": _tiles(), "note": "The Maths build corrects one feature stack per tile, not per year."}


@router.get("/image/{kind}/{tile}.png")
def image(kind: str, tile: str):
    PNG.mkdir(parents=True, exist_ok=True)
    src = RASTERS / f"{'confidence' if kind == 'confidence' else ('corrected_dem' if kind != 'raw_dem' else 'raw_dem')}_{tile}.tif"
    out = PNG / f"{kind}_{tile}.png"
    if not out.exists() or (src.exists() and out.stat().st_mtime < src.stat().st_mtime):
        with _RENDER:
            if not out.exists() or (src.exists() and out.stat().st_mtime < src.stat().st_mtime):
                out.write_bytes(render(kind, tile))
    return FileResponse(out, media_type="image/png", headers={"Cache-Control": "no-cache"})


@router.get("/comparison/{year}")
def comparison(year: int, request: Request, tile: str | None = None):
    tiles = _tiles()
    tile = tile or (DEMO_TILE if DEMO_TILE in tiles else (tiles[0] if tiles else None))
    if not tile or tile not in tiles:
        raise HTTPException(status_code=404, detail="No corrected DEM yet: run  uv run python scripts/apply_correction_tile.py --tile N10E078")
    _, b, _, _ = _read("raw_dem", tile)
    base = str(request.base_url).rstrip("/")
    u = lambda k: f"{base}/api/dem/image/{k}/{tile}.png"
    return {"year": year, "tile": tile, "raw_dem_url": u("raw_dem"), "corrected_dem_url": u("corrected_dem"), "difference_url": u("difference"), "confidence_url": u("confidence"),
            "bounds": {"west": b.left, "south": b.bottom, "east": b.right, "north": b.top},
            "note": "Corrected DEM = CartoDEM + the Maths model's predicted error. Validated against ICESat-2 on spatially held-out latitude strips and 10 km blocks, not on the points it was fitted to."}


@lru_cache(maxsize=1)
def _oof(path_mtime: tuple):
    import pandas as pd
    from ghats_dem import config
    run = state.RUN_MATHS
    pred = pd.read_parquet(run / "predictions.parquet")
    summ = json.loads((run / "summary.json").read_text(encoding="utf-8")) if (run / "summary.json").exists() else {}
    tech = summ.get("best_maths_technique") or "reg_kriging"
    pred = pred[(pred["technique"] == tech) & (pred["stage"] == "cv")]
    cols = ["latitude", "longitude"]
    import pyarrow.parquet as pq
    if "is_gross_outlier" in pq.ParquetFile(config.GOLDEN_DATASET).schema_arrow.names:
        cols.append("is_gross_outlier")
    g = pd.read_parquet(config.GOLDEN_DATASET, columns=cols)
    if "is_gross_outlier" in g:
        g = g[~g["is_gross_outlier"].to_numpy()]
    g = g.reset_index(drop=True)
    pred = pred.assign(latitude=g["latitude"].to_numpy()[pred["row"].to_numpy()], longitude=g["longitude"].to_numpy()[pred["row"].to_numpy()])
    return pred, tech


@router.get("/error-points/{year}")
def error_points(year: int, sample_size: int = 400, south: float | None = None, west: float | None = None, north: float | None = None, east: float | None = None):
    from ghats_dem import config
    pp = state.RUN_MATHS / "predictions.parquet"
    if not pp.exists() or not config.GOLDEN_DATASET.exists():
        raise HTTPException(status_code=404, detail="Out-of-fold predictions or the golden dataset are not on this machine: run scripts/run_maths_evaluation.py first.")
    df, tech = _oof((pp.stat().st_mtime, config.GOLDEN_DATASET.stat().st_mtime))
    if None not in (south, west, north, east):          # a chosen region: only points inside it
        df = df[(df["latitude"] >= south) & (df["latitude"] <= north) & (df["longitude"] >= west) & (df["longitude"] <= east)]
    s = df.sample(n=min(sample_size, len(df)), random_state=42) if len(df) else df
    pts = []
    for r in s.itertuples(index=False):
        old = float(r.truth)                       # truth = elevation_ref - raw_z, so old error is the target
        new = old - float(r.pred)                  # error left after the correction
        pts.append({"lat": float(r.latitude), "lng": float(r.longitude), "old_error": round(old, 2), "new_error": round(new, 2),
                    "was_error_point": abs(old) > ERROR_THRESHOLD_M, "is_corrected": abs(old) > ERROR_THRESHOLD_M and abs(new) <= ERROR_THRESHOLD_M})
    mo = round(sum(abs(p["old_error"]) for p in pts) / len(pts), 2) if pts else 0
    mn = round(sum(abs(p["new_error"]) for p in pts) / len(pts), 2) if pts else 0
    tot = sum(p["was_error_point"] for p in pts)
    fixed = sum(p["is_corrected"] for p in pts)
    return {"year": year, "threshold_m": ERROR_THRESHOLD_M, "total_error_points": tot, "corrected_points": fixed, "remaining_error_points": tot - fixed,
            "reduction_pct": round(100 * fixed / tot, 1) if tot else 0,
            "mean_abs_error_old_m": mo, "mean_abs_error_new_m": mn,
            "avg_correction_m": f"{mo} \u2192 {mn} m",
            "points": pts, "technique": tech, "evaluation": "out-of-fold (spatially held-out) predictions of the Maths evaluation"}
