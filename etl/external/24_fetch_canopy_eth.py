"""EXTERNAL 24 - ETH Lang 2023 canopy height (10 m, 2020), only the 3-degree tiles that touch Tamil Nadu, into data/external/canopy_height/.

Stage 04 (`--sources canopy`) reads these GeoTIFFs for the canopy-bias term. A tile the server does not have (sea) is simply skipped.

    uv run python etl/external/24_fetch_canopy_eth.py --dry-run
    uv run python etl/external/24_fetch_canopy_eth.py
"""
import argparse

from ghats_dem import config
from ghats_dem.external.common import download_file, log, worldcover_tiles, write_source
from ghats_dem.regions import build_regions, union_polygon


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cfg = config.load_external_cfg()["canopy_eth"]
    tiles = worldcover_tiles(union_polygon(build_regions()))          # same 3-degree naming as WorldCover
    log.info(f"{len(tiles)} tiles: {tiles}")
    if a.dry_run:
        return
    out = config.DATA_ROOT / config.load_pipeline_cfg()["canopy_height"]["dir"]
    got = []
    for t in tiles:
        dest = out / f"ETH_GlobalCanopyHeight_10m_2020_{t}_Map.tif"
        r = download_file(cfg["url"].format(tile=t), dest, timeout=300)
        log.info(f"  {t}: {r}")
        if r in ("ok", "skip"):
            got.append(dest)
    write_source(out, {"name": "ETH Global Canopy Height 2020 (Lang et al. 2023)", "url": "https://langnico.github.io/globalcanopyheight/",
                       "licence": "CC BY 4.0"}, got)
    log.info(f"done: {len(got)} of {len(tiles)} tiles on disk")


if __name__ == "__main__":
    main()
