"""Build every table the app pages read, in order, skipping steps whose output is already there.

    uv run python scripts/build_app_data.py            # run what is missing
    uv run python scripts/build_app_data.py --force    # run everything again
    uv run python scripts/build_app_data.py --only sdg # one step: model | export | sdg | eda | tile

It only calls the existing scripts. A failed step stops the run and prints the command to retry."""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEPS = [
    ("model", "final Maths model", [sys.executable, "scripts/train_final_maths.py"], "data/final/models/maths_final.joblib"),
    ("export", "results for the app", [sys.executable, "scripts/export_results.py"], "data/final/export"),
    ("sdg", "SDG tables", [sys.executable, "scripts/build_sdg.py"], "data/final/sdg/tn_sdg.json"),
    ("eda", "EDA tables", [sys.executable, "eda/compute_eda_page.py"], "eda/precomputed"),
    ("tile", "corrected DEM tile", [sys.executable, "scripts/apply_correction_tile.py", "--all", "--stride", "4"], "data/final/corrected_rasters"),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--only", choices=[s[0] for s in STEPS])
    a = ap.parse_args()
    for key, label, cmd, out in STEPS:
        if a.only and key != a.only:
            continue
        p = ROOT / out
        have = p.exists() and (p.is_file() or any(p.iterdir()))
        if have and not a.force and not a.only:
            print(f"[skip] {label}: {out} already there")
            continue
        if not (ROOT / cmd[1]).exists():
            print(f"[skip] {label}: {cmd[1]} not found in this checkout")
            continue
        print(f"[run ] {label}: {' '.join(cmd[1:])}", flush=True)
        t0 = time.time()
        r = subprocess.run(cmd, cwd=ROOT)
        if r.returncode:
            print(f"[FAIL] {label}. Retry with: uv run python {cmd[1]}")
            return r.returncode
        print(f"[done] {label} in {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
