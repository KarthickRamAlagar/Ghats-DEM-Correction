"""STAGE 05 - Turn the aligned layers of each tile into the named feature stack (slope, curvature, indices ...).

Features are computed WITH the halo (so slope at the tile edge is right) and stored without it.

    uv run python etl/05_build_features.py
"""
from __future__ import annotations

import argparse

import numpy as np

from ghats_dem import config
from ghats_dem.cli import add_tile_args, run_tiles, select_tiles
from ghats_dem.grid import make_tile_grid, write_layer
from ghats_dem.io_utils import get_logger
from ghats_dem.processing.aligned import load_aligned
from ghats_dem.processing.features import build_tile_features

log = get_logger("05_features", config.LOGS_DIR / "05_build_features.log")


def one(tile: str, force: bool) -> str:
    out = config.features_path(tile)
    if out.exists() and not force:
        return "exists, skipped"
    layers = load_aligned(tile)
    if "cartodem" not in layers:
        return "SKIPPED: no aligned CartoDEM (run stage 04 for this tile)"
    grid = make_tile_grid(tile)
    feats = build_tile_features(
        grid, layers["cartodem"]["raw_z"],
        cop=layers.get("copdem", {}).get("cop_z"),
        s2=layers.get("sentinel2"), wc=layers.get("worldcover"), s1=layers.get("sentinel1"),
        canopy=layers.get("canopy", {}).get("canopy_h"))
    write_layer(out, grid, feats, core_only=True)
    return f"{len(feats)} features, slope valid {np.isfinite(feats['slope_deg'][grid.core_slice()]).mean():.0%}"


def main() -> None:
    args = add_tile_args(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)).parse_args()
    run_tiles(lambda t: one(t, args.force), select_tiles(args), "05-features", args.workers)


if __name__ == "__main__":
    main()
