"""EDA 5 - gridded median error (for maps) and the share of missing values per feature."""
from _common import TARGET, feature_columns, load_golden, save, subsets

from ghats_dem import config
from ghats_dem.eda_stats import grid_aggregate, missingness


def main() -> None:
    cfg = config.load_pipeline_cfg()["eda"]
    df = load_golden()
    save("error_map_cells.json", {"cell_deg": cfg["grid_cell_deg"], "cells": grid_aggregate(df, TARGET, cfg["grid_cell_deg"])})
    save("missingness.json", {name: missingness(s, feature_columns(df)) for name, s in subsets(df)})
    sample = df.sample(min(len(df), cfg["scatter_sample"]), random_state=42)
    cols = [c for c in ("longitude", "latitude", "region", "raw_z", "slope_deg", "canopy_h", TARGET) if c in sample]
    save("scatter_sample.json", sample[cols].round(4).to_dict(orient="records"))


if __name__ == "__main__":
    main()
