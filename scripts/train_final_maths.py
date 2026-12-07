"""Train the deployment Maths model on every non-frozen row and save it for the server.

    uv run python scripts/train_final_maths.py                      # datum_rk (best on the frozen strip; reg_kriging was the pre-declared choice, see docs/datum_rk.md)
    uv run python scripts/train_final_maths.py --technique physics_ridge
    uv run python scripts/train_final_maths.py --synthetic --out /tmp/m.joblib      # dry run

The frozen strip stays out of training so the accuracy quoted by the server is the one scored once in the evaluation.
The accuracy numbers are read from data/final/maths/summary.json (the evaluation run), not recomputed here.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ghats_dem import config
from ghats_dem.maths import synthetic
from ghats_dem.maths.model import MathModel, raw_inputs
from ghats_dem.serve.engine import CORE_COLS, MathsEngine


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--technique", default="datum_rk")
    ap.add_argument("--max-train", type=int, default=60000)
    ap.add_argument("--out", default=str(config.DATA_FINAL / "models" / "maths_final.joblib"))
    ap.add_argument("--eval-dir", default=str(config.DATA_FINAL / "maths"))
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--n", type=int, default=30000)
    a = ap.parse_args()
    t0 = time.time()
    if a.synthetic:
        df, sp = synthetic.make_golden(a.n)
    else:
        df, sp = pd.read_parquet(config.GOLDEN_DATASET), pd.read_parquet(config.SPLITS_PATH)
        if "is_gross_outlier" in df:
            keep = ~df["is_gross_outlier"].to_numpy()
            df, sp = df[keep].reset_index(drop=True), sp[keep].reset_index(drop=True)
    train = df[~sp["is_frozen"].to_numpy()].reset_index(drop=True)
    cfg = config.load_pipeline_cfg()["maths"]
    m = MathModel(a.technique, seed=1, max_train=a.max_train, n_inner=int(cfg["n_inner_folds"]), alpha=float(cfg["alpha"]), weights=bool(cfg["weights"])).fit(train)
    cols = list(m.prep["cols"]) if hasattr(m, "prep") else []
    fit_cols = cols
    if a.technique == "datum_rk":
        cols = raw_inputs(fit_cols)                 # the server asks for the raw inputs; the model builds its engineered columns from them
    needed = list(dict.fromkeys(cols + CORE_COLS))
    num = train[[c for c in needed if c in train]].apply(pd.to_numeric, errors="coerce")
    medians = {c: float(num[c].median()) for c in num}
    quant = {c: (float(num[c].quantile(0.005)), float(num[c].quantile(0.995))) for c in cols if c in num}
    ev = Path(a.eval_dir) / "summary.json"
    valid = {"rmse": None, "mae": None, "raw_rmse": None, "improvement_pct": None, "source": "not evaluated yet"}
    if ev.exists():
        s = json.loads(ev.read_text(encoding="utf-8"))
        row = next((r for r in s.get("frozen", []) if r["technique"] == a.technique), None)
        raw = next((r for r in s.get("frozen", []) if r["technique"] == "raw"), None)
        if row and raw:
            valid = {"rmse": row["rmse"], "mae": None, "raw_rmse": raw["rmse"], "improvement_pct": row["rmse_reduction_pct"], "source": "frozen strip, scored once"}
    art = {"model": m, "technique": a.technique, "version": f"maths-{a.technique}-{time.strftime('%Y%m%d')}", "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "n_train": int(min(len(train), a.max_train)), "n_rows_available": int(len(train)), "feature_cols": cols, "medians": medians, "quantiles": quant, "validated": valid,
           "centre": {"latitude": float(train["latitude"].median()), "longitude": float(train["longitude"].median())},
           "info": m.info(), "region": "Tamil Nadu"}
    eng = MathsEngine(art)
    samp = train.sample(min(5000, len(train)), random_state=0)
    parts = pd.DataFrame(m.predict_parts(samp.reset_index(drop=True)))
    art["global_importance"] = {"terms": {k: float(parts[k].abs().mean()) for k in parts}, "features": {}}
    st = m.state.get("stage")
    if st is not None and st["kind"] != "kernel":
        Xs = m._prep_apply(samp.reset_index(drop=True))
        mean_abs = np.abs((Xs - st["mx"]) * st["coef"]).mean(0)
        art["global_importance"]["features"] = dict(sorted(zip(fit_cols, map(float, mean_abs)), key=lambda t: -t[1]))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(art, a.out)
    reg = {k: art[k] for k in ("version", "created_utc", "technique", "n_train", "n_rows_available", "validated", "region")}
    reg.update({"n_features": len(cols), "features": cols, "target": "elevation_error_signed = elevation_ref - raw_z", "validation_design": "five latitude strips, frozen strip scored once, 5 km buffer, inner block-CV tuning"})
    (Path(a.out).parent / "registry.json").write_text(json.dumps(reg, indent=1), encoding="utf-8")
    print(f"saved {a.out} ({time.time() - t0:.0f}s)  technique={a.technique}  trained on {art['n_train']:,} of {art['n_rows_available']:,} non-frozen rows  features={len(cols)}")
    print(json.dumps(eng.correct({}, 11.0, 78.5), indent=1)[:600])


if __name__ == "__main__":
    main()
