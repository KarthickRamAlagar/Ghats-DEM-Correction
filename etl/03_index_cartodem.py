"""STAGE 03 - Check the CartoDEM files you downloaded by hand (Bhuvan / Bhoonidhi) against the tiles Tamil Nadu needs.

    uv run python etl/03_index_cartodem.py --checklist   # BEFORE downloading: writes the list of tiles to fetch
    uv run python etl/03_index_cartodem.py               # AFTER downloading: indexes files, reports gaps

Put the downloaded GeoTIFFs (any file names) in  data/raw/cartodem/tiles/ . Gaps are reported, never guessed.
"""
from __future__ import annotations

import argparse

from ghats_dem import config
from ghats_dem.fetchers import cartodem as CD
from ghats_dem.io_utils import get_logger, write_json
from ghats_dem.regions import all_tiles, build_regions, tiles_by_region

log = get_logger("03_cartodem", config.LOGS_DIR / "03_index_cartodem.log")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--checklist", action="store_true", help="write the CSV of tiles to download and stop")
    args = ap.parse_args()
    regions = build_regions()
    tiles, by_region = all_tiles(regions), tiles_by_region(regions)

    if args.checklist:
        p = CD.write_checklist(tiles, by_region, config.DATA_META / "cartodem_download_checklist.csv")
        log.info(f"{len(tiles)} tiles listed in {p}  (centre lat/lon given for the Bhuvan map search)")
        return

    entries = CD.index_tiles(CD.tile_dir(), config.DATA_META / "cartodem_index.json")
    rep = CD.coverage_report(tiles, entries)
    write_json(config.DATA_META / "cartodem_coverage.json", rep)
    log.info(f"{len(entries)} files indexed; fully covered tiles: {sum(v >= 0.999 for v in rep['coverage'].values())}/{len(tiles)}")
    if rep["partial"]:
        log.warning(f"partly covered ({len(rep['partial'])}): {rep['partial']}")
    if rep["missing"]:
        log.warning(f"MISSING ({len(rep['missing'])}): {rep['missing']}")
    if rep["unreadable"]:
        log.warning(f"unreadable files: {rep['unreadable']}")
    if not (rep["partial"] or rep["missing"] or rep["unreadable"]):
        log.info("CartoDEM coverage complete.")


if __name__ == "__main__":
    main()
