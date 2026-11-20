"""EXTERNAL 10 - geoBoundaries state (ADM1) and district (ADM2) polygons for India.   Seconds.

    uv run python etl/external/10_fetch_boundaries.py [--dry-run]
"""
import argparse

from ghats_dem import config
from ghats_dem.external.common import download_file, http_json, log, write_source


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cfg = config.load_external_cfg()["boundaries"]
    out = config.external_dir("boundaries", "geoboundaries")
    for level in cfg["levels"]:
        meta = http_json(cfg["api"].format(iso=cfg["iso"], level=level))
        dest = out / f"geoBoundaries-{cfg['iso']}-{level}.geojson"
        log.info(f"{level}: {meta.get('admUnitCount')} units, licence {meta.get('boundaryLicense')}")
        if a.dry_run:
            continue
        url = meta["gjDownloadURL"]
        alt = url.replace("https://github.com/wmgeolab/geoBoundaries/raw/", "https://media.githubusercontent.com/media/wmgeolab/geoBoundaries/")
        res = download_file(url, dest)
        if res.startswith("FAILED"):
            res = download_file(alt, dest)          # second route to the same file
        log.info(f"  {dest.name}: {res}")
        write_source(out, {"source": "geoBoundaries gbOpen", "api": cfg["api"], "licence": meta.get("boundaryLicense"),
                           "note": "check the licence before publishing"}, [dest] if dest.exists() else [])


if __name__ == "__main__":
    main()
