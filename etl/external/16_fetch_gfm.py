"""EXTERNAL 16 - Copernicus Global Flood Monitoring flood maps (EODC STAC, no login) for the river-flood focus boxes in config/external.yaml.
Layers: observed flood extent, exclusion mask, advisory flags. Existing files are skipped; a catalogue (items.csv) and SOURCE.json are written.

    uv run python etl/external/16_fetch_gfm.py --dry-run               # counts the items per box, downloads nothing
    uv run python etl/external/16_fetch_gfm.py --box kerala_lowlands   # one box
    uv run python etl/external/16_fetch_gfm.py
Known from the plains project: some ADVFLAG files return 404 on the server permanently (gaps, not errors); about 41% of items carry
anomaly_detected = True (undocumented meaning): keep the flag column and decide later.
"""
import argparse
import csv
import datetime as dt
import json
import time
from concurrent.futures import ThreadPoolExecutor

from ghats_dem import config
from ghats_dem.external.common import download_file, log, month_chunks, write_source


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--box", action="append", help="only this focus box (repeatable)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    from pystac_client import Client

    cfg = config.load_external_cfg()["gfm"]
    boxes = {k: v for k, v in cfg["focus_boxes"].items() if not a.box or k in a.box}
    start, end = dt.date.fromisoformat(cfg["start"]), min(dt.date.fromisoformat(cfg["end"]), dt.date.today())
    out = config.external_dir("flood_observed", "gfm")
    cat = Client.open(cfg["stac_url"])
    rows, jobs, refs = [], [], {}
    n_wild = 0
    for name, bbox in boxes.items():
        n_box = 0
        for d0, d1 in month_chunks(start, end, cfg["months"]):
            for k in range(8):                                  # the catalogue sometimes drops the connection
                try:
                    got = list(cat.search(collections=[cfg["collection"]], bbox=bbox, datetime=f"{d0}/{d1}", max_items=800).items())
                    break
                except Exception as e:  # noqa: BLE001
                    log.warning(f"  catalogue error {name} {d0}, try {k + 1}/8: {str(e)[:70]}")
                    time.sleep(10 * (k + 1))
                    cat = Client.open(cfg["stac_url"])
            else:
                raise SystemExit(f"cannot read the catalogue for {name} {d0}; run again (finished files are kept)")
            n_box += len(got)
            for it in got:
                p = it.properties
                row = {"box": name, "id": it.id, "datetime": str(it.datetime), "tile": p.get("Equi7Tile"), "flooded_pixels": p.get("flooded_pixels"),
                       "floodable_pixels": p.get("floodable_pixels"), "anomaly_detected": p.get("anomaly_detected"), "gfm_version": p.get("processing:version")}
                for key in cfg["layers"]:
                    if key in it.assets:
                        href = it.assets[key].href
                        if "*" in href:                      # a wildcard link, not a real file: counted as a gap
                            n_wild += 1
                            continue
                        local = out / key / f"{it.datetime:%Y}" / f"{it.datetime:%m}" / href.rsplit("/", 1)[-1]
                        jobs.append((href, local))
                        row[key] = str(local.relative_to(out))
                if "reference_water_mask" in it.assets:
                    href = it.assets["reference_water_mask"].href
                    refs[href] = out / "reference_water" / href.rsplit("/", 1)[-1]
                rows.append(row)
        log.info(f"{name}: {n_box} items {start}..{end}")
    jobs = list({str(d): (h, d) for h, d in jobs + [(h, d) for h, d in refs.items()]}.values())      # one scene touching two boxes is fetched once
    log.info(f"{len(rows)} items, {len(jobs)} files to fetch (existing files are skipped); {n_wild} links with a wildcard skipped as gaps")
    if not a.box:                                           # lets scripts/progress.py show done/total for the full run
        out.mkdir(parents=True, exist_ok=True)
        (out / "_plan.json").write_text(json.dumps({"files": len(jobs), "items": len(rows)}), encoding="utf-8")
    if a.dry_run:
        return
    done = {"ok": 0, "skip": 0, "fail": 0}
    with ThreadPoolExecutor(cfg["workers"]) as ex:
        for i, ((href, dest), res) in enumerate(zip(jobs, ex.map(lambda j: download_file(*j), jobs)), 1):
            done["ok" if res == "ok" else "skip" if res == "skip" else "fail"] += 1
            if res.startswith("FAILED"):
                log.warning(f"  {res} | {dest.name}")
            if i % 200 == 0:
                log.info(f"  {i}/{len(jobs)} files {done}")
    log.info(f"files: {done}")
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "items.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=sorted({k for r in rows for k in r}))
        w.writeheader()
        w.writerows(rows)
    write_source(out, {"source": "Copernicus Global Flood Monitoring (GFM), EODC STAC", "stac_url": cfg["stac_url"], "collection": cfg["collection"],
                       "focus_boxes": boxes, "date_range": [cfg["start"], cfg["end"]], "months": cfg["months"], "layers": cfg["layers"] + ["reference_water_mask"],
                       "items": len(rows), "licence": "check Copernicus / GFM terms before publishing; cite the Copernicus Emergency Management Service",
                       "note": "items are Equi7 300 km tiles at 20 m; flooded_pixels counts the whole tile, not the box"})


if __name__ == "__main__":
    main()
