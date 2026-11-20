"""District exposure counts: people, buildings, land cover, roads, facilities, plus the part that lies in observed flood footprints."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.transform import Affine
from rasterio.warp import reproject
from rasterio.windows import from_bounds

from ghats_dem.hazard.districts import District, assign_points, pick, pixel_area_km2

WORLDCOVER = {10: "tree_cover", 20: "shrubland", 30: "grassland", 40: "cropland", 50: "built_up", 60: "bare", 70: "snow_ice", 80: "water",
              90: "wetland", 95: "mangrove", 100: "moss_lichen"}


def read_window(ds, bounds, factor: int = 1, resampling=Resampling.nearest, band: int = 1):
    """(array, transform) for the part of `ds` inside `bounds`, optionally decimated by `factor`; None if no overlap."""
    w, s, e, n = bounds
    b = ds.bounds
    w, s, e, n = max(w, b.left), max(s, b.bottom), min(e, b.right), min(n, b.top)
    if e <= w or n <= s:
        return None
    win = from_bounds(w, s, e, n, ds.transform).round_offsets().round_lengths()
    if win.width < 1 or win.height < 1:
        return None
    oh, ow = max(1, int(math.ceil(win.height / factor))), max(1, int(math.ceil(win.width / factor)))
    arr = ds.read(band, window=win, out_shape=(oh, ow), resampling=resampling, boundless=False)
    tr = ds.window_transform(win) * Affine.scale(win.width / ow, win.height / oh)
    return arr, tr


def district_mask(d: District, shape, transform):
    return geometry_mask([d.geom], out_shape=shape, transform=transform, invert=True)


def lat_of_rows(transform, nrows: int):
    return transform.f + (np.arange(nrows) + 0.5) * transform.e


def population_by_district(pop_tif: Path, districts: list[District]) -> dict:
    out = {}
    with rasterio.open(pop_tif) as ds:
        nd = ds.nodata
        for d in districts:
            r = read_window(ds, d.bounds)
            if r is None:
                out[d.name] = 0.0
                continue
            a, tr = r
            m = district_mask(d, a.shape, tr)
            a = a.astype("float64")
            bad = (a < 0) | ~np.isfinite(a)
            if nd is not None:
                bad |= a == nd
            out[d.name] = float(a[m & ~bad].sum())
    return out


def landcover_by_district(tiles: list[Path], districts: list[District], factor: int = 5) -> pd.DataFrame:
    """Area (km2) per WorldCover class per district; 10 m tiles read at `factor` times coarser, nearest."""
    rows = []
    for d in districts:
        acc: dict[int, float] = {}
        for t in tiles:
            with rasterio.open(t) as ds:
                r = read_window(ds, d.bounds, factor)
                if r is None:
                    continue
                a, tr = r
                m = district_mask(d, a.shape, tr)
                area = pixel_area_km2(lat_of_rows(tr, a.shape[0]), abs(tr.a), abs(tr.e))[:, None] * np.ones((1, a.shape[1]))
                for c in np.unique(a[m]):
                    acc[int(c)] = acc.get(int(c), 0.0) + float(area[m & (a == c)].sum())
        row = {"district": d.name, "area_km2": sum(acc.values())}
        for c, n in WORLDCOVER.items():
            row[f"{n}_km2"] = acc.get(c, 0.0)
        rows.append(row)
    return pd.DataFrame(rows)


def buildings_by_district(files: list[Path], districts: list[District], flood: dict | None = None) -> pd.DataFrame:
    """Footprint count and area per district by footprint centre; `flood` (optional) = {'freq','transform','valid'...} to count flooded ones."""
    import pyarrow.parquet as pq
    n = np.zeros(len(districts))
    area = np.zeros(len(districts))
    n_cov = np.zeros(len(districts))
    n_fl = np.zeros(len(districts))
    for f in files:
        t = pq.read_table(f, columns=["xmin", "ymin", "xmax", "ymax", "area_in_meters"]).to_pandas()
        if t.empty:
            continue
        cx, cy = ((t.xmin + t.xmax) / 2).to_numpy(), ((t.ymin + t.ymax) / 2).to_numpy()
        idx = assign_points(districts, cx, cy)
        for i in range(len(districts)):
            sel = idx == i
            if sel.any():
                n[i] += sel.sum()
                area[i] += float(t.area_in_meters.to_numpy()[sel].sum())
        if flood:
            cov, fl = flood_at_points(flood, cx, cy)
            for i in range(len(districts)):
                sel = idx == i
                n_cov[i] += (cov & sel).sum()
                n_fl[i] += (fl & sel).sum()
    df = pd.DataFrame({"district": [d.name for d in districts], "buildings": n.astype(int), "building_area_m2": area})
    if flood:
        df["buildings_in_flood_data_area"] = n_cov.astype(int)
        df["buildings_in_observed_flood"] = n_fl.astype(int)
    return df


def flood_at_points(flood: dict, x, y):
    """(covered, flooded) booleans for points, given a flood dict from `load_flood`."""
    tr = flood["transform"]
    col = np.floor((np.asarray(x) - tr.c) / tr.a).astype(int)
    row = np.floor((np.asarray(y) - tr.f) / tr.e).astype(int)
    h, w = flood["covered"].shape
    ok = (row >= 0) & (row < h) & (col >= 0) & (col < w)
    cov = np.zeros(len(col), bool)
    fl = np.zeros(len(col), bool)
    cov[ok] = flood["covered"][row[ok], col[ok]]
    fl[ok] = flood["flooded"][row[ok], col[ok]]
    return cov, fl


def load_flood(freq_tif: Path, threshold: float = 0.05, min_obs: int = 3) -> dict:
    """Event-flood footprint of one focus box: flooded = event frequency >= threshold; covered = enough observations."""
    with rasterio.open(freq_tif) as ds:
        ev, valid = ds.read(2), ds.read(4)
        perm = ds.read(5)
        tr = ds.transform
    covered = valid >= min_obs
    flooded = covered & (perm == 0) & (np.nan_to_num(ev, nan=0.0) >= threshold)
    return {"transform": tr, "covered": covered, "flooded": flooded, "crs": "EPSG:4326"}


def fraction_on_grid(mask: np.ndarray, src_transform, dst_shape, dst_transform) -> np.ndarray:
    """Share of each destination cell covered by True cells of `mask` (area average)."""
    out = np.zeros(dst_shape, dtype="float32")
    reproject(mask.astype("float32"), out, src_transform=src_transform, src_crs="EPSG:4326", dst_transform=dst_transform, dst_crs="EPSG:4326",
              resampling=Resampling.average, src_nodata=None, dst_nodata=None)
    return out


def raster_exposure(ds_path: Path, districts: list[District], flood: dict, value_fn, factor: int = 1):
    """For each district: (total, in flood-data area, in observed flood) of a raster value, using area-average footprint fractions."""
    res = {}
    fw, fs, fe, fn = rasterio.transform.array_bounds(*flood["covered"].shape, flood["transform"])
    with rasterio.open(ds_path) as ds:
        for d in districts:
            w, s, e, n = d.bounds
            bb = (max(w, fw), max(s, fs), min(e, fe), min(n, fn))
            if bb[2] <= bb[0] or bb[3] <= bb[1]:
                continue
            r = read_window(ds, bb, factor)
            if r is None:
                continue
            a, tr = r
            m = district_mask(d, a.shape, tr)
            vals = value_fn(a, tr).astype("float64")
            vals[~np.isfinite(vals) | (vals < 0)] = 0
            cov = fraction_on_grid(flood["covered"], flood["transform"], a.shape, tr)
            fl = fraction_on_grid(flood["flooded"], flood["transform"], a.shape, tr)
            res[d.name] = (float(vals[m].sum()), float((vals * (cov > 0.5))[m].sum()), float((vals * fl)[m].sum()))
    return res


def haversine_km(lat, lon):
    lat, lon = np.radians(np.asarray(lat, float)), np.radians(np.asarray(lon, float))
    dlat, dlon = np.diff(lat), np.diff(lon)
    a = np.sin(dlat / 2) ** 2 + np.cos(lat[:-1]) * np.cos(lat[1:]) * np.sin(dlon / 2) ** 2
    return float((2 * 6371.0088 * np.arcsin(np.sqrt(a))).sum())


def osm_by_district(files: list[Path], districts: list[District]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(road and waterway km per class, facility counts per type) per district. Each OSM element is counted once; a way belongs to the
    district that holds its middle vertex (a long road is not split across districts)."""
    seen = set()
    lines, pts = [], []
    for f in files:
        for el in json.loads(Path(f).read_text(encoding="utf-8")).get("elements", []):
            key = (el.get("type"), el.get("id"))
            if key in seen:
                continue
            seen.add(key)
            tags = el.get("tags", {})
            geom = el.get("geometry")
            if el["type"] == "way" and geom and ("highway" in tags or "waterway" in tags):
                lat = [g["lat"] for g in geom]
                lon = [g["lon"] for g in geom]
                kind = ("road_" + tags["highway"]) if "highway" in tags else ("waterway_" + tags["waterway"])
                lines.append((kind, lat[len(lat) // 2], lon[len(lon) // 2], haversine_km(lat, lon) if len(lat) > 1 else 0.0))
            elif "amenity" in tags:
                if el["type"] == "node" and "lat" in el:
                    pts.append((tags["amenity"], el["lat"], el["lon"]))
                elif geom:
                    pts.append((tags["amenity"], float(np.mean([g["lat"] for g in geom])), float(np.mean([g["lon"] for g in geom]))))
    names = [d.name for d in districts]
    ldf = pd.DataFrame(lines, columns=["kind", "lat", "lon", "km"])
    if len(ldf):
        ldf["i"] = assign_points(districts, ldf.lon, ldf.lat)
        roads = ldf[ldf.i >= 0].pivot_table(index="i", columns="kind", values="km", aggfunc="sum", fill_value=0.0)
    else:
        roads = pd.DataFrame()
    roads = roads.reindex(range(len(districts)), fill_value=0.0)
    roads.insert(0, "district", names)
    roads.columns = [str(c) + ("_km" if c != "district" else "") for c in roads.columns]
    pdf = pd.DataFrame(pts, columns=["kind", "lat", "lon"])
    if len(pdf):
        pdf["i"] = assign_points(districts, pdf.lon, pdf.lat)
        fac = pdf[pdf.i >= 0].pivot_table(index="i", columns="kind", values="lat", aggfunc="count", fill_value=0)
    else:
        fac = pd.DataFrame()
    fac = fac.reindex(range(len(districts)), fill_value=0)
    fac.insert(0, "district", names)
    fac.columns = [("osm_" + str(c)) if c != "district" else c for c in fac.columns]
    return roads.reset_index(drop=True), fac.reset_index(drop=True)


def health_by_district(csv_path: Path, districts: list[District]) -> pd.DataFrame:
    df = pd.read_csv(csv_path, low_memory=False)
    la, lo = pick(df.columns, "latitude", "lat"), pick(df.columns, "longitude", "lon", "long")
    if la is None or lo is None:
        raise ValueError(f"no latitude/longitude columns in {csv_path.name}: {list(df.columns)[:15]}")
    x, y = pd.to_numeric(df[lo], errors="coerce"), pd.to_numeric(df[la], errors="coerce")
    ok = x.notna() & y.notna()
    idx = assign_points(districts, x[ok].to_numpy(), y[ok].to_numpy())
    counts = np.bincount(idx[idx >= 0], minlength=len(districts))
    return pd.DataFrame({"district": [d.name for d in districts], "nin_health_facilities": counts})
