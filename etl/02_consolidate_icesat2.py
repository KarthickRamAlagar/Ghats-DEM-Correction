"""STAGE 02 - Join the per-granule files, screen the points (filters come from config/pipeline.yaml) and write the audit.

Nothing is deleted from the raw per-granule files, so you can change a threshold and simply re-run this stage.

    uv run python etl/02_consolidate_icesat2.py
"""
from __future__ import annotations

from ghats_dem import config
from ghats_dem.fetchers import icesat2 as I2
from ghats_dem.io_utils import get_logger, write_json
from ghats_dem.processing.quality import apply_point_filters

log = get_logger("02_consolidate", config.LOGS_DIR / "02_consolidate_icesat2.log")


def main() -> None:
    df = I2.consolidate_all_points(config.ICESAT2_POINTS_DIR, config.ICESAT2_ALL_POINTS)
    if df is None:
        raise SystemExit("No points found. Run etl/01_fetch_icesat2.py first.")
    kept, steps = apply_point_filters(df)
    config.ICESAT2_FILTERED_POINTS.parent.mkdir(parents=True, exist_ok=True)
    kept.to_parquet(config.ICESAT2_FILTERED_POINTS, index=False)
    for s in steps:
        log.info(f"  {s['filter']:<22} active={s['active']!s:<5} removed={s['removed']:>10,} remaining={s['remaining']:>10,}")
    log.info(f"{len(df):,} raw points -> {len(kept):,} kept -> {config.ICESAT2_FILTERED_POINTS}")
    write_json(config.DATA_META / "icesat2_filter_report.json",
               {"raw_points": len(df), "kept_points": len(kept), "steps": steps, "filters": config.load_pipeline_cfg()["icesat2"]["filters"]})


if __name__ == "__main__":
    main()
