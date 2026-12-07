# EDA: global height maps

What was added to the EDA page after the extra height maps were merged into the golden dataset.

**New group in the dropdown: "Global height maps (AW3D30, NASADEM, FABDEM)"**
- Real columns: `aw_z`, `nasa_z`, `fab_z` (added by `scripts/fetch_dems_extra.py --merge`). A map that is not in the golden file yet (for example FABDEM) is simply not listed.
- Derived columns, built inside the EDA script only (never written to the golden file): each map minus CartoDEM, each map minus Copernicus, and `dem_spread` (standard deviation of the available height maps at a point).
- Each feature gets the usual box plot, histogram, scatter against the error, contribution bar and group correlation matrix.

**New panel: "Height map accuracy"** (`GET /api/eda/global-dems`, built by `eda/compute_global_dems.py`)
- error = ICESat-2 reference minus map, on the same points for every map.
- Flagged gross outliers are removed (as in the Evaluation page); the same points are used for every map.
- The laser reference and CartoDEM share one height datum; Copernicus, AW3D30 and NASADEM are measured from the geoid and sit about 90 m higher, with a gap that tilts across the state. The median offset and a flat tilt plane (the same term `datum_rk` fits) are removed first, so only the scatter is left.
- Shown: offset, tilt, RMSE with offset only, RMSE with offset and tilt removed, NMAD, LE90, and RMSE by tree cover and by slope. Use `--keep-outliers` to keep the flagged points.

**Rebuild after the golden dataset changes**
```
uv run python eda/run_all.py            # everything (about 1-3 minutes)
uv run python eda/compute_eda_page.py   # only the page data
uv run python eda/compute_global_dems.py
```
Restart the API afterwards so the new files load (or leave it running: they load on the first request).

**Note.** `aw_z`, `nasa_z` and `fab_z` are written into the golden file by the fetch script, not by `etl/07_assemble_golden.py`. If the golden dataset is ever rebuilt from the ETL, run `uv run python scripts/fetch_dems_extra.py --merge` again (the downloaded tiles are cached, so it is quick).
