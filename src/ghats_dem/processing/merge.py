"""Merge: for every ICESat-2 point in a tile, attach the feature values of its pixel and compute the target.

target  elevation_error_signed = elevation_ref - raw_z      (corrected DEM = raw_z + predicted error)
Same sign convention as the plains project, so the maths and the client carry over unchanged.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from ghats_dem import config
from ghats_dem.geo import points_tile_ids
from ghats_dem.grid import make_tile_grid
from ghats_dem.processing.sampling import sample_rows_cols
from ghats_dem.regions import assign_region, build_regions


def apply_datum(points: pd.DataFrame, mode: str) -> pd.DataFrame:
    """Vertical datum handling. 'as_is' = use h_te_best_fit unchanged (what the plains project did)."""
    pts = points.copy()
    pts["datum_mode"] = mode
    if mode == "as_is":
        return pts
    if mode == "subtract_geoid":
        if "geoid" not in pts or pts["geoid"].isna().all():
            raise ValueError("datum.mode=subtract_geoid but the points have no 'geoid' values")
        pts["elevation_ref"] = pts["elevation_ref"] - pts["geoid"]
        return pts
    raise ValueError(f"unknown datum mode: {mode!r}")


def merge_tile(tile: str, points: pd.DataFrame, feature_path: Path | None = None) -> pd.DataFrame:
    """Points of ONE tile + feature values + target. `points` must already be restricted to this tile."""
    grid = make_tile_grid(tile)
    feature_path = feature_path or config.features_path(tile)
    if points.empty:
        return points.assign(tile_id=tile)
    row, col = grid.core_point_pixel(points["longitude"].to_numpy(), points["latitude"].to_numpy())
    vals, names = sample_rows_cols(feature_path, row, col)
    feats = pd.DataFrame(vals, columns=names, index=points.index)
    df = pd.concat([points.reset_index(drop=True), feats.reset_index(drop=True)], axis=1)
    df["tile_id"] = tile
    df["pixel_row"], df["pixel_col"] = row, col
    df[config.TARGET_COLUMN] = df["elevation_ref"] - df["raw_z"]
    return df


def assemble_golden(tile_frames: list[pd.DataFrame]) -> pd.DataFrame:
    """Concatenate tile tables, assign each point to a region and drop points with no DEM value."""
    df = pd.concat([f for f in tile_frames if len(f)], ignore_index=True)
    df["region"] = assign_region(df["longitude"].to_numpy(), df["latitude"].to_numpy(), build_regions())
    n0 = len(df)
    df = df[np.isfinite(df["raw_z"]) & np.isfinite(df[config.TARGET_COLUMN]) & (df["region"] != "")].reset_index(drop=True)
    df.attrs["dropped_no_dem_or_outside"] = n0 - len(df)
    return df


def points_for_tile(points: pd.DataFrame, tile: str) -> pd.DataFrame:
    ids = points_tile_ids(points["longitude"].to_numpy(), points["latitude"].to_numpy())
    return points[ids == tile]
