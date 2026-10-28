"""SMOKE TEST 3 - Planetary Computer (no login): Copernicus DEM, Sentinel-2 L2A, WorldCover for ONE small window (about 1 minute)."""
import numpy as np

from ghats_dem.fetchers import copernicus_dem as COP
from ghats_dem.fetchers import sentinel2 as S2
from ghats_dem.fetchers import worldcover as WC
from ghats_dem.grid import make_tile_grid
import dataclasses


def main() -> None:
    full = make_tile_grid("N11E076")
    g = dataclasses.replace(full, tile_deg=0.05, halo=4)         # a 0.05 degree window keeps the test small and fast
    cop = COP.read_cop_tile(g)
    print("Copernicus DEM   :", None if cop is None else f"median {np.nanmedian(cop):.0f} m, valid {np.isfinite(cop).mean():.0%}")
    wc = WC.read_worldcover_tile(g)
    print("WorldCover       :", None if wc is None else {k: f"{np.nanmean(v):.2f}" for k, v in wc.items() if k != 'wc_class'})
    items = S2.search_scenes(g)
    print(f"Sentinel-2 scenes: {len(items)} selected (clouds <30%, Dec-Mar, lowest cloud first)")
    ok = cop is not None and wc is not None and items
    if items:
        one = S2.read_band(items[0], "B04", g)
        print(f"B04 reflectance  : median {np.nanmedian(one):.3f} (expect 0.03-0.3)")
    print("PASS" if ok else "FAIL")


if __name__ == "__main__":
    main()
