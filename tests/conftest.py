"""Shared test helpers. Tests use SMALL tiles (0.05 deg = 180 px) so they run in seconds; the code is identical."""
import pytest

from ghats_dem.grid import TileGrid
from ghats_dem.geo import parse_tile_id


def small_grid(tile="N11E076", tile_deg=0.05, halo=4):
    lon0, lat0 = parse_tile_id(tile)
    return TileGrid(tile, lon0, lat0, 1 / 3600, tile_deg, halo)


@pytest.fixture
def sgrid():
    return small_grid()
