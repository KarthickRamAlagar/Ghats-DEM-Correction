"""STAGE 08 (optional) - Delete the big aligned rasters of tiles whose merged table exists. Frees most of the disk.

    uv run python etl/08_cleanup_aligned.py --dry-run
    uv run python etl/08_cleanup_aligned.py
"""
from __future__ import annotations

import argparse

from ghats_dem import config
from ghats_dem.io_utils import get_logger, human_bytes
from ghats_dem.processing.aligned import delete_aligned

log = get_logger("08_cleanup", config.LOGS_DIR / "08_cleanup_aligned.log")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    root, total = config.DATA_INTERIM / "aligned", 0
    for d in sorted(root.glob("*")) if root.exists() else []:
        if not config.merged_tile_path(d.name).exists():
            log.info(f"keep {d.name}: not merged yet")
            continue
        size = sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
        total += size
        log.info(f"{'would delete' if args.dry_run else 'delete'} {d.name} ({human_bytes(size)})")
        if not args.dry_run:
            delete_aligned(d.name)
    log.info(f"{'would free' if args.dry_run else 'freed'} {human_bytes(total)}")


if __name__ == "__main__":
    main()
