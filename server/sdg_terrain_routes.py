"""SDG routes (Tamil Nadu): low-lying-land exposure and recovery need, built by scripts/build_sdg.py.

Everything is read from data/final/sdg/. A missing file answers 404 with the command to run: no placeholder numbers are ever returned.
/api/sdg/version stays in routes.py (the footer of every PDF).
"""
from __future__ import annotations

import json
import math
import time
from functools import lru_cache

from fastapi import APIRouter, HTTPException

from paths import DATA_FINAL

router = APIRouter(prefix="/api/sdg/terrain", tags=["sdg-terrain"])
SDG = DATA_FINAL / "sdg"
CMD = "uv run python scripts/build_sdg.py"
_c: dict = {}


def _read(name: str):
    p = SDG / name
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"{name} not built yet. Run: {CMD}   (needs the fitted model: uv run python scripts/train_final_maths.py)")
    m = p.stat().st_mtime
    hit = _c.get(name)
    if hit and hit[0] == m:
        return hit[1]
    d = json.loads(p.read_text(encoding="utf-8"))
    _c[name] = (m, d)
    return d


@router.get("/summary")
def summary():
    d = _read("tn_sdg.json")
    return {k: v for k, v in d.items() if k != "districts"} | {"n_districts": len(d["districts"])}


@router.get("/districts")
def districts(threshold_m: float | None = None):
    """One row per district for one threshold (default 5 m)."""
    d = _read("tn_sdg.json")
    t = float(threshold_m if threshold_m is not None else d["default_threshold_m"])
    if t not in [float(x) for x in d["thresholds_m"]]:
        raise HTTPException(status_code=400, detail=f"threshold_m must be one of {d['thresholds_m']}")
    rows = []
    for r in d["districts"]:
        e = next((x for x in r["by_threshold"] if float(x["threshold_m"]) == t), {})
        rows.append({"id": r["id"], "name": r["name"], "kind": r["kind"], "area_km2": r["area_km2"], "land_km2": r["land_km2"], "n_land_points": r["n_land_points"], **e})
    return {"threshold_m": t, "district_kind": d["district_kind"], "rows": rows, "population_available": d["population_available"]}


@router.get("/geojson")
def geojson():
    return _read("districts.geojson")


@lru_cache(maxsize=1)
def _shapes(mtime: float):
    from shapely.geometry import shape
    g = json.loads((SDG / "districts.geojson").read_text(encoding="utf-8"))
    return [(f["properties"]["id"], f["properties"]["name"], shape(f["geometry"])) for f in g["features"]]


@router.get("/point")
def point(lat: float, lon: float, raw_z: float, corrected_z: float | None = None, ref_z: float | None = None, rise_m: float = 5.0, half_width_m: float | None = None):
    """Is this place at or below `rise_m` metres above sea level, by the raw DEM and by the corrected DEM?
    raw_z, corrected_z and ref_z (the ICESat-2 laser height, optional) are golden-table heights (ellipsoid-based); they are converted with the fitted geoid offset."""
    d = _read("tn_sdg.json")
    if not (0.25 <= rise_m <= 20):
        raise HTTPException(status_code=400, detail="rise_m must be between 0.25 and 20")
    if not (76.0 <= lon <= 80.6 and 7.8 <= lat <= 13.8):
        raise HTTPException(status_code=400, detail="This place is outside Tamil Nadu. No numbers are given outside the study region.")
    from ghats_dem.sdg import datum
    n = float(datum.offset([lat], [lon], d["datum"])[0])
    h_raw = raw_z + n
    h_cor = None if corrected_z is None else corrected_z + n
    h_ref = None if ref_z is None else ref_z + n
    hw = half_width_m
    def status(h):
        if h is None:
            return None
        if hw is None:
            return "below" if h <= rise_m else "above"
        return "below" if h + hw <= rise_m else "above" if h - hw > rise_m else "uncertain"
    dist = None
    p = SDG / "districts.geojson"
    if p.exists():
        from shapely.geometry import Point
        pt = Point(lon, lat)
        for i, name, g in _shapes(p.stat().st_mtime):
            if g.contains(pt):
                dist = {"id": i, "name": name}
                break
    return {"lat": lat, "lon": lon, "rise_m": rise_m, "geoid_offset_m": round(n, 2), "height_msl_raw_m": round(h_raw, 2), "height_msl_corrected_m": None if h_cor is None else round(h_cor, 2),
            "height_msl_reference_m": None if h_ref is None else round(h_ref, 2),
            "raw_status": status(h_raw), "corrected_status": status(h_cor), "reference_status": status(h_ref) if h_ref is not None else None,
            "changed_by_correction": (status(h_raw) != status(h_cor)) if h_cor is not None else None, "district": dist,
            "interval_half_width_m": hw, "note": "Terrain what-if. No tide, surge, rain or drainage physics. Not a forecast.",
            "built_utc": d.get("generated_utc")}
