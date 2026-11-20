"""EXTERNAL 11 - WorldPop India 2020 constrained population, 100 m (one GeoTIFF, about 0.5-0.8 GB).

    uv run python etl/external/11_fetch_worldpop.py [--dry-run]
"""
import argparse

from ghats_dem import config
from ghats_dem.external.common import download_file, log, write_source


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cfg = config.load_external_cfg()["population"]
    dest = config.external_dir(*cfg["dest"].split("/"))
    log.info(f"{cfg['url']} -> {dest}")
    if a.dry_run:
        return
    res = download_file(cfg["url"], dest, timeout=600)
    log.info(res)
    if dest.exists():
        import rasterio
        with rasterio.open(dest) as d:                      # prove the file opens before declaring success
            log.info(f"opens OK: {d.width}x{d.height}, crs {d.crs}, nodata {d.nodata}")
        write_source(dest.parent, {"source": "WorldPop constrained 100 m, India 2020 (BSGM)", "url": cfg["url"], "licence": "CC BY 4.0",
                                   "note": "modelled estimate, not a census count"}, [dest])


if __name__ == "__main__":
    main()
