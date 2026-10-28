import numpy as np
import pytest
import rasterio

from ghats_dem import grid as G
from ghats_dem import regions as R
from tests.conftest import small_grid


def test_tile_counts_and_union():
    regs = R.build_regions()
    by = R.tiles_by_region(regs)
    assert 35 <= len(by["western_ghats"]) <= 45
    assert 45 <= len(by["eastern_ghats"]) <= 58
    union = R.all_tiles(regs)
    assert len(union) == len(set(union)) < len(by["western_ghats"]) + len(by["eastern_ghats"])  # shared tiles counted once


def test_end_points_are_inside_the_right_corridor():
    regs = R.build_regions()
    # Kanyakumari tip is Western Ghats; Similipal is Eastern Ghats; mid-Karnataka coast far from both is outside
    assert R.assign_region([77.5], [8.15], regs)[0] == "western_ghats"
    assert R.assign_region([86.3], [21.7], regs)[0] == "eastern_ghats"
    assert R.assign_region([80.0], [26.0], regs)[0] == ""       # Gangetic plains: not Ghats
    assert R.assign_region([66.0], [15.0], regs)[0] == ""


def test_overlap_goes_to_nearer_crest_line():
    regs = R.build_regions()
    near_wg = R.assign_region([76.73], [11.45], regs)[0]          # on the Nilgiri crest
    assert near_wg in ("western_ghats", "eastern_ghats")
    # a point sitting exactly on the Western crest must be Western even if inside the Eastern buffer
    assert R.assign_region([76.73], [11.40], regs)[0] == "western_ghats"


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
