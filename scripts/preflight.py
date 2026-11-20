"""PREFLIGHT - run this first on the faculty computer. Checks Python, packages, disk, credentials, internet and the region config.

    uv run python scripts/preflight.py
Every line is OK / WARN / FAIL. Fix FAILs before starting any download.
"""
from __future__ import annotations

import importlib
import shutil
import sys

import requests

from ghats_dem import config
from ghats_dem.regions import all_tiles, build_regions, tiles_by_region

bad = 0


def say(level: str, msg: str) -> None:
    global bad
    bad += level == "FAIL"
    print(f"[{level:<4}] {msg}")


def main() -> None:
    v = sys.version_info
    say("OK" if v >= (3, 11) else "FAIL", f"Python {v.major}.{v.minor}.{v.micro} (need 3.11 or newer)")
    for pkg in ["numpy", "scipy", "pandas", "pyarrow", "rasterio", "shapely", "h5py", "yaml", "earthaccess", "pystac_client",
                "planetary_computer", "dotenv", "pytest", "duckdb", "cdsapi", "xarray"]:
        try:
            importlib.import_module(pkg)
            say("OK", f"package {pkg}")
        except Exception as e:  # noqa: BLE001
            say("FAIL", f"package {pkg}: {e}")
    config.DATA_ROOT.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(config.DATA_ROOT).free / 1e9
    say("OK" if free >= 150 else "WARN" if free >= 60 else "FAIL", f"free disk at {config.DATA_ROOT}: {free:.0f} GB (150+ comfortable, 60 minimum with cleanup)")
    say("OK" if config.EARTHDATA_USERNAME and config.EARTHDATA_PASSWORD else "FAIL", "Earthdata credentials in .env (ICESat-2)")
    say("OK" if config.CDSE_CLIENT_ID and config.CDSE_CLIENT_SECRET else "WARN", "CDSE credentials in .env (only for optional Sentinel-1)")
    say("OK" if config.BHUVAN_USERNAME else "WARN", "Bhuvan username in .env (only used by you for the manual CartoDEM download)")
    for name, url in [("NASA Earthdata", "https://urs.earthdata.nasa.gov"), ("Planetary Computer", "https://planetarycomputer.microsoft.com/api/stac/v1"), ("Bhoonidhi API", "https://bhoonidhi-api.nrsc.gov.in/data/collections"),
                      ("Copernicus Data Space", "https://identity.dataspace.copernicus.eu"), ("PyPI", "https://pypi.org"),
                      ("CHIRPS rainfall", "https://data.chc.ucsb.edu/products/CHIRPS/v3.0/daily/final/"), ("GFM flood maps (EODC)", "https://stac.eodc.eu/api/v1"),
                      ("WorldPop", "https://data.worldpop.org"), ("VIDA buildings (Source Coop)", "https://data.source.coop"), ("geoBoundaries", "https://www.geoboundaries.org"),
                      ("ESA WorldCover (S3)", "https://esa-worldcover.s3.eu-central-1.amazonaws.com"), ("Overpass (OSM)", "https://overpass-api.de/api/status"),
                      ("India Data Portal (APY)", "https://ckandev.indiadataportal.com"), ("Copernicus EWDS (GloFAS)", "https://ewds.climate.copernicus.eu/api")]:
        try:
            r = requests.get(url, timeout=15)
            say("OK" if r.status_code < 500 else "WARN", f"{name} reachable (HTTP {r.status_code})")
        except Exception as e:  # noqa: BLE001
            say("FAIL" if name in ("NASA Earthdata", "Planetary Computer") else "WARN", f"{name} NOT reachable: {type(e).__name__} (is the network/proxy blocking it?)")
    say("OK" if config.CDSAPI_KEY else "WARN", "CDSAPI_KEY in .env (only for GloFAS river discharge)")
    say("OK" if config.DATA_GOV_IN_KEY else "WARN", "DATA_GOV_IN_KEY in .env (only for the NIN health-facilities table)")
    say("OK" if (config.BHOONIDHI_USER_ID and config.BHOONIDHI_PASSWORD) else "WARN", "BHOONIDHI_USER_ID / BHOONIDHI_PASSWORD in .env (CartoDEM download by API, etl/03a)")
    regs = build_regions()
    by = tiles_by_region(regs)
    say("OK", "regions: " + ", ".join(f"{k} {len(v)} tiles" for k, v in by.items()) + f", union {len(all_tiles(regs))}")
    print("\nResult:", "FIX THE FAILs ABOVE" if bad else "ready")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
