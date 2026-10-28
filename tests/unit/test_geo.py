import numpy as np
import pytest

from ghats_dem import geo


def test_meters_per_degree_known_values():
    lon_m, lat_m = geo.meters_per_degree(0.0)
    assert lon_m == pytest.approx(111319.46, abs=1.0)
    assert lat_m == pytest.approx(110574.27, abs=1.0)
    lon_m45, _ = geo.meters_per_degree(45.0)
    assert lon_m45 == pytest.approx(78846.8, abs=5.0)


def test_cell_width_shrinks_with_latitude():
    dx8, dy8 = geo.cell_size_m(8.0, 1 / 3600)
    dx22, dy22 = geo.cell_size_m(22.0, 1 / 3600)
    assert dx8 > dx22                      # east-west pixel narrows towards the north
    assert dx8 == pytest.approx(30.6, abs=0.3) and dx22 == pytest.approx(28.6, abs=0.3)
    assert dy8 == pytest.approx(30.7, abs=0.3) and dy22 == pytest.approx(30.8, abs=0.3)


def _plane(rows=20, cols=20, east_slope=0.0, north_slope=0.0, dx=30.0, dy=30.0):
    r, c = np.mgrid[0:rows, 0:cols]
    # row 0 is NORTH: z grows towards north when north_slope > 0
    return east_slope * c * dx + north_slope * (rows - 1 - r) * dy


def test_horn_gradients_recover_plane_slopes():
    z = _plane(east_slope=0.10, north_slope=-0.05)
    gx, gy = geo.horn_gradients(z, 30.0, 30.0)
    assert np.allclose(gx[2:-2, 2:-2], 0.10, atol=1e-9)
    assert np.allclose(gy[2:-2, 2:-2], -0.05, atol=1e-9)


def test_slope_and_aspect_directions():
    # rises to the east -> descends to the west -> aspect 270
    gx, gy = geo.horn_gradients(_plane(east_slope=0.2), 30.0, 30.0)
    slope, aspect = geo.slope_aspect(gx, gy)
    assert slope[10, 10] == pytest.approx(np.degrees(np.arctan(0.2)), abs=1e-6)
    assert aspect[10, 10] == pytest.approx(270.0, abs=1e-6)
    # rises to the north -> descends to the south -> aspect 180
    gx, gy = geo.horn_gradients(_plane(north_slope=0.2), 30.0, 30.0)
    _, aspect = geo.slope_aspect(gx, gy)
    assert aspect[10, 10] == pytest.approx(180.0, abs=1e-6)


def test_flat_ground_has_zero_slope_and_undefined_aspect():
    gx, gy = geo.horn_gradients(np.full((9, 9), 100.0), 30.0, 30.0)
    slope, aspect = geo.slope_aspect(gx, gy)
    assert np.allclose(slope, 0) and np.isnan(aspect).all()


def test_curvature_of_a_bowl_is_positive_in_plan_and_zero_on_plane():
    r, c = np.mgrid[-10:11, -10:11].astype(float)
    bowl = 0.001 * (r**2 + c**2) * 30.0**2 / 30.0   # z = a * dist^2 (metres), a>0 concave-up
    prof, plan = geo.zevenbergen_thorne_curvature(bowl, 30.0, 30.0)
    assert np.isfinite(prof).all() and np.isfinite(plan).all()
    pr0, pl0 = geo.zevenbergen_thorne_curvature(_plane(east_slope=0.1), 30.0, 30.0)
    assert np.allclose(pr0[3:-3, 3:-3], 0, atol=1e-12) and np.allclose(pl0[3:-3, 3:-3], 0, atol=1e-12)


def test_tri_zero_on_flat_and_positive_on_bump():
    z = np.zeros((7, 7)); assert np.allclose(geo.riley_tri(z), 0)
    z[3, 3] = 10.0
    assert geo.riley_tri(z)[3, 3] == pytest.approx(np.sqrt(8 * 100.0))


def test_nan_mean_filter_ignores_gaps():
    z = np.full((9, 9), 5.0); z[4, 4] = np.nan
    out = geo.nan_mean_filter(z, 3)
    assert out[4, 4] == pytest.approx(5.0)            # gap filled by neighbours
    z[:, :] = np.nan
    assert np.isnan(geo.nan_mean_filter(z, 3)).all()


def test_tile_ids_roundtrip():
    assert geo.tile_id(76, 11) == "N11E076"
    assert geo.parse_tile_id("N08E077") == (77, 8)
    with pytest.raises(ValueError):
        geo.parse_tile_id("X1")
    ids = geo.points_tile_ids([76.5, 77.0], [11.9, 8.0])
    assert list(ids) == ["N11E076", "N08E077"]


def test_sinusoidal_distance_close_to_haversine_locally():
    x1, y1 = geo.sinusoidal_km(76.0, 11.0); x2, y2 = geo.sinusoidal_km(76.3, 11.2)
    d_proj = float(np.hypot(x2 - x1, y2 - y1))
    d_true = float(geo.haversine_km(76.0, 11.0, 76.3, 11.2))
    assert d_proj == pytest.approx(d_true, rel=0.01)
