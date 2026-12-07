"""EDA: how close is each height map to the ICESat-2 reference?  Output: eda/precomputed/global_dems.json (served at /api/eda/global-dems).

Every map is compared on the SAME points (rows where all available maps have a value, flagged gross outliers removed), so the numbers are fair. error = reference - map.
The laser reference and CartoDEM share one height datum; the geoid-based maps (Copernicus, AW3D30, NASADEM) sit about 90 m higher, and that gap tilts slowly across the state.
So the median offset and a flat tilt plane are removed before the spread is measured: what is left is the scatter a correction can work with.

    uv run python eda/compute_global_dems.py
    uv run python eda/compute_global_dems.py --golden data/final/golden_sample_10k.parquet
"""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from _common import save
from ghats_dem import config

T = config.TARGET_COLUMN
MAPS = [("raw_z", "CartoDEM (ellipsoidal)"), ("cop_z", "Copernicus GLO-30"), ("aw_z", "AW3D30"), ("nasa_z", "NASADEM"), ("fab_z", "FABDEM")]
TREE_BANDS = [("Open land (under 10% trees)", 0.0, 0.10), ("Mixed (10-50% trees)", 0.10, 0.50), ("Forest (50% trees or more)", 0.50, 1.01)]
SLOPE_BANDS = [("Flat (under 5 deg)", 0.0, 5.0), ("Rolling (5-15 deg)", 5.0, 15.0), ("Steep (15 deg or more)", 15.0, 91.0)]


def stats(e: np.ndarray) -> dict:
    """e = a residual in metres. rmse / nmad / le90 are measured around the median."""
    r = e - np.median(e)
    return {"rmse": round(float(np.sqrt(np.mean(r**2))), 3), "nmad": round(float(1.4826 * np.median(np.abs(r))), 3), "le90": round(float(np.percentile(np.abs(r), 90)), 3)}


def remove_plane(e: np.ndarray, x: np.ndarray, y: np.ndarray):
    """Fit e = a + b*x + c*y (x, y in km) on the central 95% of points and subtract it. Returns (residual, tilt across the area in metres).
    The plane takes out the slowly changing gap between the geoid-based maps and the ellipsoid-based laser reference, the same term datum_rk fits."""
    r = e - np.median(e)
    s = max(1.4826 * float(np.median(np.abs(r))), 1e-6)
    keep = np.abs(r) <= 4 * s
    A = np.c_[np.ones(len(e)), x, y]
    coef, *_ = np.linalg.lstsq(A[keep], e[keep], rcond=None)
    corners = np.array([[1, x.min(), y.min()], [1, x.min(), y.max()], [1, x.max(), y.min()], [1, x.max(), y.max()]]) @ coef
    return e - A @ coef, float(corners.max() - corners.min())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=None)
    ap.add_argument("--keep-outliers", action="store_true", help="keep the flagged gross outliers (the Evaluation page removes them)")
    a = ap.parse_args()
    df = pd.read_parquet(a.golden or config.GOLDEN_DATASET)
    have = [(c, lbl) for c, lbl in MAPS if c in df.columns and df[c].notna().mean() >= 0.5]
    if "raw_z" not in df.columns or T not in df.columns or len(have) < 2:
        raise SystemExit("Need raw_z, the target and at least one more height map in the golden dataset. Run scripts/fetch_dems_extra.py --merge first.")
    ref = (df["raw_z"] + df[T]).to_numpy(dtype="float64")                 # elevation_ref = raw_z + target
    cols = [c for c, _ in have]
    ok = np.isfinite(ref) & df[cols].notna().all(axis=1).to_numpy()
    n_out = 0
    if "is_gross_outlier" in df.columns and not a.keep_outliers:
        out = df["is_gross_outlier"].to_numpy(dtype=bool)
        n_out = int((ok & out).sum())
        ok &= ~out
    lat0 = float(df["latitude"].mean())
    x = df["longitude"].to_numpy(dtype="float64")[ok] * 111.0 * np.cos(np.deg2rad(lat0))
    y = df["latitude"].to_numpy(dtype="float64")[ok] * 111.0
    print(f"{len(df):,} rows; {int(ok.sum()):,} used (every map present{', flagged outliers removed: ' + format(n_out, ',') if n_out else ''}): {', '.join(cols)}")

    rows, resid = [], {}
    for c, lbl in have:
        e = ref[ok] - df.loc[ok, c].to_numpy(dtype="float64")
        rp, tilt = remove_plane(e, x, y)
        resid[c] = rp
        o, p = stats(e), stats(rp)
        rows.append({"key": c, "label": lbl, "coverage_pct": round(100 * float(df[c].notna().mean()), 1), "bias_median": round(float(np.median(e)), 2), "tilt_m": round(tilt, 2),
                     "rmse_offset": o["rmse"], "nmad_offset": o["nmad"], "rmse_plane": p["rmse"], "nmad_plane": p["nmad"], "le90_plane": p["le90"]})
    best = min(rows, key=lambda r: r["rmse_plane"])

    def band(name, col, lo, hi):
        if col not in df.columns:
            return None
        v = df[col].to_numpy(dtype="float64")[ok]
        m = (v >= lo) & (v < hi)
        if m.sum() < 200:
            return {"band": name, "n": int(m.sum()), "maps": {}}
        return {"band": name, "n": int(m.sum()), "maps": {c: {k: val for k, val in stats(resid[c][m]).items() if k in ("rmse", "nmad")} for c, _ in have}}

    def rename(b):
        if b:
            b["maps"] = {k: {"rmse_plane": v["rmse"], "nmad_plane": v["nmad"]} for k, v in b["maps"].items()}
        return b

    out = {"reference": "ICESat-2 ATL08 terrain height (elevation_ref)", "n_common": int(ok.sum()), "n_gross_outliers_removed": n_out,
           "maps": rows, "best_map": best["key"],
           "by_tree_cover": [b for b in (rename(band(n, "wc_tree_frac", lo, hi)) for n, lo, hi in TREE_BANDS) if b],
           "by_slope": [b for b in (rename(band(n, "slope_deg", lo, hi)) for n, lo, hi in SLOPE_BANDS) if b],
           "note": "error = reference minus map, on the same points for every map, flagged gross outliers removed (as in the Evaluation page). "
                   "Two things are removed before the spread is measured: the median offset, and a flat tilt plane (the geoid-based maps differ from the ellipsoid-based laser reference by about 90 m, and that gap changes slowly across the state). "
                   "RMSE, NMAD and LE90 are what remains. Lower is better."}
    save("global_dems.json", out)
    for r in rows:
        print(f"  {r['label']:<26} offset {r['bias_median']:>8.2f} m  tilt {r['tilt_m']:>5.2f} m  RMSE(offset only) {r['rmse_offset']:.3f}  RMSE(offset+tilt removed) {r['rmse_plane']:.3f}  NMAD {r['nmad_plane']:.3f}")
    print("closest:", best["label"])


if __name__ == "__main__":
    main()
