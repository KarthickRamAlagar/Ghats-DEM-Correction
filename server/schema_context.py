"""Compact schema description for the text-to-SQL prompt, built from the same feature dictionary the EDA page uses."""
from __future__ import annotations

import paths  # noqa: F401  (puts nothing on sys.path; kept so the import order is explicit)
from ghats_dem import config
from ghats_dem.extra_dem_features import DERIVED as _DERIVED, extend as _extend_dems, golden_columns
from ghats_dem.feature_groups import FEATURE_DICTIONARY, FEATURE_GROUPS

_extend_dems(FEATURE_GROUPS, FEATURE_DICTIONARY)

EXTRA = [
    ("latitude, longitude", "point coordinates in degrees (WGS84)"),
    ("elevation_ref", "ICESat-2 ATL08 reference terrain height in metres (what the correction aims at)"),
    ("elevation_error_signed", "the target: elevation_ref minus raw_z in metres. Positive = CartoDEM too low"),
    ("tile_id", "1-degree tile id, e.g. N11E076"),
    ("strip_id", "latitude strip 0-4 used for the spatial split (strip 2 is the frozen test strip)"),
    ("is_gross_outlier", "true for the 7% of points flagged as gross outliers (kept in the file, removed from model scoring)"),
    ("source_year", "year of the satellite data behind the point"),
]


def build_schema_description() -> str:
    lines = ["Table name: golden_dataset (Tamil Nadu, one row per ICESat-2 land segment)", "Columns:"]
    present = golden_columns(config.GOLDEN_DATASET)       # the SQL can only use columns that exist in the file
    for name, info in FEATURE_DICTIONARY.items():
        if name in _DERIVED or (present is not None and info["group"] == "global_dems" and name not in present):
            continue
        lines.append(f"  - {name}: {info['full_name']} - {info['meaning']}")
    for n, m in EXTRA:
        lines.append(f"  - {n}: {m}")
    return "\n".join(lines)
