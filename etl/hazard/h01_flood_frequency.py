"""HAZARD 01 - observed-flood frequency per focus box from the GFM scenes (Tamil Nadu), on a 0.0002 degree grid (about 22 m).

Output (data/final/hazard/): flood_frequency_<box>.tif (bands: frequency, event_frequency, flood_count, valid_count, permanent_water)
and flood_scenes.csv (one row per scene and box: date, flooded km2, valid km2, anomaly flag, exclusion layer used).

    uv run python etl/hazard/h01_flood_frequency.py --limit 20            # a quick test on 20 scenes per box
    uv run python etl/hazard/h01_flood_frequency.py --box chennai_coast
    uv run python etl/hazard/h01_flood_frequency.py                       # everything; hours on a busy machine, safe to stop and re-run per box
    --drop-anomaly   leave out scenes whose GFM anomaly flag is True (default keeps them and records the flag)
"""
import argparse
import csv
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from ghats_dem import config
from ghats_dem.external.common import log
from ghats_dem.hazard import flood_frequency as ff


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--box", action="append")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--res-deg", type=float, default=0.0002)
    ap.add_argument("--min-obs", type=int, default=3)
    ap.add_argument("--drop-anomaly", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    cfg = config.load_external_cfg()["gfm"]
    gfm = config.external_dir("flood_observed", "gfm")
    out = config.DATA_FINAL / "hazard"
    out.mkdir(parents=True, exist_ok=True)
    scenes = ff.list_scenes(gfm)
    by = {k: sum(s["paired_by"] == k for s in scenes) for k in ("items.csv", "name", "none")}
    log.info(f"{len(scenes)} flood-extent files; exclusion layer paired by items.csv {by['items.csv']}, by name {by['name']}, none {by['none']}")
    if by["none"] > 0.05 * len(scenes):
        log.warning(f"{by['none']} scenes have NO exclusion layer: excluded pixels (shadow, dense vegetation) count as valid dry land there, which lowers flood frequency")
    if not scenes:
        raise SystemExit("no flood-extent files under data/external/flood_observed/gfm/ensemble_flood_extent")
    anomaly = {}
    ic = gfm / "items.csv"
    if ic.exists():
        for r in csv.DictReader(open(ic, encoding="utf-8")):
            anomaly[ff.stem_key(r["id"])] = str(r.get("anomaly_detected", "")).lower() == "true"
    rows_all = []
    for name, bbox in cfg["focus_boxes"].items():
        if a.box and name not in a.box:
            continue
        dest = out / f"flood_frequency_{name}.tif"
        if dest.exists() and not a.force:
            log.info(f"{name}: exists, skipped (use --force)")
            continue
        grid = ff.BoxGrid(name, tuple(bbox), a.res_deg)
        flood = np.zeros((grid.height, grid.width), dtype="uint16")
        valid = np.zeros_like(flood)
        todo = scenes[: a.limit] if a.limit else scenes
        if a.drop_anomaly:
            todo = [s for s in todo if not anomaly.get(s["key"], False)]
        t0, used = time.time(), 0
        km2 = float(a.res_deg * 111.32 * np.cos(np.radians((bbox[1] + bbox[3]) / 2)) * a.res_deg * 110.57)
        log.info(f"{name}: grid {grid.width}x{grid.height}, {len(todo)} scenes to test")

        def work(s):
            try:
                return s, ff.scene_masks(s, grid)
            except Exception as e:  # noqa: BLE001
                return s, str(e)[:100]

        with ThreadPoolExecutor(a.workers) as ex:
            for i, (s, r) in enumerate(ex.map(work, todo), 1):
                if isinstance(r, str):
                    log.warning(f"  {s['path'].name}: {r}")
                elif r is not None:
                    fl, va = r
                    flood += fl
                    valid += va
                    used += 1
                    rows_all.append({"box": name, "date": s["date"], "file": s["path"].name, "flooded_km2": round(float(fl.sum()) * km2, 3),
                                     "valid_km2": round(float(va.sum()) * km2, 3), "anomaly_detected": anomaly.get(s["key"], ""),
                                     "exclusion_used": s["exclusion"] is not None})
                if i % 200 == 0:
                    log.info(f"  {name}: {i}/{len(todo)} scenes tested, {used} touch the box | {time.time() - t0:.0f}s")
        freq, perm, event = ff.summarise(flood, valid, a.min_obs)
        ff.write_box_tif(dest, grid, flood, valid, freq, perm, event)
        log.info(f"{name}: {used} scenes used; max {int(valid.max())} observations per pixel; permanent-water share {perm.mean() * 100:.1f}% -> {dest.name}")
    if rows_all:
        path = out / "flood_scenes.csv"
        old = list(csv.DictReader(open(path, encoding="utf-8"))) if path.exists() else []
        boxes_now = {r["box"] for r in rows_all}
        merged = [r for r in old if r["box"] not in boxes_now] + rows_all
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows_all[0]))
            w.writeheader()
            w.writerows(merged)
        log.info(f"scene table: {path.name} ({len(merged)} rows)")


if __name__ == "__main__":
    main()
