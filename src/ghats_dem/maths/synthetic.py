"""Synthetic golden dataset with KNOWN truth, for tests and for dry-running the pipeline before real data exists.

error = dx*gx + dy*gy + dz - f*canopy_h + 0.6*(ndvi-0.5)*4 + smooth spatial field (wavelength ~ 40 km) + noise(sd = a + b*tan_slope)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ghats_dem.splits import make_splits

TRUTH = {"dx_m": 2.0, "dy_m": -1.2, "dz_m": 1.5, "canopy_f": 0.4, "noise_a": 0.8, "noise_b": 2.5, "ndvi_coef": 2.4}


def make_golden(n: int = 20000, seed: int = 0, field_amp: float = 1.2, ndvi_coef: float = TRUTH["ndvi_coef"], lat=(8.0, 13.5), lon=(76.2, 80.3)) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    # tracks: points along short north-south lines, like ICESat-2
    n_tr = max(n // 60, 10)
    lon0, lat0 = rng.uniform(*lon, n_tr), rng.uniform(*lat, n_tr)
    per = n // n_tr + 1
    lons = np.repeat(lon0, per) + rng.normal(0, 0.0002, n_tr * per)
    lats = np.repeat(lat0, per) + np.tile(np.arange(per) * 0.0009, n_tr)
    ok = (lats < lat[1]) & (lats > lat[0])
    lons, lats = lons[ok][:n], lats[ok][:n]
    m = len(lons)
    tan_s = np.abs(rng.gamma(1.3, 0.12, m))
    slope = np.degrees(np.arctan(tan_s))
    ang = rng.uniform(0, 2 * np.pi, m)
    gx, gy = tan_s * np.cos(ang), tan_s * np.sin(ang)
    canopy = np.clip(rng.gamma(2.0, 5.0, m) * (rng.random(m) < 0.5), 0, 40)
    ndvi = np.clip(0.3 + 0.012 * canopy + rng.normal(0, 0.1, m), -0.1, 0.95)
    relief = 3 + 40 * tan_s + rng.gamma(2, 2, m)
    kx, ky = rng.uniform(0.1, 0.2, 4), rng.uniform(0.1, 0.2, 4)
    ph = rng.uniform(0, 2 * np.pi, 4)
    xk, yk = (lons - 78.0) * 111.0, (lats - 11.0) * 111.0
    field = field_amp * sum(np.sin(kx[i] * xk + ky[i] * yk + ph[i]) for i in range(4)) / 2.0
    sd = TRUTH["noise_a"] + TRUTH["noise_b"] * tan_s
    err = (TRUTH["dx_m"] * gx + TRUTH["dy_m"] * gy + TRUTH["dz_m"] - TRUTH["canopy_f"] * canopy + ndvi_coef * (ndvi - 0.5) + field + rng.normal(0, 1, m) * sd)
    raw = np.clip(50 + 700 / (1 + np.exp((lons - 77.6) / 0.25)) + rng.normal(0, 30, m), 0, None)       # hills in the west, plains in the east
    df = pd.DataFrame({"latitude": lats, "longitude": lons, "region": "tamil_nadu", "raw_z": raw, "grad_east": gx, "grad_north": gy, "slope_deg": slope, "tan_slope": tan_s,
                       "relief_5x5": relief, "tri": relief * 0.5, "ndvi": ndvi, "canopy_h": canopy,
                       "wc_tree_frac": np.clip(canopy / 30, 0, 1), "wc_crop_frac": rng.random(m) * 0.5, "band_B04": rng.random(m) * 0.2, "band_B08": rng.random(m) * 0.5,
                       "noise_a": rng.normal(size=m), "noise_b": rng.normal(size=m)})
    df["noise_c"] = df["band_B04"] * 2 + rng.normal(0, 1e-3, m)           # near-collinear column on purpose
    df["elevation_error_signed"] = err
    df["elevation_ref"] = df["raw_z"] + err
    df["_true_field"] = field
    # these three are in the golden file but are NOT allowed as inputs (ICESat-2 derived): the engine must ignore them
    df["h_canopy"] = canopy + rng.normal(0, 1, m)
    df["h_te_uncertainty"] = sd
    df["n_te_photons"] = rng.integers(10, 200, m)
    sp = make_splits(df)
    return df, sp
