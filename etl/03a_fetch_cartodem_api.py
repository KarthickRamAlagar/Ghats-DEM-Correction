"""STAGE 03a - Download CartoDEM for Tamil Nadu from the Bhoonidhi open-data API (no portal clicking). Needs a free Bhoonidhi login.

    uv run python etl/03a_fetch_cartodem_api.py --list       # search only: how many items, how big is one, nothing downloaded
    uv run python etl/03a_fetch_cartodem_api.py --limit 2    # download 2 items to see what a file looks like
    uv run python etl/03a_fetch_cartodem_api.py              # download everything that touches Tamil Nadu (resumable)
    uv run python etl/03_index_cartodem.py                   # then: how many of the 20 tiles are covered

Put BHOONIDHI_USER_ID and BHOONIDHI_PASSWORD in .env (register at https://bhoonidhi.nrsc.gov.in/bhoonidhi/login.html).
The published limit is 2 downloads per minute, so every file costs about 30 seconds; the script prints the total time before it starts.
"""
from __future__ import annotations

import argparse
import json
import time

from ghats_dem import config
from ghats_dem.fetchers import bhoonidhi as B
from ghats_dem.io_utils import get_logger, human_time, write_json
from ghats_dem.regions import all_tiles, build_regions, union_polygon

log = get_logger("03a_cartodem_api", config.LOGS_DIR / "03a_fetch_cartodem_api.log")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true", help="search only; write the item list and stop")
    ap.add_argument("--limit", type=int, default=0, help="download only the first N items (0 = all)")
    ap.add_argument("--datetime", default=None, help='optional STAC date filter, e.g. "2005-01-01T00:00:00Z/2026-11-30T23:59:59Z" (normally not needed)')
    ap.add_argument("--collection", default=B.COLLECTION)
    ap.add_argument("--yes", action="store_true", help="download even if there are more than 80 items")
    args = ap.parse_args()

    regions = build_regions()
    poly, tiles = union_polygon(regions), all_tiles(regions)
    client = B.BhoonidhiClient(config.BHOONIDHI_USER_ID, config.BHOONIDHI_PASSWORD)
    client.login()
    log.info(f"logged in; searching {args.collection} over {len(tiles)} tiles")

    items = []
    for k, box in enumerate(B.tile_boxes(tiles), 1):
        found = list(client.search_bbox(box, collection=args.collection, datetime=args.datetime))
        items += found
        if k % 5 == 0 or k == len(tiles):
            log.info(f"  searched {k}/{len(tiles)} tiles, {len(B.unique_by_id(items))} unique items so far")
    items = B.filter_to_region(B.unique_by_id(items), poly)
    facts = B.describe_items(items)
    out_dir = config.DATA_ROOT / "raw" / "cartodem"
    write_json(out_dir / "bhoonidhi_items.json", {"collection": args.collection, "facts": facts, "items": items})
    log.info(f"{facts['items']} items touch Tamil Nadu; footprint width {facts.get('width_deg')} deg, height {facts.get('height_deg')} deg; not downloadable (Online=N): {facts['not_online']}")
    log.info(f"example id: {facts['example_id']}   example properties: {json.dumps(facts['example_properties'], default=str)[:600]}")
    if not items:
        log.error("No items found. Try --datetime with a wide range, or send this log to your helper.")
        raise SystemExit(2)
    if args.list:
        log.info(f"list written to {out_dir / 'bhoonidhi_items.json'}; nothing downloaded")
        return

    todo = [i for i in items if str((i.get("properties") or {}).get("Online", "Y")).upper() != "N"]
    tiles_dir, dl_dir = out_dir / "tiles", out_dir / "downloads"
    done_marks = {p.stem for p in dl_dir.glob("*.done")} if dl_dir.exists() else set()
    todo = [i for i in todo if i["id"] not in done_marks and not (tiles_dir / f"{i['id']}.tif").exists()]
    if args.limit:
        todo = todo[: args.limit]
    log.info(f"{len(todo)} to download (about {human_time(len(todo) * B.DOWNLOAD_GAP_S)} at the published limit of 2 per minute)")
    if len(todo) > 80 and not args.yes:
        log.error(f"{len(todo)} items is more than expected for 20 one-degree tiles (the portal's tiles may be small, so this could take hours). Look at the footprint size above, then add --yes to go on.")
        raise SystemExit(3)

    failed, got = [], 0
    for k, it in enumerate(todo, 1):
        iid = it["id"]
        raw = dl_dir / f"{iid}.download"
        try:
            n = client.download(iid, raw, collection=args.collection)
            files = B.unpack(raw, tiles_dir)
            if not files:
                log.warning(f"  {iid}: {n:,} bytes saved as {raw.name} but it is not a GeoTIFF or a zip with one; send the first bytes: {raw.read_bytes()[:16]!r}")
                failed.append(iid)
            else:
                (dl_dir / f"{iid}.done").write_text("ok", encoding="utf-8"); got += len(files)
                log.info(f"  [{k}/{len(todo)}] {iid}: {n / 1e6:.1f} MB -> {', '.join(f.name for f in files)}")
        except Exception as e:  # noqa: BLE001
            log.warning(f"  [{k}/{len(todo)}] {iid} FAILED: {e}")
            failed.append(iid)
        if k < len(todo):
            time.sleep(B.DOWNLOAD_GAP_S)
    log.info(f"done: {got} GeoTIFFs in {tiles_dir}; failed: {len(failed)} {failed[:10]}. Next: uv run python etl/03_index_cartodem.py")


if __name__ == "__main__":
    main()
