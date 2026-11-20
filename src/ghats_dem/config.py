"""Central configuration: paths, credentials (from .env) and the two YAML files.

Import this module instead of reading files or environment variables anywhere else.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

CONFIG_DIR = PROJECT_ROOT / "config"

# The big data folder can live on another drive: set GHATS_DATA_ROOT in .env.
_data_root_env = os.getenv("GHATS_DATA_ROOT", "").strip()
DATA_ROOT = Path(_data_root_env) if _data_root_env else PROJECT_ROOT / "data"

DATA_RAW = DATA_ROOT / "raw"
DATA_INTERIM = DATA_ROOT / "interim"
DATA_FINAL = DATA_ROOT / "final"
DATA_EXTERNAL = DATA_ROOT / "external"
DATA_META = DATA_ROOT / "meta"
LOGS_DIR = PROJECT_ROOT / "logs"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
EDA_PRECOMPUTED = PROJECT_ROOT / "eda" / "precomputed"

# Same credentials as the plains project (one .env, every fetcher reads from here).
EARTHDATA_USERNAME = os.getenv("EARTHDATA_USERNAME")
EARTHDATA_PASSWORD = os.getenv("EARTHDATA_PASSWORD")
CDSE_CLIENT_ID = os.getenv("CDSE_CLIENT_ID")
CDSE_CLIENT_SECRET = os.getenv("CDSE_CLIENT_SECRET")
BHUVAN_USERNAME = os.getenv("BHUVAN_USERNAME")
BHUVAN_PASSWORD = os.getenv("BHUVAN_PASSWORD")
CDSAPI_KEY = os.getenv("CDSAPI_KEY")                 # Copernicus EWDS key for GloFAS (same Copernicus account)
CDSAPI_URL = os.getenv("CDSAPI_URL", "https://ewds.climate.copernicus.eu/api")
DATA_GOV_IN_KEY = os.getenv("DATA_GOV_IN_KEY")       # data.gov.in key for the NIN health facilities
BHOONIDHI_USER_ID = os.getenv("BHOONIDHI_USER_ID")   # free Bhoonidhi (NRSC) login, for the CartoDEM API
BHOONIDHI_PASSWORD = os.getenv("BHOONIDHI_PASSWORD")

TARGET_COLUMN = "elevation_error_signed"  # = elevation_ref - raw_z ; corrected = raw_z + predicted error


@lru_cache(maxsize=1)
def load_regions_cfg() -> dict:
    with open(CONFIG_DIR / "regions.yaml", "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


@lru_cache(maxsize=1)
def load_pipeline_cfg() -> dict:
    with open(CONFIG_DIR / "pipeline.yaml", "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


@lru_cache(maxsize=1)
def load_external_cfg() -> dict:
    with open(CONFIG_DIR / "external.yaml", "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def external_dir(*parts: str) -> Path:
    """data/external/<parts...> (the folder is not created here)."""
    return DATA_EXTERNAL.joinpath(*parts)


def grid_cfg() -> dict:
    return load_regions_cfg()["grid"]


def aligned_dir(tile_id: str) -> Path:
    """Folder holding every aligned 30 m layer of one tile."""
    return DATA_INTERIM / "aligned" / tile_id


def features_path(tile_id: str) -> Path:
    return DATA_INTERIM / "features" / f"features_{tile_id}.tif"


def merged_tile_path(tile_id: str) -> Path:
    return DATA_INTERIM / "merged_by_tile" / f"merged_{tile_id}.parquet"


ICESAT2_POINTS_DIR = DATA_RAW / "icesat2" / "points_by_granule"
ICESAT2_RAW_TMP = DATA_RAW / "icesat2" / "tmp_download"
ICESAT2_ALL_POINTS = DATA_INTERIM / "icesat2_all_points.parquet"
ICESAT2_FILTERED_POINTS = DATA_INTERIM / "icesat2_filtered_points.parquet"
GOLDEN_DATASET = DATA_FINAL / "golden_dataset.parquet"
SPLITS_PATH = DATA_FINAL / "split_manifest.parquet"


if __name__ == "__main__":  # quick self-test: uv run python -m ghats_dem.config
    print("Project root :", PROJECT_ROOT)
    print("Data root    :", DATA_ROOT)
    print("Earthdata set:", bool(EARTHDATA_USERNAME and EARTHDATA_PASSWORD))
    print("CDSE set     :", bool(CDSE_CLIENT_ID and CDSE_CLIENT_SECRET))
    print("Regions      :", list(load_regions_cfg()["regions"]))
