"""Shared server state: where the files are, and the fitted model loaded once."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from ghats_dem import config
from ghats_dem.serve import results
from ghats_dem.serve.engine import MathsEngine

FINAL = Path(os.environ.get("GHATS_DATA_FINAL", config.DATA_FINAL))
MODEL_PATH = Path(os.environ.get("GHATS_MODEL", FINAL / "models" / "maths_final.joblib"))
RUN_MATHS = Path(os.environ.get("GHATS_RUN_MATHS", FINAL / "maths"))
RUN_COMPARE = Path(os.environ.get("GHATS_RUN_COMPARE", FINAL / "maths_vs_ml"))
EXPORT = FINAL / "export"

_lock = threading.Lock()
_engine: MathsEngine | None = None
_engine_mtime = 0.0


def engine() -> MathsEngine | None:
    """The fitted model, reloaded automatically if the file is replaced."""
    global _engine, _engine_mtime
    if not MODEL_PATH.exists():
        return None
    m = MODEL_PATH.stat().st_mtime
    with _lock:
        if _engine is None or m != _engine_mtime:
            _engine, _engine_mtime = MathsEngine.load(MODEL_PATH), m
    return _engine


def read_export(name: str):
    p = EXPORT / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def maths_results():
    if (RUN_MATHS / "metrics.csv").exists():
        return results.build_results(RUN_MATHS)
    return read_export("maths_results.json")


def compare_results():
    c = results.build_compare(RUN_COMPARE)
    return c if c is not None else read_export("maths_vs_ml.json")


_rows: dict = {}


def golden_rows() -> int | None:
    """Row count of the golden dataset from the parquet footer (cheap), cached by file time."""
    p = config.GOLDEN_DATASET
    if not Path(p).exists():
        return None
    m = Path(p).stat().st_mtime
    if _rows.get("m") != m:
        try:
            import pyarrow.parquet as pq
            _rows.update({"m": m, "n": pq.ParquetFile(p).metadata.num_rows})
        except Exception:
            return None
    return _rows["n"]


_med: dict = {}


def golden_medians() -> dict | None:
    """Median of every numeric golden column except the labels and ids; cached on disk next to the other exports."""
    p = Path(config.GOLDEN_DATASET)
    if not p.exists():
        return None
    cache = EXPORT / "golden_medians.json"
    if cache.exists() and cache.stat().st_mtime >= p.stat().st_mtime:
        return json.loads(cache.read_text(encoding="utf-8"))
    import pandas as pd
    df = pd.read_parquet(p)
    if "is_gross_outlier" in df:
        df = df[~df["is_gross_outlier"].to_numpy()]
    skip = {"elevation_ref", "elevation_error_signed", "is_gross_outlier", "source_year", "rgt", "cycle", "spot", "pixel_row", "pixel_col", "terrain_flg", "geoid", "h_te_interp", "h_te_uncertainty", "h_te_std"}
    num = df.select_dtypes("number").drop(columns=[c for c in skip if c in df], errors="ignore")
    out = {c: float(v) for c, v in num.median().items() if v == v}
    EXPORT.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out), encoding="utf-8")
    return out
