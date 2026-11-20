from importlib import import_module
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parents[2] / "etl" / "external"))
power = import_module("23_fetch_nasa_power")


def test_grid_points_cover_box():
    pts = power.grid_points((76.0, 8.0, 80.0, 12.0), 1.0)
    assert len(pts) == 16 and (8.5, 76.5) in pts and (11.5, 79.5) in pts


def test_grid_points_polygon_filter():
    from shapely.geometry import box
    pts = power.grid_points((70.0, 8.0, 90.0, 12.0), 1.0, box(76, 8, 80, 12))
    assert all(75 <= lon <= 81 for _, lon in pts) and len(pts) >= 16
