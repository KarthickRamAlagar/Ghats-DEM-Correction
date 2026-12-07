"""Global height-map features for the EDA page: AW3D30, NASADEM and FABDEM next to CartoDEM and Copernicus.

Real columns in the golden dataset (added by scripts/fetch_dems_extra.py): aw_z, nasa_z, fab_z.
Derived columns (built on the fly for the EDA only, never written to the golden file): each map minus CartoDEM, each map minus Copernicus,
and dem_spread (how much the available height maps disagree at a point).

    from ghats_dem.extra_dem_features import extend, add_derived
    extend(FEATURE_GROUPS, FEATURE_DICTIONARY)       # adds the group "global_dems" (safe to call twice)
    add_derived(df)                                  # adds the derived columns that can be built from what df has
"""
from __future__ import annotations

import numpy as np
import pandas as pd

GROUP_KEY = "global_dems"
GROUP = {
    "label": "Global height maps (AW3D30, NASADEM, FABDEM)",
    "description": "Three more free 30 m height maps and how they differ from CartoDEM and Copernicus. Where the maps disagree, the ground height is less certain. "
                   "CartoDEM is measured from the ellipsoid, so its differences sit about 90 m below the others; the shape of the spread is what matters.",
}

RAW = {   # column -> (full name, meaning)
    "aw_z": ("AW3D30 height", "ALOS World 3D 30 m surface height in metres (JAXA), read at the point. A surface model: it includes treetops and roofs (m, Planetary Computer)"),
    "nasa_z": ("NASADEM height", "NASADEM 30 m height in metres (reprocessed SRTM), read at the point (m, Planetary Computer)"),
    "fab_z": ("FABDEM height", "FABDEM V1-0 30 m height in metres: Copernicus with forest and buildings removed by a model, so closer to bare ground (m, University of Bristol, non-commercial licence)"),
}
DERIVED = {
    "aw_minus_carto": ("AW3D30 minus CartoDEM", "AW3D30 height minus CartoDEM height at the point (m). Mostly the datum gap, plus real height differences"),
    "nasa_minus_carto": ("NASADEM minus CartoDEM", "NASADEM height minus CartoDEM height at the point (m)"),
    "fab_minus_carto": ("FABDEM minus CartoDEM", "FABDEM height minus CartoDEM height at the point (m)"),
    "aw_minus_cop": ("AW3D30 minus Copernicus", "AW3D30 height minus Copernicus height (m): both are surface-style models, so this shows noise and tree effects"),
    "nasa_minus_cop": ("NASADEM minus Copernicus", "NASADEM height minus Copernicus height (m)"),
    "fab_minus_cop": ("FABDEM minus Copernicus", "FABDEM height minus Copernicus height (m): negative where FABDEM removed trees or buildings"),
    "dem_spread": ("Height-map disagreement", "Standard deviation of the available 30 m height maps (Copernicus, AW3D30, NASADEM, FABDEM) at the point (m). High means the maps disagree"),
}
SOURCES = {"aw": "aw_z", "nasa": "nasa_z", "fab": "fab_z"}
SPREAD_COLS = ("cop_z", "aw_z", "nasa_z", "fab_z")


def add_derived(df: pd.DataFrame) -> pd.DataFrame:
    """Adds the derived columns that can be built from the columns df has (in place; returns df)."""
    for s, col in SOURCES.items():
        if col in df.columns:
            if "raw_z" in df.columns:
                df[f"{s}_minus_carto"] = (df[col] - df["raw_z"]).astype("float32")
            if "cop_z" in df.columns:
                df[f"{s}_minus_cop"] = (df[col] - df["cop_z"]).astype("float32")
    have = [c for c in SPREAD_COLS if c in df.columns]
    if len(have) >= 2:
        import warnings
        arr = df[have].to_numpy(dtype="float32")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            sp = np.nanstd(arr, axis=1)
        sp[(~np.isnan(arr)).sum(axis=1) < 2] = np.nan                      # a spread needs at least two maps at the point
        df["dem_spread"] = sp.astype("float32")
    return df


def extend(groups: dict, dictionary: dict) -> None:
    """Registers the group and its features in the shared feature dictionaries (in place, idempotent). The group is placed before 'target'."""
    if GROUP_KEY not in groups:
        tgt = groups.pop("target", None)
        groups[GROUP_KEY] = dict(GROUP)
        if tgt is not None:
            groups["target"] = tgt
    for name, (full, meaning) in {**RAW, **DERIVED}.items():
        dictionary.setdefault(name, {"group": GROUP_KEY, "full_name": full, "meaning": meaning})


def golden_columns(path) -> set[str] | None:
    """Column names of the golden parquet without loading it (None if it cannot be read)."""
    try:
        import pyarrow.parquet as pq
        return set(pq.ParquetFile(path).schema_arrow.names)
    except Exception:
        return None
