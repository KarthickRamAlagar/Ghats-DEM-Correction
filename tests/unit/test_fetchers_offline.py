"""Offline tests of the fetcher LOGIC (parsing, selection, compositing). Live downloads are checked by `make smoke-test`."""
from datetime import date, datetime
from types import SimpleNamespace

import h5py
import numpy as np
import pandas as pd
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box

from ghats_dem.fetchers import cartodem as CD
from ghats_dem.fetchers import icesat2 as I2
from ghats_dem.fetchers import sentinel1 as S1
from ghats_dem.fetchers import sentinel2 as S2
from ghats_dem.fetchers import worldcover as WC
from tests.conftest import small_grid


# ----------------------------------------------------------------------------- ICESat-2
def _fake_atl08(path, n=6, with_uncertainty=True):
    lat = np.array([11.5, 11.6, 11.7, 25.0, 11.55, 11.65])[:n]
    lon = np.array([76.5, 76.6, 76.7, 80.0, 76.55, 76.65])[:n]
    with h5py.File(path, "w") as f:
        for gt, spot in (("gt1l", 2), ("gt1r", 1), ("gt2l", 4)):
            g = f.create_group(f"{gt}/land_segments")
            g.parent.attrs["atlas_spot_number"] = spot
            g.create_dataset("latitude", data=lat); g.create_dataset("longitude", data=lon)
            t = g.create_group("terrain")
            t.create_dataset("h_te_best_fit", data=np.array([700.0, 710, 720, 100, 3.4e38, 730])[:n])
            if with_uncertainty:
                t.create_dataset("h_te_uncertainty", data=np.full(n, 1.5))
            t.create_dataset("terrain_slope", data=np.full(n, 0.2))
            g.create_dataset("terrain_flg", data=np.zeros(n, dtype=np.int8))
            c = g.create_group("canopy"); c.create_dataset("h_canopy", data=np.full(n, 12.0))
    return path


def test_parse_granule_id():
    m = I2.parse_granule_id("ATL08_20230115081919_04061808_007_01")
    assert m == {"source_date": "2023-01-15", "source_year": 2023, "rgt": 406, "cycle": 18}
    assert I2.parse_granule_id("garbage")["source_year"] is None


def test_extract_points_finds_fields_by_name_and_clips_to_polygon(tmp_path):
    p = _fake_atl08(tmp_path / "ATL08_20230115081919_04061808_007_01.h5")
    df, missing = I2.extract_points_from_atl08(p, box(76.0, 11.0, 77.0, 12.0))
    assert len(df) == 3 * 5                                   # 5 inside the box per beam group, the plains point (25N) dropped
    assert df["h_te_uncertainty"].eq(1.5).all() and df["atl08_terrain_slope"].eq(0.2).all() and df["h_canopy"].eq(12.0).all()
    assert df["elevation_ref"].isna().sum() == 3              # the 3.4e38 fill value becomes NaN, once per beam group
    assert set(df["beam_strength"]) == {"strong", "weak"}     # spots 1 -> strong, 2 and 4 -> weak
    assert df.loc[df["spot"] == 1, "beam_strength"].eq("strong").all()
    assert "n_te_photons" in missing                          # absent field -> NaN column + reported
    assert df["n_te_photons"].isna().all() and (df["source_year"] == 2023).all()
    assert list(df.columns) == I2.OUTPUT_COLUMNS


def test_missing_optional_field_does_not_crash(tmp_path):
    p = _fake_atl08(tmp_path / "ATL08_20230115081919_04061808_007_01.h5", with_uncertainty=False)
    df, missing = I2.extract_points_from_atl08(p, box(76.0, 11.0, 77.0, 12.0))
    assert df["h_te_uncertainty"].isna().all() and "h_te_uncertainty" in missing


def test_granule_with_no_points_gives_empty_frame_with_schema(tmp_path):
    p = _fake_atl08(tmp_path / "ATL08_20230115081919_04061808_007_01.h5")
    df, _ = I2.extract_points_from_atl08(p, box(10, 10, 11, 11))
    assert len(df) == 0 and list(df.columns) == I2.OUTPUT_COLUMNS


def test_consolidate_dedupes_and_skips_empty(tmp_path):
    d = tmp_path / "g"; d.mkdir()
    a = pd.DataFrame({c: [1.0, 1.0] for c in I2.OUTPUT_COLUMNS}); a["source_date"] = "2023-01-15"
    a.to_parquet(d / "a.parquet"); pd.DataFrame(columns=I2.OUTPUT_COLUMNS).to_parquet(d / "empty.parquet")
    out = I2.consolidate_all_points(d, tmp_path / "all.parquet")
    assert len(out) == 1                                         # exact duplicate removed, empty file ignored
    assert I2.get_processed_granule_ids(d) == {"a", "empty"}


# ----------------------------------------------------------------------------- Sentinel-2
def test_season_windows_wrap_and_nonwrap():
    assert S2.season_windows([2023], [12, 1, 2, 3]) == [("2022-12-01", "2023-03-31")]
    assert S2.season_windows([2023], [3, 4, 5]) == [("2023-03-01", "2023-05-31")]
    assert S2.season_windows([2020], [11, 12, 1]) == [("2019-11-01", "2020-01-31")]
    assert S2.season_windows([2024], [1, 2]) == [("2024-01-01", "2024-02-29")]      # leap year end of February
    assert S2.season_windows([2022, 2023], [6]) == [("2022-06-01", "2022-06-30"), ("2023-06-01", "2023-06-30")]


def _item(i, cloud, mgrs=None, dt=datetime(2023, 1, 15), scale=None):
    props = {"eo:cloud_cover": cloud}
    if mgrs:
        props["s2:mgrs_tile"] = mgrs
    assets = {}
    if scale is not None:
        assets["B04"] = SimpleNamespace(extra_fields={"raster:bands": [{"scale": scale[0], "offset": scale[1]}]})
    return SimpleNamespace(id=i, properties=props, datetime=dt, assets=assets)


def test_select_scenes_keeps_lowest_cloud_per_square():
    items = [_item(f"a{k}", c, "43PGP") for k, c in enumerate([50, 5, 20, 1])] + [_item("b0", 90, "43PGN")]
    chosen = S2.select_scenes(items, max_per_mgrs=2)
    assert sorted(i.id for i in chosen) == ["a1", "a3", "b0"]       # a3 (1%) and a1 (5%); the other square is not crowded out


def test_mgrs_parsed_from_item_id_when_property_missing():
    it = _item("S2B_MSIL2A_20230115T050109_R019_T43PGP_20230115T080000", 3)
    assert S2.mgrs_of(it) == "43PGP"


def test_reflectance_scale_offset_rules():
    assert S2.scale_offset(_item("x", 1, scale=(1e-4, -0.1)), "B04") == (1e-4, -0.1)              # published metadata wins
    assert S2.scale_offset(_item("x", 1, dt=datetime(2023, 1, 1)), "B04") == (1e-4, -0.1)           # baseline 04.00 default
    assert S2.scale_offset(_item("x", 1, dt=datetime(2021, 6, 1)), "B04") == (1e-4, 0.0)


def test_median_composite_equals_numpy_nanmedian_and_counts_observations(tmp_path):
    rng = np.random.default_rng(0)
    layers = [rng.random((40, 50)).astype(np.float32) for _ in range(5)]
    layers[0][:10] = np.nan; layers[1][:10] = np.nan; layers[2][:10] = np.nan; layers[3][:10] = np.nan; layers[4][:10] = np.nan
    layers[1][20:30, 5:9] = np.nan
    med, nobs = S2.median_composite(5, (40, 50), lambda: iter(layers), tmp_path, chunk_rows=7)
    ref = np.nanmedian(np.stack(layers).astype(np.float16).astype(np.float32), axis=0)
    assert np.allclose(med, ref, equal_nan=True, atol=1e-3)
    assert nobs[0, 0] == 0 and nobs[15, 0] == 5 and nobs[25, 6] == 4 and np.isnan(med[0, 0])
    assert not list(tmp_path.glob("*.npy"))                                   # temporary stack cleaned up


def test_median_composite_wrong_layer_count_raises(tmp_path):
    with pytest.raises(RuntimeError):
        S2.median_composite(3, (4, 4), lambda: iter([np.zeros((4, 4))]), tmp_path)


# ----------------------------------------------------------------------------- WorldCover
def test_class_fractions_pure_function():
    g = small_grid("N11E076", halo=0)
    n = int(round(0.05 / (1 / 12000)))                       # 10 m source cells covering the 0.05 deg tile
    src = np.full((n, n), 40, dtype=np.uint8)                # all cropland ...
    src[: n // 2] = 10                                       # ... except the northern half which is tree cover
    tr = from_origin(g.lon0, g.lat0 + g.tile_deg, 1 / 12000, 1 / 12000)
    out = WC.class_fractions(src, tr, "EPSG:4326", g, {"tree": 10, "crop": 40})
    tree, crop = out["wc_tree_frac"], out["wc_crop_frac"]
    assert tree[5, 90] == pytest.approx(1.0, abs=1e-3) and tree[-5, 90] == pytest.approx(0.0, abs=1e-3)
    assert np.allclose(np.nan_to_num(tree + crop)[10:-10, 10:-10], 1.0, atol=1e-3)     # fractions add up to the whole cell
    assert out["wc_class"][5, 90] == 10 and out["wc_class"][-5, 90] == 40


# ----------------------------------------------------------------------------- CartoDEM
def _write_dem(path, west, south, size_deg, value, nodata=-32768.0, n=60):
    tr = from_origin(west, south + size_deg, size_deg / n, size_deg / n)
    arr = np.full((n, n), value, dtype=np.float32)
    with rasterio.open(path, "w", driver="GTiff", height=n, width=n, count=1, dtype="float32", crs="EPSG:4326",
                       transform=tr, nodata=nodata) as d:
        d.write(arr, 1)


def test_cartodem_index_coverage_checklist_and_read(tmp_path, monkeypatch):
    td = tmp_path / "tiles"; td.mkdir()
    _write_dem(td / "any_name_1.tif", 76.0, 11.0, 1.0, 900.0)
    _write_dem(td / "other.tif", 77.0, 11.0, 0.5, 500.0)               # 0.5 x 0.5 deg square: a quarter of tile N11E077
    (td / "broken.tif").write_bytes(b"not a tiff")
    entries = CD.index_tiles(td, tmp_path / "idx.json")
    assert sum("error" in e for e in entries) == 1 and (tmp_path / "idx.json").exists()
    rep = CD.coverage_report(["N11E076", "N11E077", "N11E078"], entries)
    assert rep["coverage"]["N11E076"] == pytest.approx(1.0, abs=1e-3)
    assert rep["coverage"]["N11E077"] == pytest.approx(0.25, abs=1e-3)
    assert rep["missing"] == ["N11E078"] and rep["partial"] == ["N11E077"] and rep["unreadable"] == ["broken.tif"]
    csv_path = CD.write_checklist(["N11E076"], {"tamil_nadu": ["N11E076"]}, tmp_path / "list.csv")
    assert "N11E076,11.5,76.5,tamil_nadu" in csv_path.read_text()
    # reading a small window straight from the file
    g = small_grid("N11E076", halo=2)
    dem = CD.read_dem_tile(g, entries)
    core = dem[g.core_slice()]                       # the halo pokes outside the synthetic file, so only the core must be filled
    assert np.nanmedian(core) == pytest.approx(900.0) and np.isfinite(core).all()
    assert CD.read_dem_tile(small_grid("N11E079"), entries) is None


def test_cartodem_nodata_becomes_nan_and_out_of_range_dropped(tmp_path):
    td = tmp_path / "t"; td.mkdir()
    _write_dem(td / "a.tif", 76.0, 11.0, 1.0, -32768.0)
    e = CD.index_tiles(td)
    dem = CD.read_dem_tile(small_grid("N11E076"), e)
    assert np.isnan(dem).all()


# ----------------------------------------------------------------------------- Sentinel-1
def test_sentinel1_sub_tiles_cover_the_tile_exactly():
    subs = S1.sub_tiles((76.0, 11.0, 77.0, 12.0), 0.5)
    assert len(subs) == 4
    assert min(s[0] for s in subs) == 76.0 and max(s[2] for s in subs) == 77.0
    assert sum((s[2] - s[0]) * (s[3] - s[1]) for s in subs) == pytest.approx(1.0)


def test_sentinel1_refuses_to_run_without_credentials(monkeypatch):
    monkeypatch.setattr(S1.config, "CDSE_CLIENT_ID", None)
    monkeypatch.setattr(S1.config, "CDSE_CLIENT_SECRET", None)
    with pytest.raises(RuntimeError):
        S1.get_sh_config()


def test_sentinel2_links_are_signed_just_in_time_not_when_the_catalogue_is_searched(monkeypatch):
    """Regression: links signed once per tile expired after ~45 min and killed every tile still running (WarpOperationError)."""
    from types import SimpleNamespace

    from ghats_dem.fetchers import sentinel2 as S2

    calls = []
    monkeypatch.setattr(S2.planetary_computer, "sign_url", lambda u: calls.append(u) or u + "?sig=NEW")
    item = SimpleNamespace(assets={"B04": SimpleNamespace(href="https://acct.blob.core.windows.net/c/B04.tif")})
    assert S2._href(item, "B04").endswith("?sig=NEW") and S2._href(item, "B04").endswith("?sig=NEW") and len(calls) == 2   # signed on every read
    import inspect
    assert "sign_inplace" not in inspect.getsource(S2.open_catalog).replace("sign_inplace signed", "")
