import json

import numpy as np
import pandas as pd
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box, mapping

from ghats_dem.hazard import districts as D
from ghats_dem.hazard import exposure as X
from ghats_dem.hazard import flood_frequency as ff
from ghats_dem.hazard import tables as T


def write_tif(path, arr, transform, crs="EPSG:4326", nodata=None, dtype=None):
    with rasterio.open(path, "w", driver="GTiff", height=arr.shape[0], width=arr.shape[1], count=1, dtype=dtype or arr.dtype, crs=crs,
                       transform=transform, nodata=nodata) as d:
        d.write(arr.astype(dtype or arr.dtype), 1)


def two_districts():
    return [D.District("a", "Alpha", box(0, 0, 1, 1)), D.District("b", "Beta Nagar", box(1, 0, 2, 1))]


def test_assign_points_and_names():
    ds = two_districts()
    idx = D.assign_points(ds, [0.5, 1.5, 3.0], [0.5, 0.5, 0.5])
    assert list(idx) == [0, 1, -1]
    assert D.match_names(["BETA NAGAR", "Alpah", "Zzz"], ds) == {"BETA NAGAR": "Beta Nagar", "Alpah": "Alpha", "Zzz": None}
    assert D.norm_name("Tamil Nādu") == "tamilnadu"


def test_load_districts_filters_by_state(tmp_path):
    feats = [{"type": "Feature", "properties": {"shapeName": n, "shapeID": n}, "geometry": mapping(g)}
             for n, g in [("In", box(0, 0, 1, 1)), ("Out", box(5, 5, 6, 6)), ("Half", box(0.9, 0, 1.9, 1))]]
    p = tmp_path / "x-ADM2.geojson"
    p.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
    got = D.load_districts(box(0, 0, 1.2, 1), p)
    assert [d.name for d in got] == ["In"]


def make_scene(tmp, name, flooded_cols, excl_cols=None, nodata_cols=None):
    """Scene on a UTM grid around lon 77.0, lat 10.0 (zone 43N)."""
    arr = np.zeros((100, 100), dtype="uint8")
    arr[:, flooded_cols[0]:flooded_cols[1]] = 1
    if nodata_cols:
        arr[:, nodata_cols[0]:nodata_cols[1]] = 255
    from pyproj import Transformer
    x, y = Transformer.from_crs(4326, 32643, always_xy=True).transform(76.99, 10.01)
    tr = from_origin(x, y, 20, 20)
    p = tmp / "ensemble_flood_extent" / "2020" / "07" / f"ENSEMBLE_FLOOD_EXTENT_{name}.tif"
    p.parent.mkdir(parents=True, exist_ok=True)
    write_tif(p, arr, tr, "EPSG:32643", nodata=255)
    ex = None
    if excl_cols:
        e = np.zeros((100, 100), dtype="uint8")
        e[:, excl_cols[0]:excl_cols[1]] = 1
        ex = tmp / "exclusion_mask" / "2020" / "07" / f"EXCLUSION_MASK_{name}.tif"
        ex.parent.mkdir(parents=True, exist_ok=True)
        write_tif(ex, e, tr, "EPSG:32643", nodata=255)
    return p


def test_flood_frequency_end_to_end(tmp_path):
    make_scene(tmp_path, "20200710_A", (10, 30))
    make_scene(tmp_path, "20200711_B", (20, 40), excl_cols=(20, 25))
    make_scene(tmp_path, "20200712_C", (0, 0), nodata_cols=(0, 100))                 # all no-data: contributes nothing
    scenes = ff.list_scenes(tmp_path)
    assert len(scenes) == 3 and sum(s["exclusion"] is not None for s in scenes) == 1
    grid = ff.BoxGrid("t", (76.99, 9.99, 77.01, 10.01), 0.0002)
    fl = np.zeros((grid.height, grid.width), "uint16")
    va = np.zeros_like(fl)
    used = 0
    for s in scenes:
        r = ff.scene_masks(s, grid)
        if r:
            fl += r[0]
            va += r[1]
            used += 1
    assert used == 2 and va.max() == 2 and fl.max() == 2 and fl.sum() > 0
    freq, perm, event = ff.summarise(fl, va, min_obs=2)
    assert np.nanmax(freq) == 1.0 and np.isnan(freq[va < 2]).all()
    assert perm.sum() == (freq >= 0.9).sum() and np.isnan(event[perm == 1]).all()
    tif = tmp_path / "out.tif"
    ff.write_box_tif(tif, grid, fl, va, freq, perm, event)
    fd = X.load_flood(tif, 0.05, min_obs=2)
    assert fd["covered"].any() and fd["flooded"].shape == fd["covered"].shape


def test_scene_outside_box_is_skipped(tmp_path):
    make_scene(tmp_path, "20200710_A", (10, 30))
    far = ff.BoxGrid("far", (79.0, 12.0, 79.1, 12.1), 0.0002)
    assert ff.scene_masks(ff.list_scenes(tmp_path)[0], far) is None


def test_population_landcover_and_flood_exposure(tmp_path):
    ds = two_districts()
    pop = np.ones((100, 200), "float32")
    pop[0, 0] = -99999
    ptif = tmp_path / "pop.tif"
    write_tif(ptif, pop, from_origin(0, 1, 0.01, 0.01), nodata=-99999)
    got = X.population_by_district(ptif, ds)
    assert got["Alpha"] == pytest.approx(100 * 100 - 1, abs=120) and got["Beta Nagar"] == pytest.approx(10000, abs=120)
    wc = np.full((100, 200), 40, "uint8")
    wc[:, 100:] = 80
    wtif = tmp_path / "wc.tif"
    write_tif(wtif, wc, from_origin(0, 1, 0.01, 0.01))
    lc = X.landcover_by_district([wtif], ds, factor=2)
    assert lc.loc[0, "cropland_km2"] > 0 and lc.loc[1, "water_km2"] > 0 and lc.loc[0, "water_km2"] < 1e-6
    # flood footprint covers the left half of Alpha only
    cov = np.ones((100, 100), bool)
    fl = np.zeros((100, 100), bool)
    fl[:, :50] = True
    flood = {"transform": from_origin(0, 1, 0.01, 0.01), "covered": cov, "flooded": fl}
    r = X.raster_exposure(ptif, ds, flood, lambda a, tr: a)
    tot, covd, flooded = r["Alpha"]
    assert flooded == pytest.approx(covd / 2, rel=0.05)
    assert "Beta Nagar" not in r


def test_buildings_osm_health(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq
    ds = two_districts()
    t = pd.DataFrame({"xmin": [0.1, 1.1, 1.2], "ymin": [0.1, 0.1, 0.2], "xmax": [0.11, 1.11, 1.21], "ymax": [0.11, 0.11, 0.21], "area_in_meters": [50.0, 60.0, 70.0]})
    f = tmp_path / "b.parquet"
    pq.write_table(pa.Table.from_pandas(t), f)
    b = X.buildings_by_district([f], ds)
    assert list(b.buildings) == [1, 2] and b.building_area_m2[1] == 130
    flood = {"transform": from_origin(1, 1, 0.05, 0.05), "covered": np.ones((20, 20), bool), "flooded": np.ones((20, 20), bool)}
    b2 = X.buildings_by_district([f], ds, flood)
    assert list(b2.buildings_in_observed_flood) == [0, 2]
    osm = {"elements": [
        {"type": "way", "id": 1, "tags": {"highway": "primary"}, "geometry": [{"lat": 0.5, "lon": 0.1}, {"lat": 0.5, "lon": 0.2}, {"lat": 0.5, "lon": 0.3}]},
        {"type": "way", "id": 1, "tags": {"highway": "primary"}, "geometry": [{"lat": 0.5, "lon": 0.1}, {"lat": 0.5, "lon": 0.2}, {"lat": 0.5, "lon": 0.3}]},
        {"type": "node", "id": 2, "lat": 0.5, "lon": 1.5, "tags": {"amenity": "school"}}]}
    (tmp_path / "osm_a.json").write_text(json.dumps(osm))
    (tmp_path / "osm_b.json").write_text(json.dumps(osm))
    roads, fac = X.osm_by_district(sorted(tmp_path.glob("osm_*.json")), ds)
    assert roads.loc[0, "road_primary_km"] == pytest.approx(22.2, rel=0.02) and fac.loc[1, "osm_school"] == 1 and fac.loc[0, "osm_school"] == 0
    (tmp_path / "h.csv").write_text("name,Latitude,Longitude\nx,0.5,0.5\ny,0.5,1.5\nz,0.6,1.6\nw,,\n")
    h = X.health_by_district(tmp_path / "h.csv", ds)
    assert list(h.nin_health_facilities) == [1, 2]


def test_lake_tables_long_wide_single(tmp_path):
    (tmp_path / "long.csv").write_text("Date,Lake,Storage (mcft)\n2020-01-01,Poondi,1000\n2020-01-01,Redhills,500\n2020-02-01,Poondi,800\n2020-02-01,Redhills,400\n")
    (tmp_path / "wide.csv").write_text("Date,Chembarambakkam,Cholavaram\n01-01-2020,200,100\n01-02-2020,150,90\n")
    (tmp_path / "poondi_single.csv").write_text("year,month,level\n2020,3,700\n2020,4,650\n")
    df = T.lake_monthly(sorted(tmp_path.glob("*.csv")))
    assert set(df.lake) >= {"poondi", "redhills", "chembarambakkam", "cholavaram"}
    assert df[(df.lake == "poondi") & (df.month == "2020-01-01")].storage_mcft.iloc[0] == 1000
    assert df.groupby("lake").pct_of_record_max.max().round().eq(100).all()
    tot = T.lake_total(df)
    assert len(tot) == 0 or tot.total_mcft.min() > 0


def test_chirps_power_and_join(tmp_path):
    ds = two_districts()
    rain = np.zeros((4, 20, 40), "float32")
    rain[:, :, :] = 5.0
    dates = np.array(["2020-07-01", "2020-07-02", "2020-08-01", "2020-08-02"])
    np.savez_compressed(tmp_path / "chirps_2020.npz", dates=dates, rain_mm=rain, bbox_wsen=np.array([0.0, 0.0, 2.0, 1.0]), pixel_deg=0.05)
    r = T.chirps_monthly([tmp_path / "chirps_2020.npz"], ds)
    assert len(r) == 4 and (r[r.month == "2020-07-01"].rain_mm == 10).all() and (r.rain_days_over_2p5mm == 2).all()
    pdir = tmp_path / "power_10.500_77.500.csv"
    pd.DataFrame({"date": ["2020-07-01", "2020-07-02"], "T2M": [25.0, 27.0], "PRECTOTCORR": [1.0, 2.0]}).to_csv(pdir, index=False)
    pw = T.power_monthly([pdir])
    assert pw.T2M.iloc[0] == 26 and pw.PRECTOTCORR.iloc[0] == 3 and pw.lat.iloc[0] == 10.5
    lakes = pd.DataFrame({"lake": ["a", "a"], "month": pd.to_datetime(["2020-07-01", "2020-08-01"]), "storage_mcft": [100.0, 50.0]})
    rr = r.assign(district=r.district.replace({"Alpha": "Chennai"}))
    j = T.chennai_join(rr, lakes)
    assert len(j) == 2 and "rain_mm_Chennai" in j.columns


def test_lake_file_with_year_rows_and_month_columns(tmp_path):
    f = tmp_path / "Red Hills Lake (Puzhal Aeri) Storage Levels from 2003.csv"
    f.write_text("Year,Jan,Feb,Mar,Apr,May,Jun,Jul,Aug,Sep,Oct,Nov,Dec\n2003,100,90,80,70,60,50,40,30,20,10,5,\n2004,\"1,200\",-,3,4,5,6,7,8,9,10,11,12\n")
    g = tmp_path / "Poondi Lake Storage Levels from 2003.csv"
    g.write_text("Year,Jan (In mcft),Feb,Mar,Apr,May,Jun,Jul,Aug,Sep,Oct,Nov,Dec\n2003,500,400,300,200,100,90,80,70,60,50,40,30\n")
    df = T.lake_monthly([f, g])
    assert set(df.lake) == {"redhills", "poondi"}
    rh = df[df.lake == "redhills"].set_index("month").storage_mcft
    assert rh[pd.Timestamp("2003-01-01")] == 100 and rh[pd.Timestamp("2004-01-01")] == 1200
    assert pd.Timestamp("2004-02-01") not in rh.index and pd.Timestamp("2003-12-01") not in rh.index
    assert len(df[df.lake == "poondi"]) == 12


def test_real_gfm_names_pair_flood_and_exclusion_files():
    a = ff.stem_key("ENSEMBLE_FLOOD_20190607T002431_VV_AS020M_E024N006T3.tif")
    b = ff.stem_key("EXCLUSION_LAYER_20190607T002431_VV_AS020M_E024N006T3.tif")
    assert a == b == ff.stem_key("ENSEMBLE_FLOOD_20190607T002431_VV_AS020M_E024N006T3")      # the items.csv id has the same key


def test_union_territories_are_left_out(tmp_path):
    feats = [{"type": "Feature", "properties": {"shapeName": n, "shapeID": n}, "geometry": mapping(box(i, 0, i + 1, 1))} for i, n in enumerate(["Chennai", "Puducherry", "Karaikal"])]
    p = tmp_path / "x-ADM2.geojson"
    p.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
    assert [d.name for d in D.load_districts(box(-1, -1, 5, 2), p)] == ["Chennai"]


def test_lake_total_ignores_short_record_lakes():
    months = pd.date_range("2003-01-01", periods=50, freq="MS")
    long_ = pd.DataFrame({"lake": "poondi", "month": months, "storage_mcft": 10.0})
    long2 = pd.DataFrame({"lake": "redhills", "month": months, "storage_mcft": 5.0})
    short = pd.DataFrame({"lake": "kannankottai", "month": months[-5:], "storage_mcft": 1.0})
    tot = T.lake_total(pd.concat([long_, long2, short]))
    assert len(tot) == 50 and tot.total_mcft.iloc[0] == 15


def test_exclusion_is_paired_through_items_csv_when_names_differ(tmp_path):
    import csv
    make_scene(tmp_path, "20200710_A", (10, 30))
    make_scene(tmp_path, "20200711_B", (20, 40))
    shared = tmp_path / "exclusion_mask" / "2020" / "07" / "TILE_EXCLUSION_MASK_ONE_FOR_ALL.tif"           # name matches neither scene
    shared.parent.mkdir(parents=True, exist_ok=True)
    shared.write_bytes(b"x")
    flood = sorted((tmp_path / "ensemble_flood_extent").rglob("*.tif"))
    with open(tmp_path / "items.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["ensemble_flood_extent", "exclusion_mask"])
        w.writeheader()
        for f in flood:
            w.writerow({"ensemble_flood_extent": str(f.relative_to(tmp_path)).replace("/", "\\"), "exclusion_mask": str(shared.relative_to(tmp_path)).replace("/", "\\")})
    scenes = ff.list_scenes(tmp_path)
    assert all(s["paired_by"] == "items.csv" and s["exclusion"] == shared for s in scenes) and len(scenes) == len(flood)
