"""STAGE 07 - Join all tiles into the golden dataset, assign regions, build the splits, run the audit.

Outputs: data/final/golden_dataset.parquet, data/final/split_manifest.parquet, data/meta/golden_audit.json,
         data/meta/datum_check.csv.   Stop and read the audit before modelling anything.

    uv run python etl/07_assemble_golden.py
"""
from __future__ import annotations

import pandas as pd

from ghats_dem import config
from ghats_dem.io_utils import get_logger, write_json
from ghats_dem.processing.merge import assemble_golden
from ghats_dem.processing.quality import audit_dataset, datum_check_by_tile, flag_gross_outliers
from ghats_dem.splits import make_splits

log = get_logger("07_golden", config.LOGS_DIR / "07_assemble_golden.log")


def main() -> None:
    files = sorted((config.DATA_INTERIM / "merged_by_tile").glob("merged_*.parquet"))
    if not files:
        raise SystemExit("No merged tiles. Run etl/06_merge_tiles.py first.")
    df = assemble_golden([pd.read_parquet(f) for f in files])
    log.info(f"{len(df):,} rows from {len(files)} tiles ({df.attrs.get('dropped_no_dem_or_outside', 0):,} dropped: no DEM / outside Tamil Nadu)")

    df["is_gross_outlier"] = flag_gross_outliers(df)           # flagged, never deleted
    sp = make_splits(df)
    config.GOLDEN_DATASET.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(config.GOLDEN_DATASET, index=False)
    sp.to_parquet(config.SPLITS_PATH, index=False)

    chk = datum_check_by_tile(df, config.load_pipeline_cfg()["datum"]["max_tile_median_abs_m"])
    config.DATA_META.mkdir(parents=True, exist_ok=True)
    chk.to_csv(config.DATA_META / "datum_check.csv", index=False)
    audit = audit_dataset(df)
    audit["splits"] = {"frozen_strip": {r: int(g["frozen_strip_of_region"].iloc[0]) for r, g in sp.groupby("region")},
                       "points_by_region_strip": {f"{r}|{s}": int(n) for (r, s), n in sp.groupby(["region", "strip_id"]).size().items()}}
    write_json(config.DATA_META / "golden_audit.json", audit)
    log.info(f"target RMSE-like spread: {audit['target']}")
    if chk["suspect_datum"].any():
        log.warning(f"DATUM SUSPECT in {int(chk['suspect_datum'].sum())} tiles (median |error| > limit): see data/meta/datum_check.csv. "
                    "Set datum.mode: subtract_geoid in config/pipeline.yaml and re-run stages 06-07.")
    log.info(f"saved {config.GOLDEN_DATASET} and {config.SPLITS_PATH}")


if __name__ == "__main__":
    main()
