"""SDG impact API for Tamil Nadu, /api/sdg/*. Same shape as the ML prototype's SDG API, built from the Maths project's own tables.

Reads small tables from data/final/hazard (h01 to h03) and config/sdg_norms.yaml + config/sdg_economy.yaml.
Everything is OBSERVED flood exposure (Copernicus GFM, four mapped flood areas) x documented unit costs = estimated recovery need.
A missing value is returned as null and the page shows "No data". It is NOT a forecast and NOT a release decision.
The terrain what-if (land at or below H m, raw vs corrected DEM) lives in sdg_terrain_routes.py and is used by the place chain.
"""
from __future__ import annotations

import base64
import json
import math
import re
import struct
import zlib
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from fastapi import APIRouter, HTTPException

from paths import DATA, DATA_FINAL, ROOT

router = APIRouter(prefix="/api/sdg", tags=["sdg"])
HAZ = DATA_FINAL / "hazard"
CFG = ROOT / "config"
EXT = DATA / "external"
RASTERS = DATA_FINAL / "corrected_rasters"
SDG_TERRAIN = DATA_FINAL / "sdg"
KM_DEG = 111.195
CMD_YEARLY = "uv run python etl/hazard/h04_flood_by_year.py"
CMD_HAZARD = "uv run python etl/hazard/h02_district_exposure.py"

LIMITATIONS = [
    "Observed flood extent comes from Copernicus GFM (Sentinel-1 radar) and was fetched for four flood areas only: Chennai coast, Cuddalore and Ponnaiyar, Cauvery delta, Tamirabarani south. Districts outside them have no flood data and show No data, never zero.",
    "Radar is weak under dense vegetation, in cities and on flat sand, so real flooding is probably higher in those places. Chennai city shows 0 people in observed flood although it flooded in 2015, 2021 and 2023, which is this limit at work.",
    "Exposure is people and cropland inside the observed flood footprint. It is not casualties and not damage.",
    "Population is a 2020 WorldPop modelled snapshot. Cropland is ESA WorldCover 2021 class 40 (no crop type or yield).",
    "Recovery need = relief cash per household (Rs 2,000 to 6,000, announced for Cyclones Fengal and Michaung) + crop input subsidy per hectare (Rs 3,000 to 20,000, G.O. (Ms) No. 09 of 04.01.2022). The crop line is a ceiling: it applies only where crop loss is 33% or more.",
    "House damage is not in the total: no Tamil Nadu per-unit house rate was found. Housing is not added to the need.",
    "Household size is the 2011 census state average (3.90), not a district value.",
    "The Maths corrected DEM is used for the terrain what-if (land at or below a chosen height). It is not claimed to improve the observed-flood numbers.",
    "Macro and micro figures are scale and context only. GSDP is a constant-price figure from a news report of the MoSPI release; two nutrition figures are read off a chart.",
    "This is a decision-support estimate of recovery need. It does not authorise any release of funds.",
]


# ---------------------------------------------------------------- config and tables
@lru_cache(maxsize=1)
def _norms() -> dict:
    return yaml.safe_load((CFG / "sdg_norms.yaml").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _econ() -> dict:
    return yaml.safe_load((CFG / "sdg_economy.yaml").read_text(encoding="utf-8"))


def _clean(v):
    if v is None:
        return None
    if isinstance(v, (np.floating, float)):
        v = float(v)
        return None if (math.isnan(v) or math.isinf(v)) else v
    if isinstance(v, (np.integer,)):
        return int(v)
    return v


_cache: dict = {}


def _stamp(*ps):
    return tuple(p.stat().st_mtime if p.exists() else 0 for p in ps)


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def _table(year: int | None = None, bound: str = "lower") -> pd.DataFrame:
    """One row per district with exposure, coverage, economics and services. Rebuilt when the CSV changes."""
    p, q = HAZ / "district_exposure.csv", HAZ / "districts.csv"
    if not p.exists():
        raise HTTPException(status_code=503, detail=f"{p.name} not found. Run: {CMD_HAZARD}")
    py = HAZ / "district_exposure_by_year.csv"
    bound = "upper" if bound == "upper" else "lower"
    if year is not None and not py.exists():
        raise HTTPException(status_code=404, detail=f"Per-year table not built. Run: {CMD_YEARLY}")
    st = (_stamp(p, q, py, CFG / "sdg_norms.yaml"), year, bound)
    if _cache.get("st") == st:
        return _cache["df"]
    d = pd.read_csv(p)
    if year is not None:
        yy = pd.read_csv(py)
        yy = yy[(yy["year"] == int(year)) & (yy["bound"] == bound)].set_index("district")
        d["population_in_observed_flood"] = d["district"].map(yy["people_exposed"]).fillna(0.0)
        d["cropland_km2_in_observed_flood"] = d["district"].map(yy["cropland_km2_exposed"]).fillna(0.0)
    if q.exists():
        c = pd.read_csv(q)[["district", "centroid_lon", "centroid_lat"]]
        d = d.merge(c, on="district", how="left")
    n = _norms()
    hh_lo, hh_hi = float(n["household_size"]["low"]), float(n["household_size"]["high"])
    rc_lo, rc_hi = float(n["relief_cash_low_per_household"]["value"]), float(n["relief_cash_per_household"]["value"])
    cr_lo, cr_hi = float(n["crop_loss_per_ha"]["low"]["value"]), float(n["crop_loss_per_ha"]["high"]["value"])
    pop = d["population"].replace(0, np.nan)
    crop_ha = d["cropland_km2"].replace(0, np.nan)
    d["cover_pop"] = (d["population_in_flood_data_area"] / pop).clip(upper=1).fillna(0)
    d["cover_crop"] = (d["cropland_km2_in_flood_data_area"] / crop_ha).clip(upper=1).fillna(0)
    d["coverage"] = np.maximum(d["cover_pop"], d["cover_crop"])
    d["has_flood_data"] = d["coverage"] > 0
    d["people_exposed"] = d["population_in_observed_flood"]
    d["cropland_ha_exposed"] = d["cropland_km2_in_observed_flood"] * 100.0
    d["district_pop"] = d["population"]
    d["district_cropland_ha"] = d["cropland_km2"] * 100.0
    d["households_min"] = d["people_exposed"] / hh_hi
    d["households_max"] = d["people_exposed"] / hh_lo
    d["relief_cash_min"] = d["households_min"] * rc_lo
    d["relief_cash_max"] = d["households_max"] * rc_hi
    d["crop_min"] = d["cropland_ha_exposed"] * cr_lo
    d["crop_max"] = d["cropland_ha_exposed"] * cr_hi
    d["need_min"] = d["relief_cash_min"] + d["crop_min"]
    d["need_max"] = d["relief_cash_max"] + d["crop_max"]
    for col in ("people_exposed", "cropland_ha_exposed", "households_min", "households_max", "relief_cash_min", "relief_cash_max", "crop_min", "crop_max", "need_min", "need_max"):
        d.loc[~d["has_flood_data"], col] = np.nan       # outside the mapped flood areas: No data, never zero
    d["pct_pop"] = 100 * d["people_exposed"] / pop
    d["pct_cropland"] = 100 * d["cropland_ha_exposed"] / (crop_ha * 100.0)
    d["key"] = d["district"].map(_slug)
    _cache.update(st=st, df=d)
    return d


def _pick(min_cover: float, year: int | None = None, bound: str = "lower"):
    d = _table(year, bound)
    return d[d["coverage"] >= max(min_cover, 1e-9)], len(d)


def _sum(x: pd.DataFrame, col: str):
    s = x[col]
    return None if s.isna().all() else float(s.sum())


def _totals(x: pd.DataFrame) -> dict:
    return {"districts": int(len(x)), "people_exposed": _sum(x, "people_exposed"), "cropland_ha_exposed": _sum(x, "cropland_ha_exposed"),
            "households_min": _sum(x, "households_min"), "households_max": _sum(x, "households_max"),
            "relief_cash_min": _sum(x, "relief_cash_min"), "relief_cash_max": _sum(x, "relief_cash_max"),
            "crop_min": _sum(x, "crop_min"), "crop_max": _sum(x, "crop_max"), "need_min": _sum(x, "need_min"), "need_max": _sum(x, "need_max"),
            "district_pop": float(x["district_pop"].sum()), "district_cropland_ha": float(x["district_cropland_ha"].sum()),
            "housing_ceiling": None, "buildings_exposed": None}


def _economics(t: dict) -> dict:
    """Micro and macro reading of the need. Scale only."""
    e = _econ()
    hh = float(e["census_2011"]["average_household_size"])
    mr, mu = float(e["micro"]["mpce_rural_2023_24"]["value_inr"]), float(e["micro"]["mpce_urban_2023_24"]["value_inr"])
    gsdp = float(e["macro"]["gsdp_2024_25_constant"]["value_inr_crore"]) * 1e7
    pci = float(e["macro"]["per_capita_income_2024_25_constant"]["value_inr"])
    need_lo, need_hi = t.get("need_min"), t.get("need_max")
    hh_hi = t.get("households_max")
    out = {"household_size": hh, "household_monthly_spend_rural": mr * hh, "household_monthly_spend_urban": mu * hh, "gsdp_inr": gsdp, "per_capita_income": pci,
           "need_share_of_gsdp_pct": None, "relief_months_of_rural_spend": None, "need_per_exposed_person": None, "exposed_people_share_of_state_pct": None}
    if need_hi is not None:
        out["need_share_of_gsdp_pct"] = [None if need_lo is None else 100 * need_lo / gsdp, 100 * need_hi / gsdp]
    rc = float(_norms()["relief_cash_per_household"]["value"])
    out["relief_months_of_rural_spend"] = rc / (mr * hh)
    if t.get("people_exposed"):
        out["need_per_exposed_person"] = [None if need_lo is None else need_lo / t["people_exposed"], None if need_hi is None else need_hi / t["people_exposed"]]
        out["exposed_people_share_of_state_pct"] = 100 * t["people_exposed"] / float(_econ()["census_2011"]["population"])
    return out


def _rows(df: pd.DataFrame, cols: list[str]):
    return [{k: _clean(v) for k, v in r.items()} for r in df[cols].to_dict(orient="records")]


def _years() -> list[int]:
    py = HAZ / "district_exposure_by_year.csv"
    if not py.exists():
        return []
    try:
        return sorted(int(v) for v in pd.read_csv(py, usecols=["year"])["year"].unique())
    except Exception:  # noqa: BLE001
        return []


# ---------------------------------------------------------------- meta, summary, districts
@router.get("/meta")
def meta():
    n, e = _norms(), _econ()
    d = _table()
    boxes = _boxes()
    return {
        "label": "Estimated recovery need from observed flood exposure in Tamil Nadu. Not a forecast. Not a release decision.",
        "region": "Tamil Nadu", "currency": "INR", "years": [], "years_note": "Per-year flood footprints are not built yet. Run etl/hazard/h01_flood_frequency.py with a per-year option to add them.",
        "ever_label": "Ever flooded in the mapped areas (GFM scenes 2019-2025)",
        "flood_areas": [{"id": k, "label": k.replace("_", " ").title(), "bbox": v["bbox"]} for k, v in boxes.items()],
        "districts_total": int(len(d)), "districts_with_flood_data": int(d["has_flood_data"].sum()),
        "assumptions": {
            "crop_loss_per_ha": {"low": n["crop_loss_per_ha"]["low"], "high": n["crop_loss_per_ha"]["high"]},
            "relief_cash_per_household": {"low": n["relief_cash_low_per_household"], "high": n["relief_cash_per_household"]},
            "household_size": n["household_size"], "house_damage": n["house_damage"]},
        "years": _years(), "economy": e, "limitations": LIMITATIONS,
        "coverage_options": [{"id": "0.01", "label": "Any flood-data coverage"}, {"id": "0.5", "label": "At least 50% covered"}, {"id": "0.99", "label": "At least 99% covered"}],
    }


@router.get("/summary")
def summary(min_cover: float = 0.01, year: int | None = None, bound: str = "lower"):
    x, n_all = _pick(min_cover, year, bound)
    t = _totals(x)
    return {"region": "Tamil Nadu", "currency": "INR", "districts_total": n_all, "districts_left_out": n_all - len(x), "min_cover": min_cover, "year": year, "bound": bound,
            "totals": t, "economics": _economics(t), "boxes": {k: {"flooded_km2": v["flooded_km2"], "area_km2": v["area_km2"]} for k, v in _boxes().items()}}


_BOUND = {"lower": "lower_unflagged", "upper": "upper_union"}


@router.get("/yearly")
def yearly(min_cover: float = 0.01):
    """Per-year exposure (annual-maximum flood extent) with a conservative (unflagged scenes) and an upper (all scenes) bound.
    Only districts with flood-data coverage are summed; the rest are No data, never zero."""
    p, q = HAZ / "district_exposure_by_year.csv", HAZ / "flood_year_summary.csv"
    if not p.exists():
        return {"rows": [], "note": f"Per-year flood footprints are not built yet. Run: {CMD_YEARLY}. Nothing is estimated in their place."}
    d = pd.read_csv(p)
    keep, _ = _pick(min_cover)
    d = d[d["district"].isin(set(keep["district"]))]
    n = _norms()
    hh_lo, hh_hi = float(n["household_size"]["low"]), float(n["household_size"]["high"])
    rc_lo, rc_hi = float(n["relief_cash_low_per_household"]["value"]), float(n["relief_cash_per_household"]["value"])
    cr_lo, cr_hi = float(n["crop_loss_per_ha"]["low"]["value"]), float(n["crop_loss_per_ha"]["high"]["value"])
    g = d.groupby(["year", "bound"], as_index=False)[["people_exposed", "cropland_km2_exposed"]].sum()
    g["cropland_ha_exposed"] = g["cropland_km2_exposed"] * 100.0
    g["need_min"] = g["people_exposed"] / hh_hi * rc_lo + g["cropland_ha_exposed"] * cr_lo
    g["need_max"] = g["people_exposed"] / hh_lo * rc_hi + g["cropland_ha_exposed"] * cr_hi
    if q.exists():
        s2 = pd.read_csv(q).groupby(["year", "bound"], as_index=False)["flooded_km2"].sum()
        g = g.merge(s2, on=["year", "bound"], how="left")
    else:
        g["flooded_km2"] = np.nan
    g["bound"] = g["bound"].map(_BOUND).fillna(g["bound"])
    g = g.sort_values(["year", "bound"])
    return {"rows": _rows(g, ["year", "bound", "people_exposed", "cropland_ha_exposed", "flooded_km2", "need_min", "need_max"]),
            "note": "Annual-maximum flood extent from Copernicus GFM radar inside the four mapped areas. Conservative = scenes GFM did not flag; upper = all scenes."}


SORTS = {"people": "people_exposed", "cropland": "cropland_ha_exposed", "need": "need_max", "coverage": "coverage"}


@router.get("/districts")
def districts(min_cover: float = 0.01, sort: str = "people", limit: int = 15, year: int | None = None, bound: str = "lower"):
    x, _ = _pick(min_cover, year, bound)
    col = SORTS.get(sort, "people_exposed")
    x = x.sort_values(col, ascending=False, na_position="last").head(max(1, min(limit, 60)))
    cols = ["district", "coverage", "district_pop", "district_cropland_ha", "area_km2", "people_exposed", "pct_pop", "cropland_ha_exposed", "pct_cropland",
            "households_min", "households_max", "relief_cash_min", "relief_cash_max", "crop_min", "crop_max", "need_min", "need_max",
            "osm_hospital", "osm_clinic", "osm_school", "osm_shelter", "nin_health_facilities"]
    return {"rows": _rows(x, cols)}


@router.get("/district/{name}")
def district(name: str):
    d = _table()
    r = d[d["key"] == _slug(name)]
    if r.empty:
        raise HTTPException(status_code=404, detail="Unknown district")
    row = {k: _clean(v) for k, v in r.iloc[0].to_dict().items()}
    return {"row": row, "economics": _economics({k: row.get(k) for k in ("need_min", "need_max", "people_exposed", "households_max")})}


# ---------------------------------------------------------------- map
@lru_cache(maxsize=1)
def _geo_cached(st):
    cands = [SDG_TERRAIN / "districts.geojson"]
    for p in cands:
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    return None


def _centroid(f):
    xs, ys = [], []

    def walk(c):
        if c and isinstance(c[0], (int, float)):
            xs.append(c[0]); ys.append(c[1])
        else:
            for k in c:
                walk(k)
    walk(f["geometry"]["coordinates"])
    return (sum(xs) / len(xs), sum(ys) / len(ys)) if xs else (None, None)


@router.get("/geojson")
def geojson():
    g = _geo_cached(_stamp(SDG_TERRAIN / "districts.geojson"))
    if g is None:
        raise HTTPException(status_code=404, detail="District polygons not built yet. Run: uv run python scripts/build_sdg.py")
    d = _table()
    byslug = {r.key: r for r in d.itertuples()}
    feats = []
    for f in g["features"]:
        name = (f.get("properties") or {}).get("name", "")
        r = byslug.get(_slug(name))
        if r is None and d["centroid_lon"].notna().any():     # spelling differs between sources: fall back to the nearest district centroid
            cx, cy = _centroid(f)
            if cx is not None:
                dist = np.hypot(d["centroid_lon"] - cx, d["centroid_lat"] - cy)
                j = int(dist.idxmin())
                if dist[j] < 0.35:
                    r = type("R", (), {"district": d.loc[j, "district"], "key": d.loc[j, "key"]})()
        feats.append({"type": "Feature", "geometry": f["geometry"], "properties": {"name": name, "district": getattr(r, "district", None), "key": getattr(r, "key", None)}})
    return {"type": "FeatureCollection", "features": feats}


@router.get("/map")
def district_map(metric: str = "people", min_cover: float = 0.01, year: int | None = None, bound: str = "lower"):
    col = {"people": "people_exposed", "cropland": "cropland_ha_exposed", "need": "need_max", "coverage": "coverage"}.get(metric, "people_exposed")
    d = _table(year, bound)
    x = d[d["coverage"] >= max(min_cover, 1e-9)]
    return {"metric": metric, "rows": [{"key": r["key"], "district": r["district"], "value": _clean(r[col])} for r in x.to_dict(orient="records")]}


# ---------------------------------------------------------------- observed flood rasters (h01)
def _png(rgba: np.ndarray) -> str:
    h, w, _ = rgba.shape
    raw = b"".join(b"\x00" + rgba[i].tobytes() for i in range(h))

    def chunk(t, b):
        return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b) & 0xFFFFFFFF)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")
    return "data:image/png;base64," + base64.b64encode(png).decode()


def _read_box(path: Path, max_px: int = 900):
    import rasterio
    from rasterio.enums import Resampling
    with rasterio.open(path) as s:
        sc = max(1, int(math.ceil(max(s.width, s.height) / max_px)))
        a = s.read(1, out_shape=(max(1, s.height // sc), max(1, s.width // sc)), resampling=Resampling.average, masked=True).astype("float32").filled(np.nan)
        b = s.bounds
        full = s.read(1, masked=True)
        scale = s.res
        px_km2 = abs(scale[0] * scale[1]) * KM_DEG * KM_DEG * math.cos(math.radians(0.5 * (b.top + b.bottom)))
        return a, b, px_km2, full


def _unit(a: np.ndarray) -> tuple[np.ndarray, str]:
    """Bring a frequency raster to 0..1 whatever scale h01 wrote (fraction, percent or a count of scenes)."""
    m = float(np.nanmax(a)) if np.isfinite(a).any() else 1.0
    if m <= 1.0001:
        return a, "share of satellite passes that saw water (0 to 100%)"
    if m <= 100.0001:
        return a / 100.0, "share of satellite passes that saw water (0 to 100%)"
    return a / m, f"times seen flooded (most: {int(m)} passes)"


@lru_cache(maxsize=1)
def _boxes_cached(st):
    out = {}
    for p in sorted(HAZ.glob("flood_frequency_*.tif")):
        k = p.stem.replace("flood_frequency_", "")
        try:
            a, b, px, full = _read_box(p)
            fa = np.ma.filled(full.astype("float32"), np.nan)
            ever = float(np.nansum(fa > 0)) * px
            valid = float(np.isfinite(fa).sum()) * px
            out[k] = {"path": p, "bbox": [b.left, b.bottom, b.right, b.top], "flooded_km2": ever, "area_km2": valid}
        except Exception as e:  # noqa: BLE001
            out[k] = {"path": p, "bbox": None, "flooded_km2": None, "area_km2": None, "error": str(e)}
    return out


def _boxes():
    return _boxes_cached(tuple(sorted(p.stat().st_mtime for p in HAZ.glob("flood_frequency_*.tif"))))


@router.get("/chain/region")
def region_maps():
    """Observed flood frequency for each mapped flood area, as images with bounds (the Flood maps tab)."""
    out = []
    for k, v in _boxes().items():
        if v.get("bbox") is None:
            out.append({"id": k, "label": k.replace("_", " ").title(), "error": v.get("error")}); continue
        a, b, px, _ = _read_box(v["path"])
        u, legend = _unit(a)
        rgba = np.zeros(a.shape + (4,), np.uint8)
        f = np.where(np.isfinite(u) & (u > 0), np.clip(u, 0, 1), np.nan)
        ok = np.isfinite(f)
        rgba[ok, 0] = (40 + 200 * f[ok]).astype(np.uint8); rgba[ok, 1] = (120 + 60 * (1 - f[ok])).astype(np.uint8); rgba[ok, 2] = 255
        rgba[ok, 3] = (110 + 120 * f[ok]).astype(np.uint8)
        out.append({"id": k, "label": k.replace("_", " ").title(), "bbox": v["bbox"], "image": _png(rgba), "flooded_km2": v["flooded_km2"], "area_km2": v["area_km2"], "legend": legend})
    if not out:
        raise HTTPException(status_code=404, detail="No flood_frequency_*.tif found in data/final/hazard. Run: uv run python etl/hazard/h01_flood_frequency.py")
    return {"areas": out, "note": "Observed with Sentinel-1 radar. Weak in cities, under dense vegetation and on flat sand."}


# ---------------------------------------------------------------- place chain (exposure inside a circle)
def _circle_window(lat, lon, r_km):
    dlat = r_km / KM_DEG
    dlon = r_km / (KM_DEG * math.cos(math.radians(lat)))
    return lon - dlon, lat - dlat, lon + dlon, lat + dlat


def _sample(path: Path, lons, lats):
    import rasterio
    with rasterio.open(path) as s:
        vals = np.array([v[0] for v in s.sample(list(zip(lons, lats)), masked=False)], dtype="float64")
        nd = s.nodata
    if nd is not None:
        vals = np.where(vals == nd, np.nan, vals)
    return vals


def _flood_pixels(lat, lon, r_km):
    """Centres of observed-flood pixels inside the circle, the pixel area, and whether the point lies in a mapped area."""
    import rasterio
    from rasterio.windows import from_bounds
    for k, v in _boxes().items():
        b = v.get("bbox")
        if not b or not (b[0] <= lon <= b[2] and b[1] <= lat <= b[3]):
            continue
        w, s, e, n = _circle_window(lat, lon, r_km)
        with rasterio.open(v["path"]) as src:
            win = from_bounds(max(w, b[0]), max(s, b[1]), min(e, b[2]), min(n, b[3]), src.transform).round_offsets().round_lengths()
            a = src.read(1, window=win, masked=True).astype("float32").filled(np.nan)
            tr = src.window_transform(win)
            px = abs(src.res[0] * src.res[1]) * KM_DEG * KM_DEG * math.cos(math.radians(lat))
        rr, cc = np.nonzero(np.isfinite(a) & (a > 0))
        xs, ys = tr * (cc + 0.5, rr + 0.5)
        xs, ys = np.asarray(xs), np.asarray(ys)
        inside = ((xs - lon) * KM_DEG * math.cos(math.radians(lat))) ** 2 + ((ys - lat) * KM_DEG) ** 2 <= r_km ** 2
        valid = int(np.isfinite(a).sum())
        return xs[inside], ys[inside], px, k, valid
    return None


def _cropland_fraction(lons, lats):
    """Share of the points that WorldCover calls cropland (class 40), from the 3-degree tile under each point."""
    wc = EXT / "landcover" / "worldcover"
    if not wc.exists() or len(lons) == 0:
        return None
    hit, tot = 0, 0
    for tile in {(int(math.floor(y / 3) * 3), int(math.floor(x / 3) * 3)) for x, y in zip(lons, lats)}:
        name = f"N{tile[0]:02d}E{tile[1]:03d}"
        fs = list(wc.glob(f"*{name}*Map.tif"))
        if not fs:
            continue
        m = np.array([(tile[0] <= y < tile[0] + 3) and (tile[1] <= x < tile[1] + 3) for x, y in zip(lons, lats)])
        v = _sample(fs[0], np.asarray(lons)[m], np.asarray(lats)[m])
        ok = np.isfinite(v)
        hit += int((v[ok] == 40).sum()); tot += int(ok.sum())
    return hit / tot if tot else None


def _buildings_in(lat, lon, r_km, fx, fy, px_km2):
    """Buildings (VIDA footprints) whose centre falls inside the circle, and those on observed-flood pixels."""
    bd = EXT / "buildings" / "vida"
    if not bd.exists():
        return None, None, "Building files not found in data/external/buildings/vida"
    w, s, e, n = _circle_window(lat, lon, r_km)
    try:
        import pyarrow.parquet as pq
        import shapely
    except Exception as ex:  # noqa: BLE001
        return None, None, f"Needs pyarrow and shapely ({ex})"
    total, flooded, seen = 0, 0, False
    side = math.sqrt(px_km2) / KM_DEG
    for f in bd.glob("buildings_*.parquet"):
        m = re.match(r"buildings_([\d.]+)_([\d.]+)\.parquet", f.name)
        if not m:
            continue
        lo, la = float(m.group(1)), float(m.group(2))
        if lo > e or lo + 0.25 < w or la > n or la + 0.25 < s:
            continue
        names = pq.read_schema(f).names
        low = {c.lower(): c for c in names}
        if all(k in low for k in ("xmin", "ymin", "xmax", "ymax")):
            # VIDA files carry each building's bounding box: its centre is enough, and WKB geometry need not be decoded
            t = pq.read_table(f, columns=[low["xmin"], low["ymin"], low["xmax"], low["ymax"]])
            x = (t[low["xmin"]].to_numpy() + t[low["xmax"]].to_numpy()) / 2.0
            y = (t[low["ymin"]].to_numpy() + t[low["ymax"]].to_numpy()) / 2.0
        else:
            gcol = next((c for c in names if c.lower() in ("geometry", "geom", "wkb", "geometry_wkb") or "wkb" in c.lower()), None)
            if gcol is None:
                return None, None, f"No geometry or bounding-box columns in {f.name}: columns are {names[:8]}"
            t = pq.read_table(f, columns=[gcol])
            g = shapely.from_wkb(np.array(t[gcol].to_pylist(), dtype=object))
            c = shapely.centroid(g)
            x, y = shapely.get_x(c), shapely.get_y(c)
        ins = ((x - lon) * KM_DEG * math.cos(math.radians(lat))) ** 2 + ((y - lat) * KM_DEG) ** 2 <= r_km ** 2
        seen = True
        total += int(ins.sum())
        if len(fx):
            ix, iy = x[ins], y[ins]
            cells = set(zip(np.floor(fx / side).astype(int).tolist(), np.floor(fy / side).astype(int).tolist()))
            flooded += sum(1 for a_, b_ in zip(np.floor(ix / side).astype(int).tolist(), np.floor(iy / side).astype(int).tolist()) if (a_, b_) in cells)
    return (total if seen else None), (flooded if seen else None), None if seen else "No building piece covers this circle"


def _money(people, crop_ha):
    n = _norms()
    hh_lo, hh_hi = float(n["household_size"]["low"]), float(n["household_size"]["high"])
    rc_lo, rc_hi = float(n["relief_cash_low_per_household"]["value"]), float(n["relief_cash_per_household"]["value"])
    cr_lo, cr_hi = float(n["crop_loss_per_ha"]["low"]["value"]), float(n["crop_loss_per_ha"]["high"]["value"])
    hmin, hmax = (None if people is None else people / hh_hi), (None if people is None else people / hh_lo)
    relief = (None if hmin is None else hmin * rc_lo, None if hmax is None else hmax * rc_hi)
    crop = (None if crop_ha is None else crop_ha * cr_lo, None if crop_ha is None else crop_ha * cr_hi)
    need = tuple(None if (a is None and b is None) else (a or 0) + (b or 0) for a, b in zip(relief, crop))
    return {"households": [hmin, hmax], "relief_cash": list(relief), "crop": list(crop), "need": list(need)}


@router.get("/chain/scenario")
def scenario(lat: float, lon: float, radius_km: float = 10.0, rise_m: float = 2.0, mode: str = "level"):
    """Exposure inside a circle: observed flood footprint (where mapped) and the terrain what-if (raw vs corrected DEM) for a water rise of rise_m."""
    if not (8.0 <= lat <= 13.7 and 76.2 <= lon <= 80.4):
        raise HTTPException(status_code=400, detail="This place is outside Tamil Nadu. No numbers are given outside the study region.")
    if not (0.5 <= radius_km <= 25):
        raise HTTPException(status_code=400, detail="radius_km must be between 0.5 and 25")
    notes = []
    res: dict = {"lat": lat, "lon": lon, "radius_km": radius_km, "rise_m": rise_m, "circle_km2": math.pi * radius_km ** 2}
    pop_path = next(iter((EXT / "population").glob("**/*.tif")), None)

    # 1. observed floods
    fp = _flood_pixels(lat, lon, radius_km)
    obs = {"mapped": fp is not None}
    if fp is None:
        notes.append("This place is outside the four mapped flood areas, so observed flooding is No data here (not zero).")
        obs.update(flooded_km2=None, people=None, cropland_ha=None, buildings=None, buildings_total=None, area=None)
    else:
        fx, fy, px, area, valid = fp
        fkm2 = len(fx) * px
        obs.update(area=area, flooded_km2=fkm2, valid_share=None)
        if len(fx) > 150000:
            sel = np.random.default_rng(0).choice(len(fx), 150000, replace=False); sx, sy, scale = fx[sel], fy[sel], len(fx) / 150000
        else:
            sx, sy, scale = fx, fy, 1.0
        people = None
        if pop_path is not None and len(sx):
            v = _sample(pop_path, sx, sy)
            people = float(np.nansum(v) * scale * (px / 0.01)) if np.isfinite(v).any() else None
        elif pop_path is None:
            notes.append("WorldPop raster not found: people are No data.")
        frac = _cropland_fraction(sx, sy) if len(sx) else None
        crop_ha = None if frac is None else frac * fkm2 * 100
        btot, bfl, bnote = _buildings_in(lat, lon, radius_km, fx, fy, px)
        if bnote:
            notes.append(bnote)
        obs.update(people=people, cropland_ha=crop_ha, buildings=bfl, buildings_total=btot)
    obs["money"] = _money(obs.get("people"), obs.get("cropland_ha"))
    res["observed"] = obs

    # 2. terrain what-if: land at or below rise_m above sea level, raw vs corrected DEM
    res["terrain"] = _terrain(lat, lon, radius_km, rise_m, pop_path, notes, "river" if mode == "river" else "level")
    res["mode"] = "river" if mode == "river" else "level"
    res["place"] = _place(lat, lon, radius_km)
    res["notes"] = list(dict.fromkeys(notes))
    res["label"] = "Estimated recovery need from observed flood exposure and a terrain what-if. Not a forecast. Not a release decision."
    return res



RIVER_MAX_KM = 3.0          # a cell only counts as river-flooded when it is within this distance of a mapped channel


@lru_cache(maxsize=24)
def _osm_channels(path_str: str):
    """River and stream lines of one OSM file as arrays of (lon, lat). Cached per file."""
    out = []
    try:
        d = json.loads(Path(path_str).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return out
    for e in d.get("elements", []):
        t = e.get("tags") or {}
        g = e.get("geometry")
        if e.get("type") == "way" and t.get("waterway") in ("river", "stream") and g and len(g) >= 2:
            out.append(np.array([(q["lon"], q["lat"]) for q in g], dtype="float64"))
    return out


def _channel_mask(w, s, e, n, tr, shape):
    """Boolean raster (on the DEM window grid) of OSM river and stream cells, or None with a reason."""
    try:
        from rasterio.features import rasterize
        from shapely.geometry import LineString
    except Exception as ex:  # noqa: BLE001
        return None, f"River-rise needs rasterio and shapely ({ex})"
    d = EXT / "osm"
    files = []
    for f in d.glob("osm_*.json") if d.exists() else []:
        m = re.match(r"osm_(-?[\d.]+)_(-?[\d.]+)\.json", f.name)
        if not m:
            continue
        lo, la = float(m.group(1)), float(m.group(2))
        if lo <= e and lo + 0.5 >= w and la <= n and la + 0.5 >= s:
            files.append(f)
    if not files:
        return None, "No OpenStreetMap river file covers this place (data/external/osm)."
    seen, geoms = set(), []
    for f in files:
        for a in _osm_channels(str(f)):
            k = (round(a[0, 0], 6), round(a[0, 1], 6), len(a))
            if k in seen:
                continue
            seen.add(k)
            geoms.append(LineString(a))
    if not geoms:
        return None, "No mapped river or stream lines near this place, so a river-rise scenario cannot be drawn here."
    m = rasterize(((g, 1) for g in geoms), out_shape=shape, transform=tr, all_touched=True, fill=0, dtype="uint8")
    return m.astype(bool), None


def _hand(z2, ch, px_km):
    """Height above the nearest channel cell (HAND-style, straight-line nearest channel, not a flow path) and the distance to it in km."""
    from scipy.ndimage import distance_transform_edt, minimum_filter
    zc = np.where(np.isfinite(z2), z2, np.inf)
    bed = np.where(ch, minimum_filter(zc, size=3), np.nan)
    dist, (ri, ci) = distance_transform_edt(~ch, return_indices=True)
    hand = z2 - bed[ri, ci]
    return hand, dist * px_km


def _terrain(lat, lon, r_km, rise, pop_path, notes, mode="level"):
    """Land at or below `rise` m above sea level, raw vs corrected DEM, on the same grid. Also splits it into
    flooded in both / only with the corrected DEM / only with the raw DEM, with a colour overlay for the map."""
    import rasterio
    from rasterio.windows import from_bounds
    tile = f"N{int(math.floor(lat)):02d}E{int(math.floor(lon)):03d}"
    rp, cp = RASTERS / f"raw_dem_{tile}.tif", RASTERS / f"corrected_dem_{tile}.tif"
    fitp = SDG_TERRAIN / "tn_sdg.json"
    if not (rp.exists() and cp.exists()):
        notes.append(f"No corrected DEM tile {tile}: run uv run python scripts/apply_correction_tile.py --all --stride 4")
        return None
    if not fitp.exists():
        notes.append("Geoid fit not built: run uv run python scripts/build_sdg.py. Heights need it to become heights above sea level.")
        return None
    from ghats_dem.sdg import datum
    fit = json.loads(fitp.read_text(encoding="utf-8"))["datum"]
    w, s_, e, n = _circle_window(lat, lon, r_km)
    out = {"tile": tile}
    H, geo = {}, None
    for name, p in (("raw", rp), ("corrected", cp)):
        with rasterio.open(p) as src:
            win = from_bounds(max(w, src.bounds.left), max(s_, src.bounds.bottom), min(e, src.bounds.right), min(n, src.bounds.top), src.transform).round_offsets().round_lengths()
            z = src.read(1, window=win, masked=True).astype("float64").filled(np.nan)
            tr = src.window_transform(win)
            px = abs(src.res[0] * src.res[1]) * KM_DEG * KM_DEG * math.cos(math.radians(lat))
        rr, cc = np.indices(z.shape)
        xs, ys = tr * (cc.ravel() + 0.5, rr.ravel() + 0.5)
        xs, ys = np.asarray(xs), np.asarray(ys)
        H[name] = z.ravel() + datum.offset(ys, xs, fit)
        geo = (xs, ys, px, z.shape, tr)
    xs, ys, px, shape, tr = geo
    inside = ((xs - lon) * KM_DEG * math.cos(math.radians(lat))) ** 2 + ((ys - lat) * KM_DEG) ** 2 <= r_km ** 2
    ok = inside & np.isfinite(H["raw"]) & np.isfinite(H["corrected"])
    if mode == "river":
        px_km = math.sqrt(px)
        ch, why = _channel_mask(w, s_, e, n, tr, shape)
        if ch is None or not ch.any():
            notes.append(why or "No mapped river or stream in this circle, so the river-rise scenario has nothing to measure from.")
            return None
        low = {}
        for k in H:
            hand, dkm = _hand(H[k].reshape(shape), ch, px_km)
            low[k] = ok & (hand.ravel() <= rise) & (dkm.ravel() <= RIVER_MAX_KM) & np.isfinite(hand.ravel())
        out["river_cells"] = int(ch.sum())
    else:
        low = {k: ok & (H[k] <= rise) for k in H}
    both, only_c, only_r = low["raw"] & low["corrected"], low["corrected"] & ~low["raw"], low["raw"] & ~low["corrected"]
    rng = np.random.default_rng(0)

    def expo(mask):
        if not mask.any():
            return 0.0, 0.0
        lx, ly = xs[mask], ys[mask]
        if len(lx) > 100000:
            sel = rng.choice(len(lx), 100000, replace=False); sx, sy, sc = lx[sel], ly[sel], len(lx) / 100000
        else:
            sx, sy, sc = lx, ly, 1.0
        people = None
        if pop_path is not None:
            v = _sample(pop_path, sx, sy)
            people = float(np.nansum(v) * sc * (px / 0.01))      # WorldPop no-data inside the raster means nobody lives there: 0, not unknown
        frac = _cropland_fraction(sx, sy)
        return people, (None if frac is None else frac * mask.sum() * px * 100)

    for k in ("raw", "corrected"):
        people, crop_ha = expo(low[k])
        out[k] = {"low_km2": float(low[k].sum() * px), "people": people, "cropland_ha": crop_ha, "money": _money(people, crop_ha), "land_pixels": int(ok.sum())}
    cls = {}
    for k, m in (("both", both), ("only_corrected", only_c), ("only_raw", only_r)):
        people, crop_ha = expo(m)
        cls[k] = {"km2": float(m.sum() * px), "people": people, "cropland_ha": crop_ha}
    # buildings: three footprint passes, then the three classes by subtraction (raw, corrected, both)
    bt, bres, bnote = None, {}, None
    for k, m in (("raw", low["raw"]), ("corrected", low["corrected"]), ("both", both)):
        bt, bf, bnote = _buildings_in(lat, lon, r_km, xs[m], ys[m], px)
        bres[k] = bf
        if bnote:
            break
    if bnote:
        notes.append(bnote)
        for k in cls:
            cls[k]["buildings"] = None
        btotal = None
    else:
        cls["both"]["buildings"] = bres["both"]
        cls["only_corrected"]["buildings"] = None if bres["corrected"] is None else bres["corrected"] - bres["both"]
        cls["only_raw"]["buildings"] = None if bres["raw"] is None else bres["raw"] - bres["both"]
        btotal = bt
    union = {"km2": cls["both"]["km2"] + cls["only_corrected"]["km2"] + cls["only_raw"]["km2"]}
    for f in ("people", "cropland_ha", "buildings"):
        v = [cls[k].get(f) for k in cls]
        union[f] = None if any(x is None for x in v) else float(sum(v))
    out["classes"] = cls
    out["union"] = union
    out["buildings_total"] = btotal
    rgba = np.zeros(shape + (4,), dtype=np.uint8)
    for m, col in ((both.reshape(shape), (59, 91, 219, 200)), (only_c.reshape(shape), (168, 85, 247, 220)), (only_r.reshape(shape), (245, 158, 11, 220))):
        rgba[m] = col
    x0, y1 = tr * (0, 0)
    x1, y0 = tr * (shape[1], shape[0])
    out["image"] = _png(rgba)
    out["bbox"] = [float(x0), float(min(y0, y1)), float(x1), float(max(y0, y1))]
    out["mode"] = mode
    out["note"] = ("Terrain only: land at or below the chosen height above sea level. No tide, surge, rain or drainage physics." if mode == "level" else
                   f"River rise: cells whose height above the nearest mapped river or stream (OpenStreetMap, straight-line nearest, not a flow path) is at most the chosen rise, within {RIVER_MAX_KM:g} km of it. No rain, drainage or levee physics.")
    return out


def _place(lat, lon, r_km):
    """District holding the centre, and the districts the circle touches (with the share of the circle each covers)."""
    g = _geo_cached(_stamp(SDG_TERRAIN / "districts.geojson"))
    if g is None:
        return {"district": None, "touched": []}
    try:
        import shapely
        from shapely.geometry import Point, shape
    except Exception:  # noqa: BLE001
        shape = None
    circ = None
    if shape is not None:
        dx = r_km / (KM_DEG * math.cos(math.radians(lat)))
        circ = shapely.affinity.scale(Point(lon, lat).buffer(1.0, 64), dx, r_km / KM_DEG)
    best, bd, touched = None, 1e9, []
    for f in g["features"]:
        name = (f.get("properties") or {}).get("name", "")
        cx, cy = _centroid(f)
        if cx is not None:
            d = (cx - lon) ** 2 + (cy - lat) ** 2
            if d < bd:
                bd, best = d, name
        if circ is not None:
            try:
                geom = shape(f["geometry"])
                if geom.intersects(circ):
                    if geom.contains(Point(lon, lat)):
                        best, bd = name, -1
                    touched.append({"district": name, "share": float(geom.intersection(circ).area / circ.area)})
            except Exception:  # noqa: BLE001
                pass
    touched.sort(key=lambda r: -r["share"])
    return {"district": best, "touched": touched[:6]}


_REGION_CACHE: dict = {}


def _region_terrain(rise: float):
    """For each mapped flood area: land at or below `rise` m above sea level on the raw and on the corrected DEM (120 m grid)."""
    import rasterio
    from rasterio.windows import from_bounds
    fitp = SDG_TERRAIN / "tn_sdg.json"
    if not fitp.exists():
        raise HTTPException(status_code=404, detail="Geoid fit not built. Run: uv run python scripts/build_sdg.py")
    from ghats_dem.sdg import datum
    fit = json.loads(fitp.read_text(encoding="utf-8"))["datum"]
    res_deg = 1 / 900.0
    pop_path = next(iter((EXT / "population").glob("**/*.tif")), None)
    out = []
    for k, v in _boxes().items():
        if v.get("bbox") is None:
            continue
        w, s_, e, n = v["bbox"]
        W, Hh = int(round((e - w) / res_deg)), int(round((n - s_) / res_deg))
        if W <= 0 or Hh <= 0 or W * Hh > 6_000_000:
            continue
        cell = {"raw": np.full((Hh, W), np.nan), "corrected": np.full((Hh, W), np.nan)}
        for la in range(int(math.floor(s_)), int(math.floor(n)) + 1):
            for lo in range(int(math.floor(w)), int(math.floor(e)) + 1):
                tile = f"N{la:02d}E{lo:03d}"
                for name in cell:
                    p = RASTERS / f"{'raw' if name == 'raw' else 'corrected'}_dem_{tile}.tif"
                    if not p.exists():
                        continue
                    with rasterio.open(p) as src:
                        bw, bs, be, bn = max(w, src.bounds.left), max(s_, src.bounds.bottom), min(e, src.bounds.right), min(n, src.bounds.top)
                        if bw >= be or bs >= bn:
                            continue
                        win = from_bounds(bw, bs, be, bn, src.transform).round_offsets().round_lengths()
                        z = src.read(1, window=win, masked=True).astype("float64").filled(np.nan)
                        tr = src.window_transform(win)
                    rr, cc = np.indices(z.shape)
                    xs, ys = tr * (cc.ravel() + 0.5, rr.ravel() + 0.5)
                    xs, ys = np.asarray(xs), np.asarray(ys)
                    h = (z.ravel() + datum.offset(ys, xs, fit)).reshape(z.shape)
                    ci = np.clip(np.floor((xs - w) / res_deg).astype(int), 0, W - 1).reshape(z.shape)
                    ri = np.clip(np.floor((n - ys) / res_deg).astype(int), 0, Hh - 1).reshape(z.shape)
                    cell[name][ri, ci] = h
        ok = np.isfinite(cell["raw"]) & np.isfinite(cell["corrected"])
        if not ok.any():
            out.append({"id": k, "label": k.replace("_", " ").title(), "bbox": v["bbox"], "error": "No corrected DEM tile covers this area yet."})
            continue
        lr, lc = ok & (cell["raw"] <= rise), ok & (cell["corrected"] <= rise)
        both, oc, orw = lr & lc, lc & ~lr, lr & ~lc
        px = (res_deg * KM_DEG) ** 2 * math.cos(math.radians((s_ + n) / 2))
        ys_, xs_ = np.indices(ok.shape)
        lonv, latv = w + (xs_ + 0.5) * res_deg, n - (ys_ + 0.5) * res_deg

        def people(m):
            if pop_path is None or not m.any():
                return None if pop_path is None else 0.0
            lx, ly = lonv[m], latv[m]
            sc = 1.0
            if len(lx) > 60000:
                sel = np.random.default_rng(0).choice(len(lx), 60000, replace=False); sc = len(lx) / 60000; lx, ly = lx[sel], ly[sel]
            vv = _sample(pop_path, lx, ly)
            return float(np.nansum(vv) * sc * (px / 0.01)) if np.isfinite(vv).any() else None
        imgs = {}
        for key, m, col in (("raw", lr, (245, 158, 11, 210)), ("corrected", lc, (168, 85, 247, 210))):
            a = np.zeros((Hh, W, 4), np.uint8); a[m] = col; imgs[key] = _png(a)
        out.append({"id": k, "label": k.replace("_", " ").title(), "bbox": v["bbox"], "image_raw": imgs["raw"], "image_corrected": imgs["corrected"],
                    "raw_km2": float(lr.sum() * px), "corrected_km2": float(lc.sum() * px), "changes_km2": float((oc.sum() + orw.sum()) * px),
                    "people_raw": people(lr), "people_corrected": people(lc)})
    return out


@router.get("/chain/region/terrain")
def region_terrain(rise_m: float = 2.0):
    """The Flood maps tab: raw vs corrected terrain what-if for each mapped flood area."""
    if not (0.5 <= rise_m <= 10):
        raise HTTPException(status_code=400, detail="rise_m must be between 0.5 and 10")
    key = (round(rise_m, 1), _stamp(*RASTERS.glob("corrected_dem_*.tif")))
    if key not in _REGION_CACHE:
        _REGION_CACHE.clear()
        _REGION_CACHE[key] = _region_terrain(round(rise_m, 1))
    return {"rise_m": rise_m, "areas": _REGION_CACHE[key], "note": "Land at or below the chosen height above sea level on a 120 m grid. A terrain what-if, not a forecast: no tide, surge, rain or drainage."}


@router.get("/chain/point")
def point_check(lat: float, lon: float, raw_z: float, corrected_z: float | None = None, z_lo: float | None = None, z_hi: float | None = None, rise_m: float = 2.0):
    import sdg_terrain_routes as T
    hw = None if (z_lo is None or z_hi is None) else abs(z_hi - z_lo) / 2
    return T.point(lat=lat, lon=lon, raw_z=raw_z, corrected_z=corrected_z, rise_m=rise_m, half_width_m=hw)


# ---------------------------------------------------------------- context: crops (SDG 12) and the economy
@router.get("/context/economy")
def context_economy():
    return _econ()


@router.get("/context/crops")
def context_crops(district: str | None = None, top: int = 8):
    """District crop area, production and yield from the APY table. Columns are matched by name; the response says which were used."""
    p = HAZ / "district_crops_apy.csv"
    if not p.exists():
        raise HTTPException(status_code=404, detail="district_crops_apy.csv not found. Run: uv run python etl/hazard/h02_district_exposure.py")
    c = pd.read_csv(p)
    low = {x.lower(): x for x in c.columns}

    def col(*names):
        for n_ in names:
            for k, v in low.items():
                if n_ in k:
                    return v
        return None
    dc, cc, yc, ac, pc = col("district"), col("crop"), col("year", "season"), col("area"), col("production")
    if not all([dc, cc, ac]):
        return {"rows": [], "columns": list(c.columns), "note": "The APY table has no recognisable district, crop and area columns."}
    yv = col("yield")
    if yc is not None:
        last = c[yc].dropna().astype(str).max() if c[yc].dtype == object else c[yc].max()
        c = c[c[yc] == last]
    if district:
        c = c[c[dc].map(_slug) == _slug(district)]
    g = c.groupby(cc).agg(area=(ac, "sum"), production=(pc, "sum") if pc else (ac, "sum")).reset_index().sort_values("area", ascending=False).head(top)
    rows = [{"crop": r[cc], "area_ha": _clean(r["area"]), "production": _clean(r["production"]) if pc else None} for r in g.to_dict(orient="records")]
    return {"rows": rows, "year": None if yc is None else str(last), "columns_used": {"district": dc, "crop": cc, "year": yc, "area": ac, "production": pc, "yield": yv},
            "note": "District crop area and production from the India Data Portal APY table (latest year in the file). Area units are as in the table."}


# ---------------------------------------------------------------- 3D scene data and the Bhuvan layer check
@router.get("/chain/scene")
def chain_scene(lat: float, lon: float, radius_km: float = 10.0, max_cells: int = 110):
    """Heights above sea level of the raw and corrected DEM on one shared grid around a place, thinned to at most max_cells per side, for the 3D view."""
    if not (8.0 <= lat <= 13.7 and 76.2 <= lon <= 80.4):
        raise HTTPException(status_code=400, detail="This place is outside Tamil Nadu.")
    if not (0.5 <= radius_km <= 25):
        raise HTTPException(status_code=400, detail="radius_km must be between 0.5 and 25")
    import rasterio
    from rasterio.windows import from_bounds
    tile = f"N{int(math.floor(lat)):02d}E{int(math.floor(lon)):03d}"
    rp, cp = RASTERS / f"raw_dem_{tile}.tif", RASTERS / f"corrected_dem_{tile}.tif"
    fitp = SDG_TERRAIN / "tn_sdg.json"
    if not (rp.exists() and cp.exists()):
        raise HTTPException(status_code=404, detail=f"No corrected DEM tile {tile}: run uv run python scripts/apply_correction_tile.py --all --stride 4")
    if not fitp.exists():
        raise HTTPException(status_code=404, detail="Geoid fit not built: run uv run python scripts/build_sdg.py")
    from ghats_dem.sdg import datum
    fit = json.loads(fitp.read_text(encoding="utf-8"))["datum"]
    w, s_, e, n = _circle_window(lat, lon, radius_km)
    out, geo = {}, None
    for name, p in (("raw", rp), ("corrected", cp)):
        with rasterio.open(p) as src:
            win = from_bounds(max(w, src.bounds.left), max(s_, src.bounds.bottom), min(e, src.bounds.right), min(n, src.bounds.top), src.transform).round_offsets().round_lengths()
            z = src.read(1, window=win, masked=True).astype("float64").filled(np.nan)
            tr = src.window_transform(win)
            res = src.res
        step = max(1, int(math.ceil(max(z.shape) / max_cells)))
        zt = z[::step, ::step]
        rr, cc = np.indices(zt.shape)
        xs, ys = tr * (cc.ravel() * step + 0.5 * step, rr.ravel() * step + 0.5 * step)
        h = zt.ravel() + datum.offset(np.asarray(ys), np.asarray(xs), fit)
        out[name] = [None if not np.isfinite(v) else round(float(v), 2) for v in h]
        geo = (zt.shape, step, res, tr)
    shape, step, res, tr = geo
    x0, y1 = tr * (0, 0)
    cell_km_x = res[0] * step * KM_DEG * math.cos(math.radians(lat))
    cell_km_y = res[1] * step * KM_DEG
    return {"rows": int(shape[0]), "cols": int(shape[1]), "cell_km": [float(cell_km_x), float(cell_km_y)], "raw": out["raw"], "corrected": out["corrected"],
            "origin": [float(x0), float(y1)], "center": [lon, lat], "radius_km": radius_km, "tile": tile,
            "note": "Heights above mean sea level (DEM height plus the fitted geoid offset), thinned for display. Vertical scale is exaggerated in the view."}


BHUVAN_WMS = "https://bhuvan-vec2.nrsc.gov.in/bhuvan/wms"
BHUVAN_CANDIDATES = [
    {"id": "tn0506", "label": "Tamil Nadu land use / land cover (50K, 2005-06 per layer name)", "layer": "lulc:TN_LULC50K_0506"},
    {"id": "tn1112", "label": "Tamil Nadu land use / land cover (50K, 2011-12 per layer name)", "layer": "lulc:TN_LULC50K_1112"},
    {"id": "tn1213", "label": "Tamil Nadu land use / land cover (50K, 2012-13 per layer name)", "layer": "lulc:TN_LULC50K_1213"},
    {"id": "tn1516", "label": "Tamil Nadu land use / land cover (50K, 2015-16 per layer name)", "layer": "lulc:TN_LULC50K_1516"},
]
_BHUVAN: dict = {}


@router.get("/bhuvan/layers")
def bhuvan_layers(refresh: bool = False):
    """Which Tamil Nadu Bhuvan layers really return a map picture. Each candidate is tested once with a GetMap request over the Cauvery delta (the layer names are
    guessed from Bhuvan's naming pattern, so each is checked, not assumed). Nothing is shown as available that did not answer."""
    import urllib.parse
    import urllib.request
    if _BHUVAN.get("rows") and not refresh:
        return _BHUVAN
    rows = []
    for c in BHUVAN_CANDIDATES:
        q = urllib.parse.urlencode({"service": "WMS", "version": "1.1.1", "request": "GetMap", "layers": c["layer"], "styles": "", "srs": "EPSG:4326",
                                    "bbox": "79.0,10.6,79.4,11.0", "width": 256, "height": 256, "format": "image/png", "transparent": "true"})
        ok, why = False, ""
        try:
            with urllib.request.urlopen(f"{BHUVAN_WMS}?{q}", timeout=12) as r:
                ct, body = r.headers.get("Content-Type", ""), r.read()
            if "image" in ct and len(body) > 1500:
                ok = True
            elif "image" in ct:
                why = "Bhuvan answered with an empty picture for this layer."
            else:
                why = "Bhuvan said it has no such layer."
        except Exception as ex:  # noqa: BLE001
            why = f"Bhuvan could not be reached ({str(ex)[:60]})."
        rows.append({**c, "works": ok, "why": why})
    _BHUVAN.update(rows=rows, wms=BHUVAN_WMS, note="Context layers from ISRO Bhuvan (NRSC), India only. Land cover, not flood extent.")
    return _BHUVAN


RISES = [0.5 * k for k in range(1, 21)]


@router.get("/chain/curve")
def chain_curve(lat: float, lon: float, radius_km: float = 10.0, mode: str = "river"):
    """How the exposure grows as the water rises (0.5 to 10 m), raw vs corrected DEM, for the circle around a place. One pass over the terrain, many thresholds."""
    if not (8.0 <= lat <= 13.7 and 76.2 <= lon <= 80.4):
        raise HTTPException(status_code=400, detail="This place is outside Tamil Nadu.")
    if not (0.5 <= radius_km <= 25):
        raise HTTPException(status_code=400, detail="radius_km must be between 0.5 and 25")
    import rasterio
    from rasterio.windows import from_bounds
    tile = f"N{int(math.floor(lat)):02d}E{int(math.floor(lon)):03d}"
    rp, cp = RASTERS / f"raw_dem_{tile}.tif", RASTERS / f"corrected_dem_{tile}.tif"
    fitp = SDG_TERRAIN / "tn_sdg.json"
    if not (rp.exists() and cp.exists()) or not fitp.exists():
        raise HTTPException(status_code=404, detail="Corrected DEM tile or geoid fit missing. Run scripts/apply_correction_tile.py and scripts/build_sdg.py")
    from ghats_dem.sdg import datum
    fit = json.loads(fitp.read_text(encoding="utf-8"))["datum"]
    w, s_, e, n = _circle_window(lat, lon, radius_km)
    H, geo = {}, None
    for name, p in (("raw", rp), ("corrected", cp)):
        with rasterio.open(p) as src:
            win = from_bounds(max(w, src.bounds.left), max(s_, src.bounds.bottom), min(e, src.bounds.right), min(n, src.bounds.top), src.transform).round_offsets().round_lengths()
            z = src.read(1, window=win, masked=True).astype("float64").filled(np.nan)
            tr = src.window_transform(win)
            px = abs(src.res[0] * src.res[1]) * KM_DEG * KM_DEG * math.cos(math.radians(lat))
        rr, cc = np.indices(z.shape)
        xs, ys = tr * (cc.ravel() + 0.5, rr.ravel() + 0.5)
        xs, ys = np.asarray(xs), np.asarray(ys)
        H[name] = z.ravel() + datum.offset(ys, xs, fit)
        geo = (xs, ys, px, z.shape, tr)
    xs, ys, px, shape, tr = geo
    inside = ((xs - lon) * KM_DEG * math.cos(math.radians(lat))) ** 2 + ((ys - lat) * KM_DEG) ** 2 <= radius_km ** 2
    ok = inside & np.isfinite(H["raw"]) & np.isfinite(H["corrected"])
    notes = []
    if mode == "river":
        ch, why = _channel_mask(w, s_, e, n, tr, shape)
        if ch is None or not ch.any():
            return {"rises": RISES, "raw": None, "corrected": None, "note": why or "No mapped river or stream here, so the river-rise curve has nothing to measure from."}
        px_km = math.sqrt(px)
        lowv = {}
        for k in H:
            hand, dkm = _hand(H[k].reshape(shape), ch, px_km)
            lowv[k] = np.where(dkm.ravel() <= RIVER_MAX_KM, hand.ravel(), np.inf)
    else:
        lowv = {k: H[k] for k in H}
    pop_path = next(iter((EXT / "population").glob("**/*.tif")), None)
    pop = None
    if pop_path is not None and ok.any():
        idx = np.nonzero(ok)[0]
        scale = 1.0
        if len(idx) > 120000:
            idx = np.random.default_rng(0).choice(idx, 120000, replace=False)
            scale = ok.sum() / 120000
        v = _sample(pop_path, xs[idx], ys[idx])
        pop = (idx, np.nan_to_num(v) * (px / 0.01) * scale)
    out = {"rises": RISES, "note": ("River rise: height above the nearest mapped river or stream, within 3 km of it." if mode == "river" else "Water level above mean sea level.") +
           " What-if curves from terrain height, not forecasts. People are exposure, not casualties."}
    for k in ("raw", "corrected"):
        km2, ppl = [], []
        for r in RISES:
            m = ok & np.isfinite(lowv[k]) & (lowv[k] <= r)
            km2.append(float(m.sum() * px))
            if pop is None:
                ppl.append(None)
            else:
                sel = np.zeros(len(ok), bool)
                sel[pop[0]] = True
                m2 = m[pop[0]]
                ppl.append(float(pop[1][m2].sum()))
        out[k] = {"km2": km2, "people": ppl}
    out["mode"] = mode
    return out


def _crop_flags(lons, lats):
    """1.0 where WorldCover says cropland (class 40), 0.0 elsewhere, NaN where no tile covers the point."""
    wc = EXT / "landcover" / "worldcover"
    out = np.full(len(lons), np.nan)
    if not wc.exists() or len(lons) == 0:
        return out
    lons, lats = np.asarray(lons), np.asarray(lats)
    for tile in {(int(math.floor(y / 3) * 3), int(math.floor(x / 3) * 3)) for x, y in zip(lons, lats)}:
        fs = list(wc.glob(f"*N{tile[0]:02d}E{tile[1]:03d}*Map.tif"))
        if not fs:
            continue
        m = (lats >= tile[0]) & (lats < tile[0] + 3) & (lons >= tile[1]) & (lons < tile[1] + 3)
        v = _sample(fs[0], lons[m], lats[m])
        out[m] = np.where(np.isfinite(v), (v == 40).astype(float), np.nan)
    return out


def _b64(a, dtype):
    import base64
    return base64.b64encode(np.asarray(a).astype(dtype).tobytes()).decode("ascii")


@router.get("/chain/scene3d")
def chain_scene3d(lat: float, lon: float, radius_km: float = 2.0, rise_m: float = 2.0, mode: str = "river"):
    """Everything the 3D view needs around one place: raw and corrected terrain, each cell and each building marked flooded at the chosen rise on the raw DEM,
    the corrected DEM, both, or neither. Same rule as the 2D maps (river rise from OSM channels, or water level above sea level). Building heights are not in the data."""
    if not (8.0 <= lat <= 13.7 and 76.2 <= lon <= 80.4):
        raise HTTPException(status_code=400, detail="This place is outside Tamil Nadu.")
    if not (0.5 <= radius_km <= 5.0):
        raise HTTPException(status_code=400, detail="radius_km must be between 0.5 and 5 for the 3D view")
    if not (0.25 <= rise_m <= 15):
        raise HTTPException(status_code=400, detail="rise_m must be between 0.25 and 15")
    import rasterio
    from rasterio.windows import from_bounds
    tile = f"N{int(math.floor(lat)):02d}E{int(math.floor(lon)):03d}"
    rp, cp = RASTERS / f"raw_dem_{tile}.tif", RASTERS / f"corrected_dem_{tile}.tif"
    fitp = SDG_TERRAIN / "tn_sdg.json"
    if not (rp.exists() and cp.exists()):
        raise HTTPException(status_code=404, detail=f"No corrected DEM tile {tile}: run uv run python scripts/apply_correction_tile.py --all --stride 4")
    if not fitp.exists():
        raise HTTPException(status_code=404, detail="Geoid fit not built: run uv run python scripts/build_sdg.py")
    from ghats_dem.sdg import datum
    fit = json.loads(fitp.read_text(encoding="utf-8"))["datum"]
    w, s_, e, n = _circle_window(lat, lon, radius_km)
    H, geo = {}, None
    for name, p in (("raw", rp), ("corrected", cp)):
        with rasterio.open(p) as src:
            win = from_bounds(max(w, src.bounds.left), max(s_, src.bounds.bottom), min(e, src.bounds.right), min(n, src.bounds.top), src.transform).round_offsets().round_lengths()
            z = src.read(1, window=win, masked=True).astype("float64").filled(np.nan)
            tr = src.window_transform(win)
            res = src.res
        rr, cc = np.indices(z.shape)
        xs, ys = tr * (cc.ravel() + 0.5, rr.ravel() + 0.5)
        xs, ys = np.asarray(xs), np.asarray(ys)
        H[name] = z.ravel() + datum.offset(ys, xs, fit)
        geo = (xs, ys, z.shape, tr)
    xs, ys, shape, tr = geo
    ny, nx = shape
    if nx < 3 or ny < 3:
        raise HTTPException(status_code=404, detail="The DEM covers too little of this circle for a 3D view.")
    px_km = math.sqrt(res[0] * res[1]) * KM_DEG * math.sqrt(math.cos(math.radians(lat)))
    ok = np.isfinite(H["raw"]) & np.isfinite(H["corrected"])
    notes = []
    if mode == "river":
        ch, why = _channel_mask(w, s_, e, n, tr, shape)
        if ch is None or not ch.any():
            raise HTTPException(status_code=404, detail=why or "No mapped river or stream in this circle: use the water-level mode.")
        low = {}
        for k in H:
            hand, dkm = _hand(H[k].reshape(shape), ch, px_km)
            low[k] = ok & (hand.ravel() <= rise_m) & (dkm.ravel() <= RIVER_MAX_KM) & np.isfinite(hand.ravel())
    else:
        low = {k: ok & (H[k] <= rise_m) for k in H}
    both, only_c, only_r = low["raw"] & low["corrected"], low["corrected"] & ~low["raw"], low["raw"] & ~low["corrected"]
    status = np.zeros(nx * ny, dtype=np.uint8)
    status[both], status[only_c], status[only_r] = 1, 2, 3
    status[~ok] = 9
    # terrain in decimetres (int16); no-data cells take the lowest valid height so the mesh stays closed
    def dm(h):
        v = np.where(np.isfinite(h), h, np.nanmin(h) if np.isfinite(h).any() else 0.0)
        return np.clip(np.round(v * 10), -32000, 32000)
    # people and cropland per DEM cell
    pop_path = next(iter((EXT / "population").glob("**/*.tif")), None)
    px_area = res[0] * res[1] * KM_DEG * KM_DEG * math.cos(math.radians(lat))
    inside = ((xs - lon) * KM_DEG * math.cos(math.radians(lat))) ** 2 + ((ys - lat) * KM_DEG) ** 2 <= radius_km ** 2
    people = np.zeros(nx * ny)
    if pop_path is not None:
        sel = np.nonzero(inside)[0]
        v = _sample(pop_path, xs[sel], ys[sel])
        people[sel] = np.where(np.isfinite(v) & (v > 0), v * (px_area / 0.01), 0.0)
    else:
        notes.append("Population raster not found, so people are not drawn.")
    crop_ha = np.zeros(nx * ny)
    sel = np.nonzero(inside)[0]
    if len(sel):
        dx, dy = res[0] * 0.3, res[1] * 0.3
        acc, cnt = np.zeros(len(sel)), np.zeros(len(sel))
        for ox, oy in ((-dx, -dy), (dx, -dy), (-dx, dy), (dx, dy)):
            f = _crop_flags(xs[sel] + ox, ys[sel] + oy)
            acc += np.where(np.isfinite(f), f, 0); cnt += np.isfinite(f)
        frac = np.where(cnt > 0, acc / np.maximum(cnt, 1), 0.0)
        crop_ha[sel] = frac * px_area * 100
    cells, tot = [], {k: {"people": 0.0, "crop_ha": 0.0} for k in ("all", "raw", "corrected", "both", "corrected_only", "raw_only")}
    for i in np.nonzero(inside & ((people >= 0.5) | (crop_ha >= 0.05)) & (status != 9))[0]:
        st, pv, cv = int(status[i]), float(people[i]), float(crop_ha[i])
        tot["all"]["people"] += pv; tot["all"]["crop_ha"] += cv
        for key, hit in (("both", st == 1), ("corrected_only", st == 2), ("raw_only", st == 3), ("raw", st in (1, 3)), ("corrected", st in (1, 2))):
            if hit:
                tot[key]["people"] += pv; tot[key]["crop_ha"] += cv
        cells.append([round(float(xs[i]), 5), round(float(ys[i]), 5), round(pv, 1), round(cv / (px_area * 100), 3), st])
    # buildings (VIDA bounding boxes drawn as rectangles); each takes the status of the DEM cell under its centre
    buildings, bcount, bnote = [], {k: 0 for k in ("all", "raw", "corrected", "both", "corrected_only", "raw_only")}, None
    bd = EXT / "buildings" / "vida"
    if not bd.exists():
        bnote = "Building footprints were not found in data/external/buildings/vida, so the buildings layer is empty."
    else:
        try:
            import pyarrow.parquet as pq
            x0g, y1g = tr * (0, 0)
            for f in bd.glob("buildings_*.parquet"):
                m = re.match(r"buildings_([\d.]+)_([\d.]+)\.parquet", f.name)
                if not m:
                    continue
                lo, la = float(m.group(1)), float(m.group(2))
                if lo > e or lo + 0.25 < w or la > n or la + 0.25 < s_:
                    continue
                low_names = {c.lower(): c for c in pq.read_schema(f).names}
                if not all(k in low_names for k in ("xmin", "ymin", "xmax", "ymax")):
                    bnote = "The building files have no bounding-box columns, so the buildings layer is empty."
                    break
                t = pq.read_table(f, columns=[low_names[k] for k in ("xmin", "ymin", "xmax", "ymax")])
                bx0, by0, bx1, by1 = (t[low_names[k]].to_numpy() for k in ("xmin", "ymin", "xmax", "ymax"))
                cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
                ins = ((cx - lon) * KM_DEG * math.cos(math.radians(lat))) ** 2 + ((cy - lat) * KM_DEG) ** 2 <= radius_km ** 2
                for j in np.nonzero(ins)[0]:
                    c_, r_ = int((cx[j] - x0g) / res[0]), int((y1g - cy[j]) / res[1])
                    st = int(status[r_ * nx + c_]) if (0 <= c_ < nx and 0 <= r_ < ny) else 9
                    if st == 9:
                        continue
                    bcount["all"] += 1
                    for key, hit in (("both", st == 1), ("corrected_only", st == 2), ("raw_only", st == 3), ("raw", st in (1, 3)), ("corrected", st in (1, 2))):
                        if hit:
                            bcount[key] += 1
                    if len(buildings) < 8000:
                        buildings.append([st, [round(float(bx0[j]), 6), round(float(by0[j]), 6), round(float(bx1[j]), 6), round(float(by0[j]), 6),
                                               round(float(bx1[j]), 6), round(float(by1[j]), 6), round(float(bx0[j]), 6), round(float(by1[j]), 6)]])
        except Exception as ex:  # noqa: BLE001
            bnote = f"Buildings could not be read ({ex}); the buildings layer is empty."
    if bnote:
        notes.append(bnote)
        bcount = None
    elif bcount["all"] > len(buildings):
        notes.append(f"Only the first {len(buildings):,} of {bcount['all']:,} buildings are drawn; the table counts all of them.")
    x0, y1 = tr * (0, 0)
    x1, y0 = tr * (nx, ny)
    notes.append("Heights above mean sea level (DEM height plus the fitted geoid offset), drawn exaggerated. " +
                 (f"River rise: cells within {rise_m:g} m of the nearest mapped river (OpenStreetMap, straight line, not a flow path)." if mode == "river" else f"Water level: cells at or below {rise_m:g} m above sea level."))
    return {"bounds": [float(x0), float(min(y0, y1)), float(x1), float(max(y0, y1))], "cell_deg": [float(res[0]), float(res[1])], "radius_km": radius_km, "rise_m": rise_m, "mode": mode,
            "terrain": {"nx": nx, "ny": ny, "raw": _b64(dm(H["raw"]), "<i2"), "corrected": _b64(dm(H["corrected"]), "<i2"), "status": _b64(status, "u1")},
            "cells": cells, "buildings": buildings, "totals": {"cells": tot, "buildings": bcount}, "notes": notes, "tile": tile}
