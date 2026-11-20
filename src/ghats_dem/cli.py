"""Shared command-line helpers for the ETL runner scripts: choose tiles, run them, show progress and ETA."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable

from ghats_dem.io_utils import Progress, get_logger
from ghats_dem.regions import all_tiles, build_regions, tiles_by_region


def add_tile_args(p: argparse.ArgumentParser) -> argparse.ArgumentParser:
    p.add_argument("--region", choices=["all", *build_regions()], default="all",
                   help="which region to process (default all; the project now has one region, tamil_nadu)")
    p.add_argument("--tile", action="append", help="process only this tile id, e.g. N11E076 (repeatable)")
    p.add_argument("--limit", type=int, default=None, help="process only the first N tiles (use 1 to time a single tile)")
    p.add_argument("--workers", type=int, default=1, help="parallel tiles (network-bound steps only; default 1)")
    p.add_argument("--force", action="store_true", help="redo tiles that already have output")
    return p


def select_tiles(args) -> list[str]:
    regions = build_regions()
    if args.tile:
        return list(dict.fromkeys(args.tile))
    if args.region in ("all", "both"):
        tiles = all_tiles(regions)
    else:
        tiles = tiles_by_region(regions)[args.region]
    return tiles[: args.limit] if args.limit else tiles


def run_tiles(fn: Callable[[str], str], tiles: list[str], label: str, workers: int = 1) -> dict:
    """Run fn(tile) for every tile. fn returns a short status string; exceptions are logged and the run continues."""
    log = get_logger(label)
    prog = Progress(len(tiles), label, log)
    results: dict[str, str] = {}
    if workers <= 1:
        for t in tiles:
            try:
                results[t] = fn(t)
            except Exception as e:  # noqa: BLE001 - one bad tile must not stop 85 others
                results[t] = f"FAILED: {type(e).__name__}: {e}"
                log.error(f"{t} {results[t]}")
            prog.step(f"{t} {results[t]}")
    else:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(fn, t): t for t in tiles}
            for f in as_completed(futs):
                t = futs[f]
                try:
                    results[t] = f.result()
                except Exception as e:  # noqa: BLE001
                    results[t] = f"FAILED: {type(e).__name__}: {e}"
                    log.error(f"{t} {results[t]}")
                prog.step(f"{t} {results[t]}")
    failed = [t for t, r in results.items() if r.startswith("FAILED")]
    log.info(f"done: {len(tiles) - len(failed)} ok, {len(failed)} failed" + (f" -> rerun to retry: {failed}" if failed else ""))
    return results
