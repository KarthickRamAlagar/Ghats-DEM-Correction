"""Run the whole Maths evaluation on the golden dataset.

    uv run python scripts/run_maths_evaluation.py                       # all techniques, all stages
    uv run python scripts/run_maths_evaluation.py --quick               # 3 techniques, cv only, 3 000 rows: a 1-minute check
    uv run python scripts/run_maths_evaluation.py --techniques physics ridge reg_kriging --stages cv frozen
    uv run python scripts/run_maths_evaluation.py --synthetic           # no real data needed: dry run on synthetic data with known truth

Outputs in data/final/maths/: metrics.csv, per_fold.csv, bootstrap.csv, morans_i.csv, terrain_breakdown.csv, interval_coverage.csv,
parameter_stability.csv, predictions.parquet, model_info.json, summary.json
"""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from ghats_dem import config
from ghats_dem.maths import cv, synthetic
from ghats_dem.ml import ML_TECHNIQUES
from ghats_dem.ml.verdict import verdict
from ghats_dem.maths.model import TECHNIQUES


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--techniques", nargs="+", choices=TECHNIQUES + ML_TECHNIQUES)
    ap.add_argument("--stages", nargs="+", default=["cv", "frozen", "hills_to_plains", "plains_to_hills"])
    ap.add_argument("--ml", action="store_true", help="also run the ML comparison arm (ml_gbm, ml_gbm_xy, ml_rf, ml_mlp) on the same protocol and print the Maths-vs-ML verdict")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--out", default=None)
    ap.add_argument("--golden", default=None, help="path to a golden parquet (e.g. the 10k sample); splits are rebuilt from it with make_splits")
    ap.add_argument("--sample", type=int, default=None, help="sample study: use only N rows (stratified by latitude strip, fixed seed 42) of the real golden data")
    ap.add_argument("--n", type=int, default=None, help="rows for --synthetic (default 30000): use 500000 to time a real-size run")
    a = ap.parse_args()
    cfg = config.load_pipeline_cfg()
    if a.synthetic:
        df, sp = synthetic.make_golden(a.n or (30000 if not a.quick else 8000))
        out = config.DATA_FINAL / "maths_synthetic"
    elif a.golden:
        from ghats_dem.splits import make_splits
        from pathlib import Path as _P
        df = pd.read_parquet(a.golden)
        sp = make_splits(df).reset_index(drop=True)
        df = df.reset_index(drop=True)
        out = config.DATA_FINAL / f"maths_{_P(a.golden).stem}"
        if "is_gross_outlier" in df:
            keep = ~df["is_gross_outlier"].to_numpy()
            df, sp = df[keep].reset_index(drop=True), sp[keep].reset_index(drop=True)
    else:
        if not config.GOLDEN_DATASET.exists():
            raise SystemExit("golden_dataset.parquet not found: run etl/07_assemble_golden.py first (or use --synthetic for a dry run).")
        df, sp = pd.read_parquet(config.GOLDEN_DATASET), pd.read_parquet(config.SPLITS_PATH)
        out = config.DATA_FINAL / "maths"
        if "is_gross_outlier" in df:
            keep = ~df["is_gross_outlier"].to_numpy()          # gross outliers are flagged in stage 07; they are removed here, not deleted from the file
            df, sp = df[keep].reset_index(drop=True), sp[keep].reset_index(drop=True)
    if a.sample and a.sample < len(df):
        pick = (df.assign(_s=sp["strip_id"].to_numpy()).groupby("_s", group_keys=False)
                  .apply(lambda g: g.sample(n=max(1, round(a.sample * len(g) / len(df))), random_state=42)).index)
        pick = np.sort(pick.to_numpy())
        df, sp = df.loc[pick].reset_index(drop=True), sp.loc[pick].reset_index(drop=True)
        print(f"SAMPLE STUDY: {len(df):,} rows (stratified by strip: {sp['strip_id'].value_counts().sort_index().to_dict()})")
        if not a.synthetic:
            out = config.DATA_FINAL / f"maths_sample{len(df)}"
    if a.out:
        from pathlib import Path
        out = Path(a.out)
    techs = a.techniques
    if a.ml:
        chosen_ml = [t for t in (techs or []) if t in ML_TECHNIQUES]
        # --ml with explicit ml_* names runs only those (e.g. just ml_gbm and ml_gbm_xy: skips the slow neural net); otherwise all four
        techs = list(techs or cfg["maths"]["techniques"]) + ([] if chosen_ml else list(ML_TECHNIQUES))
    stages = a.stages
    if a.quick:
        techs = techs or ["median_shift", "physics", "reg_kriging"]
        stages = ["cv"]
        cfg["maths"].update({"max_train": 3000, "max_test": 3000, "bootstrap_reps": 200})
    res = cv.run(df, sp, cfg, techs, out, stages)
    m = res["metrics"]
    for st in m["stage"].unique():
        print(f"\n== {st} ==")
        print(m[m["stage"] == st].sort_values("rmse")[["technique", "n", "rmse", "rmse_reduction_pct", "nmad", "le90", "r2"]].round(3).to_string(index=False))
    if "bootstrap" in res:
        print("\n== paired block bootstrap (outer CV) ==")
        print(res["bootstrap"][["technique", "rmse", "delta_vs_reference", "delta_ci_low", "delta_ci_high", "p_holm", "significantly_better"]].round(3).to_string(index=False))
    if "timing" in res:
        print("\n== timing (mean per fold; same machine, same rows) ==")
        print(res["timing"].sort_values("fit_s").to_string(index=False))
    if a.ml:
        v = verdict(res, res["infos"])
        print("\n== MATHS vs ML (criteria fixed in ghats_dem/ml/verdict.py before any ML score) ==")
        print(v.to_string(index=False) if len(v) else "not enough results for a verdict")
        if len(v):
            v.to_csv(out / "maths_vs_ml.csv", index=False)
    print(f"\nSaved to {out}")


if __name__ == "__main__":
    main()
