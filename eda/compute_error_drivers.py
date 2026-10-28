"""EDA 2 - what the error depends on: slope, aspect, canopy, elevation, ATL08 uncertainty, land cover. Drives the choice of physics model."""
import numpy as np

from _common import TARGET, load_golden, save, subsets

from ghats_dem.eda_stats import binned_error, target_summary

BINS = {
    "slope_deg": [0, 2, 5, 10, 15, 20, 30, 45, 90],
    "raw_z": [-100, 100, 300, 600, 900, 1200, 1500, 2000, 3200],
    "canopy_h": [0, 2, 5, 10, 15, 20, 30, 60],
    "h_canopy": [0, 2, 5, 10, 15, 20, 30, 60],
    "h_te_uncertainty": [0, 1, 2, 5, 10, 20],
    "ndvi": [-1, 0.2, 0.4, 0.6, 0.8, 1.0],
    "cop_minus_carto": [-100, -20, -10, -5, -2, 2, 5, 10, 20, 100],
    "tri": [0, 1, 3, 6, 10, 20, 50, 500],
}


def main() -> None:
    df = load_golden()
    out = {}
    for name, s in subsets(df):
        res = {c: binned_error(s, c, e, TARGET) for c, e in BINS.items() if c in s and s[c].notna().sum() > 50}
        if "aspect_sin" in s and "aspect_cos" in s:
            asp = (np.degrees(np.arctan2(s["aspect_sin"], s["aspect_cos"])) % 360)
            sec = np.floor(((asp + 22.5) % 360) / 45).astype("Int64")
            res["aspect_octant"] = {int(k): target_summary(g[TARGET]) for k, g in s.groupby(sec.to_numpy()) if len(g) > 30}
        if "wc_class" in s:
            res["landcover_class"] = {int(k): target_summary(g[TARGET]) for k, g in s.groupby("wc_class") if len(g) > 30}
        out[name] = res
    save("error_drivers.json", out)


if __name__ == "__main__":
    main()
