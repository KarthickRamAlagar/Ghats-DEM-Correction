"""STAGE 04 - For every 1-degree tile, bring each source onto the shared 1-arc-second grid (halo included).

Sources (choose with --sources): cartodem copdem sentinel2 worldcover sentinel1 canopy
CartoDEM is mandatory (a tile without it is skipped); the others are optional and skipped when disabled in
config/pipeline.yaml. Finished (tile, source) pairs are skipped, so the stage can be re-run after any interruption.

    uv run python etl/04_build_aligned_layers.py --limit 1              # time one tile
    uv run python etl/04_build_aligned_layers.py --sources cartodem copdem worldcover   # quick sources first
    uv run python etl/04_build_aligned_layers.py --sources sentinel2 --workers 2        # the slow one
"""
from __future__ import annotations

import argparse
import time

import numpy as np

from ghats_dem import config
from ghats_dem.cli import add_tile_args, run_tiles, select_tiles
from ghats_dem.fetchers import canopy as CAN
from ghats_dem.fetchers import cartodem as CD
from ghats_dem.fetchers import copernicus_dem as COP
from ghats_dem.fetchers import sentinel1 as S1
from ghats_dem.fetchers import sentinel2 as S2
from ghats_dem.fetchers import worldcover as WC
from ghats_dem.grid import make_tile_grid
from ghats_dem.io_utils import get_logger, human_time
from ghats_dem.processing.aligned import has_aligned, save_aligned

log = get_logger("04_aligned", config.LOGS_DIR / "04_build_aligned_layers.log")
CFG = config.load_pipeline_cfg()
ALL = ["cartodem", "copdem", "sentinel2", "worldcover", "sentinel1", "canopy"]
_ENABLED = {"cartodem": True, "copdem": CFG["copernicus_dem"]["enabled"], "sentinel2": CFG["sentinel2"]["enabled"],
            "worldcover": CFG["worldcover"]["enabled"], "sentinel1": CFG["sentinel1"]["enabled"], "canopy": True}


def build_one(tile: str, source: str, entries: list[dict] | None, canopy_files) -> str:
    grid = make_tile_grid(tile)
    if source == "cartodem":
        dem = CD.read_dem_tile(grid, entries)
        if dem is None:
            return "no CartoDEM file touches this tile"
        save_aligned(grid, "cartodem", {"raw_z": dem})
        return f"{np.isfinite(dem).mean():.0%} valid"
    if source == "copdem":
        cop = COP.read_cop_tile(grid)
        if cop is None:
            return "no Copernicus DEM"
        save_aligned(grid, "copdem", {"cop_z": cop})
        return f"{np.isfinite(cop).mean():.0%} valid"
    if source == "sentinel2":
        items = S2.search_scenes(grid)
        if not items:
            return "no scenes"
        s2cfg = CFG["sentinel2"]
        comp = S2.composite_tile(grid, items, s2cfg["bands"], s2cfg["scl_valid_classes"], config.DATA_INTERIM / "tmp")
        save_aligned(grid, "sentinel2", comp)
        return f"{len(items)} candidate scenes, median valid observations per pixel {np.nanmedian(comp['s2_nobs']):.0f}"
    if source == "worldcover":
        wc = WC.read_worldcover_tile(grid)
        if wc is None:
            return "no WorldCover"
        save_aligned(grid, "worldcover", wc)
        return "ok"
    if source == "sentinel1":
        yr = CFG["sentinel2"]["years"][-1]
        s1 = S1.read_s1_tile(grid, (f"{yr}-01-01", f"{yr}-04-01"), CFG["sentinel1"]["resolution_m"], CFG["sentinel1"]["sub_tile_deg"])
        save_aligned(grid, "sentinel1", s1)
        return "ok"
    if source == "canopy":
        c = CAN.read_canopy_tile(grid, canopy_files)
        if c is None:
            return "no canopy file touches this tile"
        save_aligned(grid, "canopy", {"canopy_h": c})
        return f"{np.isfinite(c).mean():.0%} valid"
    raise ValueError(source)


def main() -> None:
    ap = add_tile_args(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    ap.add_argument("--sources", nargs="+", choices=ALL, default=None, help="default: every enabled source")
    args = ap.parse_args()
    sources = [s for s in (args.sources or ALL) if _ENABLED[s] or args.sources]
    tiles = select_tiles(args)
    entries = CD.index_tiles(CD.tile_dir(), config.DATA_META / "cartodem_index.json") if "cartodem" in sources else None
    canopy_files = CAN.list_files() if "canopy" in sources else []
    if "canopy" in sources and not canopy_files:
        log.info("canopy: data/external/canopy_height is empty -> feature left out")
        sources.remove("canopy")
    log.info(f"{len(tiles)} tiles x sources {sources}")

    for src in sources:                       # one source at a time: a failure in one never blocks the others
        t0 = time.time()

        def fn(tile: str, src=src) -> str:
            if has_aligned(tile, src) and not args.force:
                return "exists, skipped"
            return build_one(tile, src, entries, canopy_files)

        log.info(f"--- {src} ---")
        res = run_tiles(fn, tiles, f"04-{src}", args.workers if src != "cartodem" else 1)
        log.info(f"{src}: {human_time(time.time() - t0)} for {len(tiles)} tiles "
                 f"({human_time((time.time() - t0) / max(len(tiles), 1))} per tile)")


if __name__ == "__main__":
    main()
