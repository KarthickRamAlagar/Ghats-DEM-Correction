"""STAGE 06 - Sample the feature stack at each ICESat-2 point, tile by tile, and compute the target.

target  elevation_error_signed = elevation_ref - raw_z    (corrected DEM = raw_z + predicted error)

    uv run python etl/06_merge_tiles.py
    uv run python etl/06_merge_tiles.py --delete-features     # low-disk mode
"""
from __future__ import annotations

import argparse

import pandas as pd

from ghats_dem import config
from ghats_dem.cli import add_tile_args, run_tiles, select_tiles
from ghats_dem.io_utils import get_logger
from ghats_dem.processing.merge import apply_datum, merge_tile, points_for_tile

log = get_logger("06_merge", config.LOGS_DIR / "06_merge_tiles.log")


def main() -> None:
    ap = add_tile_args(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    ap.add_argument("--delete-features", action="store_true",
                    help="delete each tile's feature raster once its points are merged (saves ~0.5-1 GB per tile; stage 05 can rebuild it)")
    args = ap.parse_args()
    if not config.ICESAT2_FILTERED_POINTS.exists():
        raise SystemExit("Run etl/02_consolidate_icesat2.py first.")
    mode = config.load_pipeline_cfg()["datum"]["mode"]
    pts = apply_datum(pd.read_parquet(config.ICESAT2_FILTERED_POINTS), mode)
    log.info(f"{len(pts):,} filtered points, datum mode = {mode}")

    def one(tile: str) -> str:
        out = config.merged_tile_path(tile)
        if out.exists() and not args.force:
            return "exists, skipped"
        fp = config.features_path(tile)
        if not fp.exists():
            return "SKIPPED: no features (run stage 05)"
        sub = points_for_tile(pts, tile)
        df = merge_tile(tile, sub, fp)
        out.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(out, index=False)
        if args.delete_features:
            fp.unlink(missing_ok=True)
        return f"{len(df):,} points"

    run_tiles(one, select_tiles(args), "06-merge", 1)


if __name__ == "__main__":
    main()
