"""HAZARD 03 - monthly tables: Chennai lake storage, district rainfall (CHIRPS), NASA POWER weather, and the Chennai rain-vs-storage join.

Output (data/final/hazard/): lake_storage_monthly.csv, lake_total_monthly.csv, district_rain_monthly.csv, power_monthly_points.csv,
chennai_rain_storage_monthly.csv

    uv run python etl/hazard/h03_rain_lake_tables.py
"""
import pandas as pd

from ghats_dem import config
from ghats_dem.external.common import log
from ghats_dem.hazard import districts as D
from ghats_dem.hazard import tables as T


def main() -> None:
    ext, out = config.external_dir, config.DATA_FINAL / "hazard"
    out.mkdir(parents=True, exist_ok=True)
    districts = D.load_districts()
    lake_files = sorted(p for p in ext("water_scarcity").rglob("*.csv"))
    lakes = T.lake_monthly(lake_files)
    lakes.to_csv(out / "lake_storage_monthly.csv", index=False)
    if len(lakes):
        T.lake_total(lakes).to_csv(out / "lake_total_monthly.csv", index=False)
        log.info(f"lakes: {lakes.lake.nunique()} lakes {sorted(lakes.lake.unique())}, {lakes.month.min():%Y-%m} to {lakes.month.max():%Y-%m}, {len(lakes)} rows")
    else:
        log.warning(f"no lake table could be built from {len(lake_files)} csv files (run h00_inspect_inputs.py and send me the output)")
    rain = T.chirps_monthly(sorted(ext("rainfall", "chirps").glob("chirps_*.npz")), districts)
    rain.to_csv(out / "district_rain_monthly.csv", index=False)
    log.info(f"district rain: {len(rain)} rows, {rain.district.nunique() if len(rain) else 0} districts")
    pw = T.power_monthly(sorted(ext("weather", "nasa_power").glob("power_*.csv")))
    pw.to_csv(out / "power_monthly_points.csv", index=False)
    log.info(f"NASA POWER: {len(pw)} point-months")
    j = T.chennai_join(rain, lakes)
    if len(j):
        j.to_csv(out / "chennai_rain_storage_monthly.csv", index=False)
        log.info(f"Chennai join: {len(j)} months")


if __name__ == "__main__":
    main()
