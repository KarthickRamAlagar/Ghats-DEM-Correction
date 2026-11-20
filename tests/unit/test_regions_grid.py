from pathlib import Path

import numpy as np
import pytest
import rasterio

from ghats_dem import grid as G
from ghats_dem import regions as R
from tests.conftest import small_grid



def test_study_region_is_tamil_nadu_only():
    regs = R.build_regions()
    assert list(regs) == ["tamil_nadu"]
    tiles = R.all_tiles(regs)
    assert 18 <= len(tiles) <= 24                                  # measured: 20 one-degree tiles
    w, s, e, n = regs["tamil_nadu"].bounds
    assert 76.0 < w < 76.4 and 79.9 < e < 80.6 and 7.9 < s < 8.2 and 13.4 < n < 13.8


def test_tamil_nadu_inside_and_outside_points():
    regs = R.build_regions()
    ok = R.assign_region([78.12, 80.27, 76.73, 77.55], [9.92, 13.08, 11.41, 8.18], regs)     # Madurai, Chennai, Nilgiris, near Kanyakumari
    assert list(ok) == ["tamil_nadu"] * 4
    out = R.assign_region([77.6, 75.0, 80.0, 85.0], [12.97, 12.0, 9.0, 20.0], regs)          # Bengaluru, Karnataka coast, sea off Rameswaram, Odisha
    assert list(out) == [""] * 4


def test_boundary_name_match_ignores_accents_and_missing_file_falls_back(tmp_path, caplog):
    assert R._plain("Tamil Nādu") == R._plain("tamil nadu")
    cfg = {"regions": {"x": {"buffer_deg": 0.0, "strips": 5, "boundary": {"geojson": str(tmp_path / "none.geojson"), "property": "shapeName",
           "value": "Tamil Nadu", "fallback_box": [76.0, 8.0, 80.0, 13.0]}}}}
    R._boundary_polygon.cache_clear()
    regs = R.build_regions(cfg)
    assert regs["x"].bounds == (76.0, 8.0, 80.0, 13.0)


CORRIDORS = {"regions": {
    "west": {"buffer_deg": 0.3, "strips": 5, "centerlines": [{"points": [[76.0, 9.0], [76.5, 11.0]]}]},
    "east": {"buffer_deg": 0.3, "strips": 5, "centerlines": [{"points": [[77.0, 9.0], [76.6, 11.0]]}]}}}      # generic corridor mode, two small test lines


def test_corridor_mode_tiles_and_overlap_go_to_nearer_line():
    regs = R.build_regions(CORRIDORS)
    by = R.tiles_by_region(regs)
    union = R.all_tiles(regs)
    assert len(union) == len(set(union)) < len(by["west"]) + len(by["east"])          # shared tiles counted once
    assert R.assign_region([76.0], [9.0], regs)[0] == "west" and R.assign_region([77.0], [9.0], regs)[0] == "east"
    assert R.assign_region([70.0], [20.0], regs)[0] == ""


def test_tile_grid_geometry_and_alignment():
    g = G.make_tile_grid("N11E076")
    assert g.core == 3600 and g.width == 3600 + 2 * g.halo
    t = g.transform
    assert t.a == pytest.approx(1 / 3600) and t.e == pytest.approx(-1 / 3600)
    # neighbouring tile shares the same lattice: pixel edges differ by an exact whole number of pixels
    g2 = G.make_tile_grid("N11E077")
    assert (g2.west - g.west) / g.pixel_deg == pytest.approx(3600.0)
    assert g.core_bounds == (76.0, 11.0, 77.0, 12.0)


def test_core_point_pixel_and_clipping():
    g = G.make_tile_grid("N11E076")
    r, c = g.core_point_pixel([76.0 + 0.5 / 3600, 76.9999999], [12.0 - 0.5 / 3600, 11.0])
    assert (r[0], c[0]) == (0, 0)
    assert (r[1], c[1]) == (3599, 3599)          # clipped inside
    r2, c2 = g.point_pixel([76.0], [12.0])
    assert (r2[0], c2[0]) == (g.halo, g.halo)


def test_write_read_layer_roundtrip_core_only(tmp_path):
    g = small_grid("N11E076")
    a = np.random.default_rng(0).random((g.height, g.width), dtype=np.float32)
    p = tmp_path / "x.tif"
    G.write_layer(p, g, {"a": a, "b": a * 2}, core_only=True)
    data, names = G.read_layer(p)
    assert names == ["a", "b"] and data.shape == (2, g.core, g.core)
    assert np.allclose(data[0], a[g.core_slice()])
    with rasterio.open(p) as s:
        assert s.transform == g.core_transform and str(s.crs) == "EPSG:4326"


def test_warp_to_grid_shifts_values_correctly(tmp_path):
    g = small_grid("N11E076", halo=2)
    # a coarse raster (2x pixel size) holding the longitude of its own pixel centres
    pix = 2 / 3600
    n = 90 + 4
    from rasterio.transform import Affine
    tr = Affine(pix, 0, g.west, 0, -pix, g.north)
    lon_centres = g.west + (np.arange(n) + 0.5) * pix
    src = np.tile(lon_centres.astype(np.float32), (n, 1))
    out = G.warp_to_grid(src, g, src_transform=tr, src_crs="EPSG:4326", resampling=rasterio.warp.Resampling.bilinear)
    centre = g.west + (g.width // 2 + 0.5) * g.pixel_deg
    assert out[g.height // 2, g.width // 2] == pytest.approx(centre, abs=2 / 3600)


def test_first_valid_merge():
    a = np.array([[np.nan, 1.0], [np.nan, np.nan]]); b = np.array([[5.0, 9.0], [np.nan, 7.0]])
    assert np.array_equal(G.first_valid([a, b]), np.array([[5.0, 1.0], [np.nan, 7.0]]), equal_nan=True)
