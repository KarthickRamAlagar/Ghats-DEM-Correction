"""Pre-flight check of the REAL golden dataset before the long Maths evaluation (about 5 seconds).

    uv run python scripts/check_golden.py

Prints PASS / WARN / FAIL lines. Fix every FAIL before running scripts/run_maths_evaluation.py.
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from ghats_dem import config
from ghats_dem.maths import selection
from ghats_dem.maths.model import TARGET

NEED_GOLDEN = ["latitude", "longitude", "region", TARGET, "raw_z", "grad_east", "grad_north", "slope_deg", "tan_slope"]
NEED_SPLIT = ["strip_id", "is_frozen", "block_x", "block_y", "frozen_strip_of_region"]
FORBIDDEN = ["h_canopy", "h_te_uncertainty", "n_te_photons", "elevation_ref"]
bad = 0


def say(level, msg):
    global bad
    bad += level == "FAIL"
    print(f"{level:4s} {msg}")


def main() -> None:
    if not config.GOLDEN_DATASET.exists() or not config.SPLITS_PATH.exists():
        say("FAIL", f"missing {config.GOLDEN_DATASET} or {config.SPLITS_PATH}: run etl/07_assemble_golden.py")
        sys.exit(1)
    df, sp = pd.read_parquet(config.GOLDEN_DATASET), pd.read_parquet(config.SPLITS_PATH)
    say("PASS" if len(df) == len(sp) else "FAIL", f"golden rows {len(df):,}, split rows {len(sp):,} (must match)")
    for c in NEED_GOLDEN:
        say("PASS" if c in df else "FAIL", f"golden column {c}")
    for c in NEED_SPLIT:
        say("PASS" if c in sp else "FAIL", f"split column {c}")
    if bad:
        sys.exit(1)
    y = df[TARGET].to_numpy(float)
    say("PASS" if np.isfinite(y).mean() > 0.999 else "FAIL", f"target finite for {np.isfinite(y).mean():.2%} of rows")
    out = df["is_gross_outlier"].mean() if "is_gross_outlier" in df else float("nan")
    say("PASS" if out < 0.05 else "WARN", f"gross outliers flagged: {out:.2%} (removed by the runner, not from the file)")
    ok = df[~df["is_gross_outlier"]] if "is_gross_outlier" in df else df
    t = ok[TARGET].to_numpy(float)
    print(f"     raw error: mean {t.mean():+.2f} m, sd {t.std():.2f}, median {np.median(t):+.2f}, NMAD {1.4826*np.median(np.abs(t-np.median(t))):.2f}")
    if abs(np.median(t)) > 3.0:
        say("WARN", f"median error {np.median(t):+.1f} m is large: possible datum mismatch (check data/meta/datum_check.csv before trusting any result)")
    cols = selection.candidate_columns(df)
    kept, dropped = selection.screen(df, cols)
    say("PASS" if len(kept) >= 8 else "WARN", f"usable feature columns {len(kept)} of {len(cols)}; dropped: {dropped if dropped else 'none'}")
    for g, names in __import__("ghats_dem.processing.features", fromlist=["GROUPS"]).GROUPS.items():
        have = [n for n in names if n in kept]
        print(f"     {g:10s} {len(have):2d}/{len(names):2d} usable")
    leak = [c for c in FORBIDDEN if c in selection.candidate_columns(df)]
    say("PASS" if not leak else "FAIL", "no ICESat-2-derived column is an allowed input" if not leak else f"LEAK: {leak}")
    for r, g in sp.groupby("region"):
        n = g.groupby("strip_id").size()
        fz = int(g["frozen_strip_of_region"].iloc[0])
        say("PASS" if n.min() >= 2000 else "WARN", f"{r}: rows per strip {n.to_dict()}, frozen strip {fz}")
    hills = (pd.to_numeric(df["raw_z"], errors="coerce") >= 300).mean()
    say("PASS" if 0.03 < hills < 0.9 else "WARN", f"hills (raw_z >= 300 m) share {hills:.1%}: hills/plains transfer test needs both")
    if "canopy_h" not in kept:
        say("WARN", "canopy_h missing or empty: the physics canopy term will be switched off")
    print("\nRESULT:", "READY" if not bad else "NOT READY")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
