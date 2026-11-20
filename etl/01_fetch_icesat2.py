"""STAGE 01 - Download ICESat-2 ATL08 granules over Tamil Nadu, keep only the points inside the state boundary.

One small parquet per granule is saved and the big HDF5 is deleted straight away, so disk use stays small
and the run can be stopped and restarted at any time (finished granules are skipped).

    uv run python etl/01_fetch_icesat2.py              # everything (hours - see README)
    uv run python etl/01_fetch_icesat2.py --limit 20   # first 20 granules, to time it
    uv run python etl/01_fetch_icesat2.py --workers 6  # 6 granules downloaded at the same time (default 4)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from ghats_dem import config
from ghats_dem.fetchers import icesat2 as I2
from ghats_dem.io_utils import Progress, ensure_dir, get_logger, human_time, write_json, write_source_record
from ghats_dem.regions import all_tiles, build_regions, tiles_by_region, union_polygon

log = get_logger("01_fetch_icesat2", config.LOGS_DIR / "01_fetch_icesat2.log")


def search_cached(tiles: list[str], start: str, end: str, short_name: str, version, refresh: bool) -> list:
    """The 85-tile search takes ~35 minutes, so its result is saved and reused (--refresh searches again).
    The cache is tied to the exact tiles, dates and product: change any of them and it is ignored."""
    key = hashlib.sha256(json.dumps([sorted(tiles), start, end, short_name, version]).encode()).hexdigest()[:16]
    path = config.DATA_META / "icesat2_granule_search.pkl"
    if path.exists() and not refresh:
        try:
            saved = pickle.loads(path.read_bytes())
            if saved["key"] == key:
                log.info(f"using the saved search ({len(saved['granules'])} granules, from {saved['saved_on']}); add --refresh to search again")
                return saved["granules"]
            log.info("saved search is for different tiles/dates: searching again")
        except Exception as e:  # noqa: BLE001 - a damaged cache must never block the run
            log.warning(f"could not read the saved search ({type(e).__name__}); searching again")
    granules = I2.search_granules(tiles, start, end, short_name, version)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(pickle.dumps({"key": key, "saved_on": time.strftime("%Y-%m-%d %H:%M"), "granules": granules}))
    tmp.replace(path)
    return granules


def guard_region(out_dir, polygon) -> None:
    """Point files are cut to the study region when they are made, so files made for another region must never count as 'done'.
    A marker file records the region; if there are point files and the marker is missing or different, they are moved aside (not deleted)."""
    out_dir = Path(out_dir)
    marker = out_dir / "_region.json"
    now = {"bounds": [round(x, 3) for x in polygon.bounds], "area_deg2": round(polygon.area, 2)}
    have_files = any(out_dir.glob("*.parquet"))
    if marker.exists():
        try:
            if json.loads(marker.read_text(encoding="utf-8")) == now:
                return
        except Exception:  # noqa: BLE001
            pass
    if have_files:
        aside = out_dir.with_name(f"{out_dir.name}_OLD_REGION_{time.strftime('%Y%m%d_%H%M%S')}")
        n = 1
        while aside.exists():
            n += 1
            aside = out_dir.with_name(f"{aside.name.split('_x')[0]}_x{n}")
        out_dir.rename(aside)
        out_dir.mkdir(parents=True)
        log.warning(f"the point files in {out_dir} were made for another region: moved to {aside.name} (delete it when sure). Starting this region from zero.")
    out_dir.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps(now), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--region", choices=["all", *build_regions()], default="all")
    ap.add_argument("--limit", type=int, default=None, help="process only the first N NEW granules (timing run)")
    ap.add_argument("--search-only", action="store_true", help="only count the granules, download nothing")
    ap.add_argument("--refresh", action="store_true", help="ignore the saved search and search again (new granules appear every few days)")
    ap.add_argument("--workers", type=int, default=4, help="granules downloaded at the same time (1 = one by one). 4-8 is usually much faster; lower it if NASA returns errors")
    args = ap.parse_args()

    cfg = config.load_pipeline_cfg()
    regions = build_regions()
    tiles = all_tiles(regions) if args.region == "all" else tiles_by_region(regions)[args.region]
    polygon = union_polygon({k: v for k, v in regions.items() if args.region in ("all", k)})
    out_dir, tmp_dir = ensure_dir(config.ICESAT2_POINTS_DIR), ensure_dir(config.ICESAT2_RAW_TMP)
    guard_region(out_dir, polygon)

    I2.login()
    t0 = time.time()
    log.info(f"searching ATL08 over {len(tiles)} tiles, {cfg['dates']['start']} -> {cfg['dates']['end']}")
    granules = search_cached(tiles, cfg["dates"]["start"], cfg["dates"]["end"], cfg["icesat2"]["short_name"], cfg["icesat2"]["version"], args.refresh)
    done = I2.get_processed_granule_ids(out_dir)
    todo = [g for g in granules if g["meta"]["native-id"].rsplit(".", 1)[0] not in done and g["meta"]["native-id"] not in done]
    log.info(f"{len(granules)} granules found, {len(granules) - len(todo)} already done, {len(todo)} to do "
             f"(search took {human_time(time.time() - t0)})")
    write_json(config.DATA_META / "icesat2_search.json", {"n_granules": len(granules), "n_todo": len(todo), "tiles": len(tiles)})
    if args.search_only:
        return
    if args.limit:
        todo = todo[: args.limit]

    for stale in tmp_dir.glob("*.h5"):          # a half-downloaded file from an interrupted run must not be mistaken for a finished one
        stale.unlink(missing_ok=True)
    prog, failed, n_points = Progress(len(todo), "icesat2", log), [], 0
    workers = max(1, args.workers)
    log.info(f"downloading {len(todo)} granules, {workers} at a time")
    ex = ThreadPoolExecutor(workers)
    try:
        futures = {ex.submit(I2.process_single_granule, g, out_dir, tmp_dir, polygon, cfg["icesat2"]["max_retries"]): g["meta"]["native-id"] for g in todo}
        for fut in as_completed(futures):
            gid, n = futures[fut], fut.result()
            if n is None:
                failed.append(gid)
            else:
                n_points += n
            prog.step(f"{gid} {'FAILED' if n is None else f'{n} pts'}")
    except KeyboardInterrupt:
        log.info("stopped: finished granules are kept, run the same command again to continue")
        ex.shutdown(wait=False, cancel_futures=True)
        raise SystemExit(130)
    ex.shutdown()
    write_source_record(out_dir, "ICESat-2 ATL08", {"short_name": cfg["icesat2"]["short_name"], "dates": cfg["dates"],
                                                    "n_new_points": n_points, "failed": failed})
    log.info(f"finished: {len(todo) - len(failed)} ok, {len(failed)} failed, {n_points:,} new points. Re-run to retry failures.")


if __name__ == "__main__":
    main()
