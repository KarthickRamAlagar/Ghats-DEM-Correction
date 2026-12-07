"""Apply the fitted Maths model to a feature tile and write three rasters: raw DEM, corrected DEM, and the 90% interval half-width.

    uv run python scripts/apply_correction_tile.py --tile N10E078                # every 3rd pixel (about 90 m): minutes, fine for the map
    uv run python scripts/apply_correction_tile.py --tile N10E078 --stride 1     # full 30 m resolution: slow (kriging term at 13 million pixels)
    uv run python scripts/apply_correction_tile.py --all --stride 4              # every tile found in data/interim/features

Output: data/final/corrected_rasters/{raw_dem,corrected_dem,confidence}_<TILE>.tif (EPSG:4326, float32, nodata -9999).
Corrected DEM = raw_z + predicted error. The interval is the split-conformal half-width of the model, so the corrected height is raw + correction +/- half-width.
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import Affine

from ghats_dem import config
from ghats_dem.serve.engine import MathsEngine

NODATA = -9999.0


def apply_tile(engine: MathsEngine, tile: str, stride: int, out_dir: Path, chunk_rows: int = 40) -> dict:
    src_path = config.features_path(tile)
    if not src_path.exists():
        raise SystemExit(f"{src_path} not found: build the feature tiles first (etl/05_build_features.py).")
    t0 = time.time()
    with rasterio.open(src_path) as src:
        names = [d or f"band{i + 1}" for i, d in enumerate(src.descriptions)]
        h, w = max(1, src.height // stride), max(1, src.width // stride)
        data = src.read(out_shape=(src.count, h, w), resampling=Resampling.nearest).astype("float32")
        tr = src.transform @ Affine.scale(src.width / w, src.height / h)
        crs = src.crs
    if "raw_z" not in names:
        raise SystemExit(f"{src_path} has no raw_z band (bands: {names[:8]}...)")
    raw = data[names.index("raw_z")]
    corr = np.full((h, w), np.nan, dtype="float32")
    half = np.full((h, w), np.nan, dtype="float32")
    cols_needed = [c for c in engine.feature_order() if c in names]
    for r0 in range(0, h, chunk_rows):
        r1 = min(h, r0 + chunk_rows)
        valid = np.isfinite(raw[r0:r1])
        if not valid.any():
            continue
        rr, cc = np.nonzero(valid)
        rr_abs = rr + r0
        xs, ys = tr @ (cc + 0.5, rr_abs + 0.5)
        df = pd.DataFrame({n: data[names.index(n), rr_abs, cc] for n in cols_needed})
        df["latitude"], df["longitude"] = np.asarray(ys), np.asarray(xs)
        res = engine.correct_frame(df)
        corr[rr_abs, cc] = res["correction"].to_numpy(dtype="float32")
        half[rr_abs, cc] = res["half_width"].to_numpy(dtype="float32")
    out_dir.mkdir(parents=True, exist_ok=True)
    prof = dict(driver="GTiff", height=h, width=w, count=1, dtype="float32", crs=crs, transform=tr, nodata=NODATA, compress="deflate", tiled=True,
                blockxsize=256, blockysize=256)
    def put(name, arr, desc):
        with rasterio.open(out_dir / f"{name}_{tile}.tif", "w", **prof) as dst:
            dst.write(np.where(np.isfinite(arr), arr, NODATA).astype("float32"), 1)
            dst.set_band_description(1, desc)
    put("raw_dem", raw, "raw_z (CartoDEM, m)")
    put("corrected_dem", raw + corr, "raw_z + predicted error (m)")
    put("confidence", half, "90% interval half-width (m)")
    ok = np.isfinite(corr)
    summary = {"tile": tile, "stride": stride, "size": [h, w], "pixels_corrected": int(ok.sum()),
               "mean_correction_m": float(np.nanmean(corr)) if ok.any() else None, "median_half_width_m": float(np.nanmedian(half)) if ok.any() else None,
               "seconds": round(time.time() - t0, 1)}
    print(summary)
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tile")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--stride", type=int, default=3)
    ap.add_argument("--model", default=str(config.DATA_FINAL / "models" / "maths_final.joblib"))
    ap.add_argument("--out", default=str(config.DATA_FINAL / "corrected_rasters"))
    a = ap.parse_args()
    if not Path(a.model).exists():
        raise SystemExit(f"{a.model} not found: run scripts/train_final_maths.py first.")
    engine = MathsEngine.load(a.model)
    tiles = [p.stem.replace("features_", "") for p in sorted((config.DATA_INTERIM / "features").glob("features_*.tif"))] if a.all else [a.tile]
    if not tiles or tiles == [None]:
        raise SystemExit("give --tile N10E078 or --all")
    for t in tiles:
        apply_tile(engine, t, a.stride, Path(a.out))


if __name__ == "__main__":
    main()
