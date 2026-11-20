import numpy as np
import pandas as pd
import pytest

from ghats_dem import config, grid as G
from ghats_dem.processing import features as F
from ghats_dem.processing import merge as M
from ghats_dem.processing.sampling import sample_rows_cols
from tests.conftest import small_grid


def _grid():
    return small_grid("N11E076")


def _dem(g, east_slope=0.1):
    dx, _ = (30.0, 30.0)
    c = np.arange(g.width)[None, :] * dx
    return (500.0 + east_slope * c + np.zeros((g.height, 1))).astype(np.float32)


def test_topographic_features_on_known_plane():
    g = _grid()
    f = F.topographic_features(_dem(g), g)
    sl = f["slope_deg"][g.core_slice()]
    # pixel is ~30.x m not exactly 30, so the slope is close to (not exactly) atan(0.1)
    assert np.nanmedian(sl) == pytest.approx(np.degrees(np.arctan(0.1)), rel=0.08)
    assert np.nanmedian(f["aspect_sin"][g.core_slice()]) == pytest.approx(-1.0, abs=1e-3)   # descends to the west: aspect 270, sin=-1
    assert np.nanmax(np.abs(f["profile_curvature"][g.core_slice()])) < 1e-9                 # plane: no curvature
    assert np.allclose(f["tri"][g.core_slice()], f["tri"][g.core_slice()][0, 0], rtol=1e-3)  # uniform ruggedness on a plane
    assert f["grad_east"].dtype == np.float32


def test_slope_uses_latitude_aware_pixel_size():
    """Same DEM heights at 8N and 22N: the northern tile has narrower pixels, so a larger gradient."""
    g_s, g_n = small_grid("N08E077"), small_grid("N22E080")
    z = _dem(g_s)  # same array for both
    s_south = np.nanmedian(F.topographic_features(z, g_s)["slope_deg"])
    s_north = np.nanmedian(F.topographic_features(z, g_n)["slope_deg"])
    assert s_north > s_south


def test_nodata_does_not_leak_into_slope():
    g = _grid(); z = _dem(g); z[20:30, 20:30] = np.nan
    f = F.topographic_features(z, g)
    assert np.isnan(f["slope_deg"][20:30, 20:30]).all()
    assert np.isfinite(f["slope_deg"][40:50, 40:50]).all()


def test_optical_indices_known_values():
    one = np.full((5, 5), 0.0, np.float32)
    b = {"B02": one + 0.05, "B03": one + 0.10, "B04": one + 0.10, "B08": one + 0.40, "B11": one + 0.20, "B12": one + 0.10}
    o = F.optical_features(b)
    assert o["ndvi"][2, 2] == pytest.approx((0.40 - 0.10) / (0.40 + 0.10))
    assert o["ndwi"][2, 2] == pytest.approx((0.10 - 0.40) / (0.10 + 0.40))
    assert o["ndmi"][2, 2] == pytest.approx((0.40 - 0.20) / (0.40 + 0.20))
    assert o["evi"][2, 2] == pytest.approx(2.5 * 0.30 / (0.40 + 0.6 - 0.375 + 1.0), rel=1e-5)
    b["B04"][0, 0] = np.nan                       # cloud-masked pixel stays NaN, no fake value
    assert np.isnan(F.optical_features(b)["ndvi"][0, 0])


def test_build_tile_features_order_and_two_dem_signal():
    g = _grid(); dem = _dem(g); cop = dem + 3.0
    feats = F.build_tile_features(g, dem, cop=cop)
    names = list(feats)
    assert names[0] == "raw_z" and "cop_minus_carto" in names
    assert np.nanmedian(feats["cop_minus_carto"]) == pytest.approx(3.0, abs=1e-4)
    assert F.feature_group("ndvi") == "optical" and F.feature_group("nonsense") == "other"


def test_sample_rows_cols_matches_direct_indexing(tmp_path):
    g = _grid(); rng = np.random.default_rng(1)
    arrs = {"a": rng.random((g.height, g.width), dtype=np.float32), "b": rng.random((g.height, g.width), dtype=np.float32)}
    p = tmp_path / "f.tif"; G.write_layer(p, g, arrs, core_only=True)
    rows = rng.integers(0, g.core, 500); cols = rng.integers(0, g.core, 500)
    vals, names = sample_rows_cols(p, rows, cols, block_rows=256)
    core_a = arrs["a"][g.core_slice()]; core_b = arrs["b"][g.core_slice()]
    assert names == ["a", "b"]
    assert np.allclose(vals[:, 0], core_a[rows, cols]) and np.allclose(vals[:, 1], core_b[rows, cols])
    out, _ = sample_rows_cols(p, np.array([-5, 10**6]), np.array([0, 0]))
    assert np.isnan(out).all()                      # outside the raster -> NaN, no crash


def test_merge_tile_computes_target_with_plains_sign_convention(tmp_path, monkeypatch):
    g = small_grid("N11E076")
    monkeypatch.setattr(M, "make_tile_grid", lambda tile: g)
    arr = np.full((g.height, g.width), 700.0, np.float32)
    p = tmp_path / "features_N11E076.tif"
    G.write_layer(p, g, {"raw_z": arr, "slope_deg": arr * 0}, core_only=True)
    pts = pd.DataFrame({"longitude": [76.02, 76.01], "latitude": [11.04, 11.01], "elevation_ref": [705.0, 697.0]})
    out = M.merge_tile("N11E076", pts, feature_path=p)
    assert list(out[config.TARGET_COLUMN]) == [5.0, -3.0]           # elevation_ref - raw_z
    assert (out["tile_id"] == "N11E076").all() and out["raw_z"].eq(700.0).all()


def test_datum_modes():
    pts = pd.DataFrame({"elevation_ref": [100.0, 200.0], "geoid": [-50.0, -50.0]})
    assert M.apply_datum(pts, "as_is")["elevation_ref"].tolist() == [100.0, 200.0]
    assert M.apply_datum(pts, "subtract_geoid")["elevation_ref"].tolist() == [150.0, 250.0]
    with pytest.raises(ValueError):
        M.apply_datum(pts.drop(columns="geoid"), "subtract_geoid")
    with pytest.raises(ValueError):
        M.apply_datum(pts, "weird")


def test_assemble_golden_assigns_region_and_drops_missing_dem():
    t = config.TARGET_COLUMN
    a = pd.DataFrame({"longitude": [78.12, 80.0], "latitude": [9.92, 26.0], "raw_z": [10.0, 90.0], t: [1.0, 2.0]})      # Madurai; Gangetic plain
    b = pd.DataFrame({"longitude": [78.5], "latitude": [10.5], "raw_z": [np.nan], t: [np.nan]})                            # inside Tamil Nadu but no DEM value
    g = M.assemble_golden([a, b])
    assert list(g["region"]) == ["tamil_nadu"]                       # point outside Tamil Nadu and NaN-DEM point dropped
