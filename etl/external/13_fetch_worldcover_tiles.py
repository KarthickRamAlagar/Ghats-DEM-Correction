"""EXTERNAL 13 - raw ESA WorldCover 10 m class tiles (3 x 3 degrees) for Tamil Nadu, for the exposure engines.
(Stage 04 of the DEM pipeline separately turns WorldCover into per-cell fractions for the correction models.)
Tiles over open sea do not exist on the server (404): they are skipped, that is expected.

    uv run python etl/external/13_fetch_worldcover_tiles.py [--dry-run]
"""
import argparse

from ghats_dem import config
from ghats_dem.external.common import download_file, log, worldcover_tiles, write_source
from ghats_dem.regions import build_regions, union_polygon


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cfg = config.load_external_cfg()["worldcover"]
    tiles = worldcover_tiles(union_polygon(build_regions()))
    out = config.external_dir("landcover", "worldcover")
    log.info(f"{len(tiles)} tiles: {tiles}")
    if a.dry_run:
        return
    got, sea = [], []
    for t in tiles:
        url = cfg["url"].format(**cfg, tile=t)
        dest = out / url.rsplit("/", 1)[-1]
        res = download_file(url, dest, tries=2, timeout=600)
        if "404" in res:
            sea.append(t)
            log.info(f"  {t}: not on the server (open sea)")
        else:
            log.info(f"  {t}: {res}")
            if not res.startswith("FAILED"):
                got.append(dest)
    write_source(out, {"source": "ESA WorldCover 10 m", "version": cfg["version"], "year": cfg["year"], "licence": "CC BY 4.0",
                       "classes": "10 tree, 20 shrub, 30 grass, 40 crop, 50 built, 60 bare, 70 snow, 80 water, 90 wetland, 95 mangrove, 100 moss",
                       "tiles_without_data": sea}, got)


if __name__ == "__main__":
    main()
