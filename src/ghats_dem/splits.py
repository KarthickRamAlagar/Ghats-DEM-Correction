"""Spatial splits: strips, blocks, buffers and the frozen test strip.

Why spatial: neighbouring points are almost copies of each other, so a random split lets a test point sit
next to a training point and makes every method look better than it is (the plains project found exactly
this with interpolation). Roberts et al. (2017): blocks should be larger than the range of spatial
autocorrelation in the residuals, with a buffer about that size.

Design
------
* STRIPS   each region is cut into n latitude strips of equal width. A strip is one CV fold. Latitude is the
           natural axis because both ranges run roughly north-south, so every strip crosses the coast-to-plateau
           rainfall and forest gradient.
* BLOCKS   a grid of block_km x block_km squares in an equal-area projection (km). Used for reporting and
           for the variogram-based choice of block size.
* BUFFER   every training point closer than buffer_km to any test point is dropped from training.
* FROZEN   one strip per region is never used to fit, tune, select features or choose a method. It is scored once.
           The rule is declared in config/pipeline.yaml BEFORE any score exists.
* CROSS-REGION  train on one region, test on the other (does the correction transfer?).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from ghats_dem import config
from ghats_dem.geo import sinusoidal_km
from ghats_dem.regions import Region, build_regions


def lat_strip_ids(lat, lat_min: float, lat_max: float, n_strips: int) -> np.ndarray:
    """0..n-1 from south to north, equal-width in latitude; points exactly on the top edge go to the last strip."""
    frac = (np.asarray(lat, dtype=float) - lat_min) / (lat_max - lat_min)
    return np.clip(np.floor(frac * n_strips).astype(int), 0, n_strips - 1)


def block_ids(lon, lat, block_km: float, lon0: float = 80.0) -> tuple[np.ndarray, np.ndarray]:
    x, y = sinusoidal_km(lon, lat, lon0)
    return np.floor(x / block_km).astype(int), np.floor(y / block_km).astype(int)


def choose_frozen_strip(strip: np.ndarray, slope: np.ndarray, rule: str = "median_slope_closest") -> int:
    """Pre-declared rule: the strip whose median slope is closest to the region's overall median slope."""
    if rule != "median_slope_closest":
        raise ValueError(f"unknown frozen_rule: {rule}")
    s = pd.Series(slope)
    overall = s.median()
    meds = s.groupby(strip).median()
    gap = (meds - overall).abs()
    return int(gap.sort_values(kind="stable").index[0])  # stable sort: ties go to the lower strip number


def make_splits(df: pd.DataFrame, regions: dict[str, Region] | None = None, cfg: dict | None = None) -> pd.DataFrame:
    """One row per point (same index as df): region, strip, block, is_frozen. Needs columns region, latitude, longitude, slope_deg."""
    regions = regions or build_regions()
    cfg = cfg or config.load_pipeline_cfg()["splits"]
    out = pd.DataFrame(index=df.index)
    out["region"] = df["region"].to_numpy()
    out["strip_id"] = -1
    out["is_frozen"] = False
    out["frozen_strip_of_region"] = -1
    bx, by = block_ids(df["longitude"].to_numpy(), df["latitude"].to_numpy(), float(cfg["block_km"]))
    out["block_x"], out["block_y"] = bx, by
    for key, reg in regions.items():
        m = (df["region"] == key).to_numpy()
        if not m.any():
            continue
        lat0, lat1 = reg.lat_range
        sid = lat_strip_ids(df.loc[m, "latitude"].to_numpy(), lat0, lat1, int(cfg["n_strips"]))
        out.loc[m, "strip_id"] = sid
        slope = df.loc[m, "slope_deg"].to_numpy() if "slope_deg" in df else np.zeros(m.sum())
        frozen = choose_frozen_strip(sid, slope, cfg["frozen_rule"])
        out.loc[m, "frozen_strip_of_region"] = frozen
        out.loc[m, "is_frozen"] = sid == frozen
    return out


def buffer_exclusion(train_xy_km: np.ndarray, test_xy_km: np.ndarray, buffer_km: float) -> np.ndarray:
    """True for training points that lie within buffer_km of ANY test point (they must be removed from training)."""
    if len(test_xy_km) == 0 or len(train_xy_km) == 0:
        return np.zeros(len(train_xy_km), dtype=bool)
    d, _ = cKDTree(test_xy_km).query(train_xy_km, k=1, distance_upper_bound=buffer_km)
    return np.isfinite(d)


def cv_masks(df: pd.DataFrame, split: pd.DataFrame, region: str, test_strip: int, buffer_km: float) -> tuple[np.ndarray, np.ndarray]:
    """Train/test masks for one spatial-CV fold INSIDE one region. The frozen strip never enters training or testing here."""
    inreg = (split["region"] == region).to_numpy()
    frozen = split["is_frozen"].to_numpy()
    sid = split["strip_id"].to_numpy()
    test = inreg & ~frozen & (sid == test_strip)
    train = inreg & ~frozen & (sid != test_strip)
    x, y = sinusoidal_km(df["longitude"].to_numpy(), df["latitude"].to_numpy())
    xy = np.column_stack([x, y])
    ti = np.where(train)[0]
    excl = buffer_exclusion(xy[ti], xy[test], buffer_km)
    train[ti[excl]] = False
    return train, test


def frozen_masks(df: pd.DataFrame, split: pd.DataFrame, region: str, buffer_km: float) -> tuple[np.ndarray, np.ndarray]:
    """Final exam: train on everything in the region outside the frozen strip and its buffer; test on the frozen strip."""
    inreg = (split["region"] == region).to_numpy()
    test = inreg & split["is_frozen"].to_numpy()
    train = inreg & ~test
    x, y = sinusoidal_km(df["longitude"].to_numpy(), df["latitude"].to_numpy())
    xy = np.column_stack([x, y])
    ti = np.where(train)[0]
    excl = buffer_exclusion(xy[ti], xy[test], buffer_km)
    train[ti[excl]] = False
    return train, test


def cross_region_masks(split: pd.DataFrame, train_region: str, test_region: str) -> tuple[np.ndarray, np.ndarray]:
    """Train on one range, test on the other (frozen strips excluded from both sides)."""
    ok = ~split["is_frozen"].to_numpy()
    return (split["region"] == train_region).to_numpy() & ok, (split["region"] == test_region).to_numpy() & ok
