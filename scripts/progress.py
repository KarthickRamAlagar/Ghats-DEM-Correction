"""Download progress: done / total, size on disk, current speed and time left for every dataset.

    uv run python scripts/progress.py              # one look (measures speed over a 20 s sample)
    uv run python scripts/progress.py --watch 60   # refresh every 60 s until Ctrl+C
    uv run python scripts/progress.py --sample 0   # instant look, no speed / time left

The totals are exact for ICESat-2 (needs one finished search), buildings, OSM, land cover and rainfall.
Flood maps (GFM) get a total once their catalogue listing has finished; before that only the size is shown.
Time left = remaining count x the speed measured during the sample, so it is an estimate that gets better the longer you watch.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from ghats_dem import config
from ghats_dem.external.common import pieces_in_polygon, worldcover_tiles
from ghats_dem.io_utils import human_bytes, human_time
from ghats_dem.regions import build_regions, union_polygon


def _files(d: Path, pattern: str) -> list[Path]:
    return [f for f in d.glob(pattern) if f.is_file() and not f.name.endswith(".part")] if d.exists() else []


def _json(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def config_pipeline_canopy() -> str:
    return config.load_pipeline_cfg()["canopy_height"]["dir"]


def datasets() -> list[dict]:
    """name, folder, glob, total (None = unknown)."""
    ext, ecfg = config.external_dir, config.load_external_cfg()
    poly = union_polygon(build_regions())
    return [
        {"name": "ICESat-2 granules", "dir": config.ICESAT2_POINTS_DIR, "glob": "*.parquet",
         "total": _json(config.DATA_META / "icesat2_search.json").get("n_granules")},
        {"name": "Boundaries", "dir": ext("boundaries", "geoboundaries"), "glob": "*.geojson", "total": 2},
        {"name": "WorldPop", "dir": ext("population", "worldpop"), "glob": "*.tif", "total": 1},
        {"name": "WorldCover tiles", "dir": ext("landcover", "worldcover"), "glob": "*.tif", "total": len(worldcover_tiles(poly)), "note": "sea tiles do not exist, so a few fewer is normal"},
        {"name": "Rainfall (CHIRPS years)", "dir": ext("rainfall", "chirps"), "glob": "chirps_*.npz", "total": len(ecfg["chirps"]["years"])},
        {"name": "Buildings (VIDA)", "dir": ext("buildings", "vida"), "glob": "*.parquet", "total": len(pieces_in_polygon(poly, float(ecfg["buildings"]["piece_deg"])))},
        {"name": "OSM pieces", "dir": ext("osm"), "glob": "osm_*.json", "total": len(pieces_in_polygon(poly, float(ecfg["osm"]["piece_deg"])))},
        {"name": "Flood maps (GFM)", "dir": ext("flood_observed", "gfm"), "glob": "**/*.tif", "total": _json(ext("flood_observed", "gfm") / "_plan.json").get("files")},
        {"name": "GloFAS river files", "dir": ext("glofas", "historical"), "glob": "*.nc", "total": None},
        {"name": "Landslides", "dir": ext("landslides"), "glob": "**/*.csv", "total": 1},
        {"name": "Water scarcity files", "dir": ext("water_scarcity"), "glob": "**/*.*", "total": None},
        {"name": "NASA POWER points", "dir": ext("weather", "nasa_power"), "glob": "power_*.csv", "total": None},
        {"name": "Canopy height tiles", "dir": config.DATA_ROOT / config_pipeline_canopy(), "glob": "*.tif", "total": None},
        {"name": "Crop table (APY)", "dir": ext("crops", "apy"), "glob": "*.csv", "total": 1},
        {"name": "Health facilities", "dir": ext("health_facilities"), "glob": "*.csv", "total": 1},
    ]


def snapshot(ds: list[dict]) -> dict[str, tuple[int, int]]:
    out = {}
    for d in ds:
        fs = _files(d["dir"], d["glob"])
        out[d["name"]] = (len(fs), sum(f.stat().st_size for f in fs))
    return out


def bar(frac: float, width: int = 20) -> str:
    n = int(round(max(0.0, min(1.0, frac)) * width))
    return "#" * n + "." * (width - n)


def report(ds: list[dict], before: dict | None, after: dict, seconds: float) -> None:
    print(f"\n{time.strftime('%Y-%m-%d %H:%M:%S')}   data folder: {config.DATA_ROOT}")
    print(f"{'dataset':<26}{'done / total':>14}  {'progress':<22}{'size':>10}  {'speed':<15}time left")
    tot_bytes = tot_rate = 0.0
    longest = 0.0
    for d in ds:
        n, size = after[d["name"]]
        total = d["total"]
        tot_bytes += size
        speed, left = "", ""
        if before is not None and seconds > 0:
            dn, db = n - before[d["name"]][0], size - before[d["name"]][1]
            tot_rate += db / seconds
            if dn > 0 or db > 0:
                speed = f"{dn / seconds * 60:.1f} files/min" if dn else f"{human_bytes(db / seconds)}/s"
                if total and n < total and dn > 0:
                    secs = (total - n) / (dn / seconds)
                    longest, left = max(longest, secs), human_time(secs)
            elif total and n < total:
                left = "not started yet" if n == 0 else "not moving (finished, waiting, or stuck)"
        if total:
            frac = n / total
            state = "DONE" if n >= total else f"{frac * 100:5.1f}%"
            print(f"{d['name']:<26}{f'{n:,} / {total:,}':>14}  {bar(frac)} {state:<6}{human_bytes(size):>10}  {speed:<17}{left}")
        else:
            print(f"{d['name']:<26}{f'{n:,} / ?':>14}  {'(total not known yet)':<22}{human_bytes(size):>10}  {speed:<17}{left}")
        if d.get("note") and total and n < total and n >= total - 3:
            print(f"{'':<26}   note: {d['note']}")
    line = f"\ntotal on disk: {human_bytes(tot_bytes)}"
    if tot_rate:
        line += f"   current download speed: {human_bytes(tot_rate)}/s"
    if longest:
        line += f"   slowest running dataset finishes in about {human_time(longest)}"
    print(line)
    free = __import__("shutil").disk_usage(config.DATA_ROOT if config.DATA_ROOT.exists() else config.PROJECT_ROOT).free
    print(f"free disk space: {human_bytes(free)}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--watch", type=int, default=0, help="refresh every N seconds until Ctrl+C")
    ap.add_argument("--sample", type=int, default=20, help="seconds used to measure speed (0 = no speed / time left)")
    a = ap.parse_args()
    ds = datasets()
    try:
        while True:
            before = snapshot(ds) if a.sample else None
            t0 = time.time()
            if a.sample:
                time.sleep(a.sample)
            after = snapshot(ds)
            report(ds, before, after, time.time() - t0)
            if not a.watch:
                break
            time.sleep(max(0, a.watch - a.sample))
            ds = datasets()
    except KeyboardInterrupt:
        print("\nstopped")


if __name__ == "__main__":
    main()
