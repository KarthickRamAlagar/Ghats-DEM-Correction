"""STAGE 01 - Download ICESat-2 ATL08 granules over the Ghats corridors, keep only the points inside them.

One small parquet per granule is saved and the big HDF5 is deleted straight away, so disk use stays small
and the run can be stopped and restarted at any time (finished granules are skipped).

    uv run python etl/01_fetch_icesat2.py              # everything (hours - see README)
    uv run python etl/01_fetch_icesat2.py --limit 20   # first 20 granules, to time it
"""
from __future__ import annotations

import argparse
import time

from ghats_dem import config
from ghats_dem.fetchers import icesat2 as I2
from ghats_dem.io_utils import Progress, ensure_dir, get_logger, human_time, write_json, write_source_record
from ghats_dem.regions import all_tiles, build_regions, tiles_by_region, union_polygon

log = get_logger("01_fetch_icesat2", config.LOGS_DIR / "01_fetch_icesat2.log")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--region", choices=["western_ghats", "eastern_ghats", "both"], default="both")
    ap.add_argument("--limit", type=int, default=None, help="process only the first N NEW granules (timing run)")
    ap.add_argument("--search-only", action="store_true", help="only count the granules, download nothing")
    args = ap.parse_args()

    cfg = config.load_pipeline_cfg()
    regions = build_regions()
    tiles = all_tiles(regions) if args.region == "both" else tiles_by_region(regions)[args.region]
    polygon = union_polygon({k: v for k, v in regions.items() if args.region in ("both", k)})
    out_dir, tmp_dir = ensure_dir(config.ICESAT2_POINTS_DIR), ensure_dir(config.ICESAT2_RAW_TMP)

    I2.login()
    t0 = time.time()
    log.info(f"searching ATL08 over {len(tiles)} tiles, {cfg['dates']['start']} -> {cfg['dates']['end']}")
    granules = I2.search_granules(tiles, cfg["dates"]["start"], cfg["dates"]["end"],
                                  cfg["icesat2"]["short_name"], cfg["icesat2"]["version"])
    done = I2.get_processed_granule_ids(out_dir)
    todo = [g for g in granules if g["meta"]["native-id"].rsplit(".", 1)[0] not in done and g["meta"]["native-id"] not in done]
    log.info(f"{len(granules)} granules found, {len(granules) - len(todo)} already done, {len(todo)} to do "
             f"(search took {human_time(time.time() - t0)})")
    write_json(config.DATA_META / "icesat2_search.json", {"n_granules": len(granules), "n_todo": len(todo), "tiles": len(tiles)})
    if args.search_only:
        return
    if args.limit:
        todo = todo[: args.limit]

    prog, failed, n_points = Progress(len(todo), "icesat2", log), [], 0
    for g in todo:
        gid = g["meta"]["native-id"]
        n = I2.process_single_granule(g, out_dir, tmp_dir, polygon, cfg["icesat2"]["max_retries"])
        if n is None:
            failed.append(gid)
        else:
            n_points += n
        prog.step(f"{gid} {'FAILED' if n is None else f'{n} pts'}")
    write_source_record(out_dir, "ICESat-2 ATL08", {"short_name": cfg["icesat2"]["short_name"], "dates": cfg["dates"],
                                                    "n_new_points": n_points, "failed": failed})
    log.info(f"finished: {len(todo) - len(failed)} ok, {len(failed)} failed, {n_points:,} new points. Re-run to retry failures.")


if __name__ == "__main__":
    main()
