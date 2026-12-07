"""check_sdg_data.py - which data does each SDG feature need, and is it on this machine?  Read-only, prints a table.

    uv run python scripts/check_sdg_data.py

Status: READY (found, and covers Tamil Nadu where it says so), PARTIAL (found but the box does not cover Tamil Nadu, or too few files),
MISSING (not found). It never downloads anything. Paste the output back so the missing pieces can be fetched first.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
TN = (76.2, 8.0, 80.4, 13.7)  # west, south, east, north


def files(rel: str, pats=("*",)):
    d = ROOT / rel
    if not d.exists():
        return []
    out = []
    for p in pats:
        out += [f for f in d.rglob(p) if f.is_file()]
    return out


def covers_tn(rel: str):
    """Read bbox_wsen from SOURCE.json / MANIFEST in that folder, if any: True / False / None (unknown)."""
    d = ROOT / rel
    for f in list(d.rglob("SOURCE.json"))[:20] if d.exists() else []:
        try:
            b = json.loads(f.read_text(encoding="utf-8")).get("bbox_wsen")
        except Exception:  # noqa: BLE001
            continue
        if b and len(b) == 4:
            return b[0] <= TN[0] + 0.5 and b[1] <= TN[1] + 0.5 and b[2] >= TN[2] - 0.5 and b[3] >= TN[3] - 0.5
    return None


def mb(fs):
    return sum(f.stat().st_size for f in fs) / 1e6


CHECKS = [
    # (feature, what it needs, folder, patterns, minimum files, must cover TN?)
    ("Place chain, Flood maps, what-if (raw vs corrected)", "Corrected DEM tiles", "data/final/corrected_rasters", ("corrected_dem_*.tif",), 20, False),
    ("Place chain: people", "WorldPop 2020 raster", "data/external/population", ("*.tif",), 1, False),
    ("Place chain: cropland", "ESA WorldCover tiles", "data/external/landcover", ("*.tif",), 4, False),
    ("Place chain: buildings", "VIDA building footprints", "data/external/buildings", ("*.parquet",), 1, True),
    ("District SDG tabs", "district_exposure.csv, districts.csv", "data/final/hazard", ("district_exposure.csv", "districts.csv"), 2, False),
    ("SDG 12 main crops", "India crop statistics (APY) for Tamil Nadu", "data/external/crops", ("*.csv", "*.parquet"), 1, False),
    ("SDG 11 health facilities", "NIN health facilities / OSM", "data/external/health_facilities", ("*.csv",), 1, False),
    ("Per-year bars, 'Ever flooded 2019-2026', conservative/upper bound", "Copernicus GFM scene files for Tamil Nadu (one file per scene)", "data/external/flood_observed", ("*.tif",), 50, True),
    ("Future prediction: District outlook", "Per-year district exposure (built from the GFM scenes above)", "data/final/hazard", ("district_exposure_by_year*.csv",), 1, False),
    ("Future prediction: Rain what-if", "CHIRPS daily rainfall for Tamil Nadu", "data/external/rainfall", ("*.tif", "*.npz", "*.nc"), 100, True),
    ("Future prediction: Place forecast", "GloFAS river discharge for Tamil Nadu", "data/external/glofas", ("*.nc",), 1, True),
    ("River-rise what-if (HAND, like the video)", "River network (OSM waterways) to measure height above the nearest river", "data/external/osm", ("*.geojson", "*.gpkg", "*.parquet", "*.json"), 1, True),
]


def main() -> None:
    print(f"Root: {ROOT}\nTamil Nadu box (W,S,E,N): {TN}\n")
    rows = []
    for feat, need, rel, pats, minimum, tn in CHECKS:
        fs = files(rel, pats)
        c = covers_tn(rel) if tn else None
        if len(fs) == 0:
            st = "MISSING"
        elif len(fs) < minimum or (tn and c is False):
            st = "PARTIAL"
        else:
            st = "READY" if (not tn or c) else "READY?"  # READY? = files found, but no SOURCE.json box to confirm Tamil Nadu
        rows.append((st, feat, need, len(fs), mb(fs), c))
    w = max(len(r[1]) for r in rows)
    for st, feat, need, n, size, c in rows:
        cov = "" if c is None else (" | covers TN" if c else " | box does NOT cover TN")
        print(f"[{st:8}] {feat:<{w}}  needs: {need}  ({n} files, {size:,.0f} MB{cov})")
    print("\nREADY? = files exist but nothing records which area they cover; check by hand.")
    print("Every MISSING or PARTIAL line is a fetch to do before that feature can show real numbers (until then it shows No data).")


if __name__ == "__main__":
    main()
