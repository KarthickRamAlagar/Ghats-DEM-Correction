"""Project paths for the server modules, independent of where the server folder lives. GHATS_ROOT overrides."""
from __future__ import annotations

import os
from pathlib import Path


def _find_root() -> Path:
    if os.environ.get("GHATS_ROOT"):
        return Path(os.environ["GHATS_ROOT"])
    for p in [Path(__file__).resolve(), *Path(__file__).resolve().parents]:
        if (p / "pyproject.toml").exists() and (p / "src" / "ghats_dem").exists():
            return p
    return Path(__file__).resolve().parents[2]


ROOT = _find_root()
DATA = ROOT / "data"
DATA_FINAL = Path(os.environ.get("GHATS_DATA_FINAL", DATA / "final"))
DATA_RAW = DATA / "raw"
DATA_INTERIM = DATA / "interim"
DATA_EXTERNAL = DATA / "external"
EDA_PRECOMPUTED = ROOT / "eda" / "precomputed"
GOLDEN = DATA_FINAL / "golden_dataset.parquet"
