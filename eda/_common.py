"""Shared loading for the EDA scripts. Output JSON goes to eda/precomputed/ (the dashboard and the report read it from there)."""
from __future__ import annotations

import pandas as pd

from ghats_dem import config
from ghats_dem.io_utils import get_logger, write_json
from ghats_dem.processing.features import GROUPS

TARGET = config.TARGET_COLUMN
REGIONS = ["western_ghats", "eastern_ghats"]
LABELS = {"all": None, "western_ghats": "western_ghats", "eastern_ghats": "eastern_ghats"}


def load_golden(drop_outliers: bool = False) -> pd.DataFrame:
    if not config.GOLDEN_DATASET.exists():
        raise SystemExit(f"{config.GOLDEN_DATASET} not found. Run etl/07_assemble_golden.py first.")
    df = pd.read_parquet(config.GOLDEN_DATASET)
    if config.SPLITS_PATH.exists():
        sp = pd.read_parquet(config.SPLITS_PATH)
        for c in ("strip_id", "is_frozen"):
            df[c] = sp[c].to_numpy()
    if drop_outliers and "is_gross_outlier" in df:
        df = df[~df["is_gross_outlier"]]
    return df


def feature_columns(df: pd.DataFrame) -> list[str]:
    """Numeric model inputs actually present (raw_z + every feature group), excluding identifiers and the target."""
    names = [n for g in GROUPS.values() for n in g if n in df.columns]
    extra = [c for c in ("h_canopy",) if c in df.columns]      # ATL08's own canopy height is an along-track measurement, EDA only
    return [n for n in names if df[n].notna().any() and df[n].nunique() > 1] + [c for c in extra if df[c].notna().any()]


def subsets(df: pd.DataFrame):
    yield "all", df
    for r in REGIONS:
        s = df[df["region"] == r]
        if len(s):
            yield r, s


def save(name: str, obj) -> None:
    p = write_json(config.EDA_PRECOMPUTED / name, obj)
    get_logger("eda").info(f"wrote {p}")
