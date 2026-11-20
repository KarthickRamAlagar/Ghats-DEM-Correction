"""EXTERNAL 21 - inventory of data/external: what is there, how big, what is still missing (including the manual items). Writes data/external/MANIFEST.json.

    uv run python etl/external/21_check_external.py
"""
import json

from ghats_dem import config
from ghats_dem.external.common import log
from ghats_dem.io_utils import human_bytes, write_json

EXPECT = {  # folder under data/external -> (glob pattern, minimum files, what to run)
    "boundaries/geoboundaries": ("*.geojson", 2, "etl/external/10_fetch_boundaries.py"),
    "population/worldpop": ("*.tif", 1, "etl/external/11_fetch_worldpop.py"),
    "buildings/vida": ("*.parquet", 100, "etl/external/12_fetch_buildings_vida.py"),
    "landcover/worldcover": ("*.tif", 10, "etl/external/13_fetch_worldcover_tiles.py"),
    "osm": ("osm_*.json", 100, "etl/external/14_fetch_osm.py"),
    "rainfall/chirps": ("chirps_*.npz", 19, "etl/external/15_fetch_chirps.py"),
    "flood_observed/gfm": ("**/*.tif", 100, "etl/external/16_fetch_gfm.py"),
    "glofas/historical": ("*.nc", 21, "etl/external/17_fetch_glofas.py --history"),
    "landslides": ("**/*.csv", 1, "etl/external/18_fetch_landslides.py"),
    "crops/apy": ("*.csv", 1, "etl/external/19_fetch_apy.py"),
    "health_facilities": ("*.csv", 1, "etl/external/20_fetch_health_nin.py"),
    "canopy_height": ("*.tif", 1, "MANUAL: GLAD/ETH canopy height GeoTIFFs"),
    "costs_norms": ("*.pdf", 1, "MANUAL: MHA SDRF/NDRF norms PDF"),
}


def tamil_nadu_minimums() -> dict:
    """Minimum file counts from the real study region (the fixed numbers above date from the old Ghats window)."""
    from ghats_dem.external.common import pieces_in_polygon, worldcover_tiles
    from ghats_dem.regions import build_regions, union_polygon

    poly, cfg = union_polygon(build_regions()), config.load_external_cfg()
    return {"landcover/worldcover": len(worldcover_tiles(poly)),
            "osm": len(pieces_in_polygon(poly, float(cfg["osm"]["piece_deg"]))),
            "buildings/vida": len(pieces_in_polygon(poly, float(cfg["buildings"]["piece_deg"])))}


def main() -> None:
    root = config.DATA_EXTERNAL
    mins = tamil_nadu_minimums()
    report, missing = {}, []
    for rel, (pat, minimum, how) in EXPECT.items():
        minimum = mins.get(rel, minimum)
        d = root / rel
        files = [f for f in d.glob(pat) if f.is_file()] if d.exists() else []
        size = sum(f.stat().st_size for f in files)
        status = "OK" if len(files) >= minimum else ("PARTIAL" if files else "MISSING")
        report[rel] = {"files": len(files), "size": human_bytes(size), "status": status, "has_SOURCE_json": (d / "SOURCE.json").exists(), "how": how}
        if status != "OK":
            missing.append(rel)
        log.info(f"{status:<8} {rel:<26} {len(files):>7} files {human_bytes(size):>10}   {'' if status == 'OK' else '-> ' + how}")
    write_json(root / "MANIFEST.json", report)
    log.info(f"missing or partial: {missing or 'none'}. Manifest: {root / 'MANIFEST.json'}")


if __name__ == "__main__":
    main()
