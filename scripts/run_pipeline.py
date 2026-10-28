"""Run the ETL stages in order. Every stage is resumable, so after any interruption just run the same command again.

    uv run python scripts/run_pipeline.py --list
    uv run python scripts/run_pipeline.py --from 02 --to 07
    uv run python scripts/run_pipeline.py --only 04 -- --limit 1 --sources cartodem     # arguments after -- go to that stage
Stage 03 (CartoDEM by hand) and stage 01 (hours of download) are NOT in the default range; ask for them explicitly.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGES = {
    "01": "01_fetch_icesat2.py", "02": "02_consolidate_icesat2.py", "03": "03_index_cartodem.py", "04": "04_build_aligned_layers.py",
    "05": "05_build_features.py", "06": "06_merge_tiles.py", "07": "07_assemble_golden.py", "08": "08_cleanup_aligned.py",
}


def main() -> None:
    argv = sys.argv[1:]
    extra = argv[argv.index("--") + 1:] if "--" in argv else []
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="first", default="02")
    ap.add_argument("--to", dest="last", default="07")
    ap.add_argument("--only", default=None)
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args(argv[: argv.index("--")] if "--" in argv else argv)
    if args.list:
        for k, v in STAGES.items():
            print(k, v)
        return
    chosen = [args.only] if args.only else [k for k in STAGES if args.first <= k <= args.last]
    for k in chosen:
        t0 = time.time()
        print(f"\n===== stage {k}: {STAGES[k]} {' '.join(extra) if args.only else ''} =====", flush=True)
        r = subprocess.run([sys.executable, str(ROOT / "etl" / STAGES[k]), *(extra if args.only else [])], cwd=ROOT)
        print(f"===== stage {k} finished in {time.time() - t0:.0f} s (exit {r.returncode}) =====", flush=True)
        if r.returncode:
            raise SystemExit(f"stage {k} failed - fix and re-run the same command (finished work is kept)")


if __name__ == "__main__":
    main()
