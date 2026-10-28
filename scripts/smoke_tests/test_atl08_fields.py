"""SMOKE TEST 2 - download ONE real ATL08 granule and print what is inside (about 1-2 minutes, ~100 MB).

Why: field names and the vertical datum were not verifiable offline. This prints
  * every dataset path under land_segments of one beam, and which path each wanted column resolved to
  * value ranges of the key fields (is terrain_flg really 0/1? how many photons? how large is h_te_uncertainty?)
  * h_te_best_fit minus dem_h and geoid, to see which datum the heights use
Read the output and, if something looks wrong, edit FIELD_SPECS in src/ghats_dem/fetchers/icesat2.py or config/pipeline.yaml.
"""
import shutil

import h5py
import numpy as np

from ghats_dem import config
from ghats_dem.fetchers import icesat2 as I2


def main() -> None:
    I2.login()
    import earthaccess
    g = earthaccess.search_data(short_name="ATL08", bounding_box=(76.5, 11.0, 77.5, 12.0), temporal=("2023-01-01", "2023-03-31"), count=5)
    tmp = config.ICESAT2_RAW_TMP.parent / "smoke_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    f = earthaccess.download([g[0]], str(tmp))[0]
    print("downloaded", f)
    with h5py.File(f, "r") as h:
        print("file attrs:", {k: (v.decode() if isinstance(v, bytes) else v) for k, v in list(h.attrs.items())[:6]})
        gt = next(k for k in I2.GROUND_TRACKS if f"{k}/land_segments" in h)
        grp = h[f"{gt}/land_segments"]
        print(f"\n--- datasets under {gt}/land_segments ---")
        grp.visititems(lambda n, o: print("  ", n, getattr(o, "shape", ""), getattr(o, "dtype", "")) if isinstance(o, h5py.Dataset) else None)
        print("\n--- resolved columns ---")
        for col, path in I2.resolve_fields(grp).items():
            print(f"  {col:<22} -> {path}")
        print("\nbeam attrs:", {k: v for k, v in h[gt].attrs.items() if "beam" in k or "spot" in k})
    from ghats_dem.regions import build_regions, union_polygon
    df, missing = I2.extract_points_from_atl08(f, union_polygon(build_regions()), g[0]["meta"]["native-id"])
    print(f"\npoints inside the Ghats corridors: {len(df)}   missing fields: {missing or 'none'}")
    if len(df):
        print(df[["elevation_ref", "h_te_uncertainty", "atl08_terrain_slope", "n_te_photons", "h_canopy", "terrain_flg"]].describe().round(2).to_string())
        print("terrain_flg values:", df["terrain_flg"].value_counts(dropna=False).to_dict())
        print("beam_strength     :", df["beam_strength"].value_counts().to_dict())
        d = (df["elevation_ref"] - df["dem_h"]).dropna()
        if len(d):
            print(f"\nh_te_best_fit - dem_h  median {d.median():.1f} m, IQR {d.quantile(.25):.1f}..{d.quantile(.75):.1f}")
            print("  (ATL08's dem_h is the reference DEM it was built on; a median near 0 means same datum, a large value is a datum or terrain issue)")
        if df["geoid"].notna().any():
            print(f"geoid median {df['geoid'].median():.1f} m  (if h_te_best_fit is ellipsoidal, subtract it to get orthometric: datum.mode = subtract_geoid)")
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
