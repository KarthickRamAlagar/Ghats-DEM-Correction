"""Exports evaluation results as JSON for the client and the server.

    uv run python scripts/export_results.py                       # data/final/maths -> maths_results.json
    uv run python scripts/export_results.py --compare data/final/maths_vs_ml   # also writes maths_vs_ml.json

Files go to data/final/export/ and, if present, client/public/data/ (so the Evaluation page works with no server).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from ghats_dem import config
from ghats_dem.serve import results


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=str(config.DATA_FINAL / "maths"))
    ap.add_argument("--compare", default=None, help="a --ml run directory (data/final/maths_vs_ml)")
    a = ap.parse_args()
    rows = outliers = strips = None
    if config.GOLDEN_DATASET.exists() and config.SPLITS_PATH.exists():
        g = pd.read_parquet(config.GOLDEN_DATASET, columns=["is_gross_outlier"])
        rows, outliers = len(g), float(g["is_gross_outlier"].mean() * 100)
        sp = pd.read_parquet(config.SPLITS_PATH, columns=["strip_id", "is_frozen"])
        fz = set(sp.loc[sp["is_frozen"], "strip_id"].unique())
        strips = [{"id": int(s), "rows": int(n), "role": "frozen test" if s in fz else "train"} for s, n in sp.groupby("strip_id").size().items()]
    out = {"maths_results.json": results.build_results(Path(a.run), rows, outliers, strips)}
    if a.compare:
        cmp_ = results.build_compare(Path(a.compare))
        if cmp_ is None:
            raise SystemExit(f"no ML results found in {a.compare}: run scripts/run_maths_evaluation.py --ml --out {a.compare} first")
        out["maths_vs_ml.json"] = cmp_
    targets = [config.DATA_FINAL / "export", Path("client/public/data")]
    for folder in targets:
        if folder.parent.exists():
            folder.mkdir(parents=True, exist_ok=True)
            for name, obj in out.items():
                (folder / name).write_text(json.dumps(obj, indent=1), encoding="utf-8")
                print("wrote", folder / name)


if __name__ == "__main__":
    main()
