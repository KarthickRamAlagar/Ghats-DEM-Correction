"""HAZARD 05 - CHIRPS rainfall features per flood box and year, for the rain what-if.

Reads  data/external/rainfall/chirps/chirps_<year>.npz   (dates, rain_mm [days, rows, cols], bbox_wsen, pixel_deg), one file per year.
Writes data/final/hazard/rain_box_year.csv  (box, year, days, season_sum_mm, max10_mm, oct_dec_mm)
  season_sum_mm = rain over all days in the file (about June to December)
  max10_mm      = wettest 10 consecutive days
  oct_dec_mm    = October to December total (the north-east monsoon, when Tamil Nadu floods most)
Box value = mean of the CHIRPS cells inside the flood box. Rows are read as north at the top (the usual raster order); --south-up flips that.
Years with fewer than 180 days are listed and left out. Nothing is guessed.

    uv run python etl/hazard/h05_rain_features.py
"""
import argparse

import numpy as np
import pandas as pd

from ghats_dem import config
from ghats_dem.external.common import log


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--south-up", action="store_true")
    ap.add_argument("--min-days", type=int, default=180)
    a = ap.parse_args()
    boxes = config.load_external_cfg()["gfm"]["focus_boxes"]
    files = sorted(config.external_dir("rainfall", "chirps").glob("chirps_*.npz"))
    if not files:
        raise SystemExit("no chirps_<year>.npz under data/external/rainfall/chirps")
    rows = []
    for f in files:
        z = np.load(f)
        dates = pd.to_datetime(z["dates"])
        rain = z["rain_mm"].astype("float32")
        rain[rain < 0] = np.nan                     # CHIRPS no-data is negative
        w, s, e, n = [float(v) for v in z["bbox_wsen"]]
        px = float(z["pixel_deg"])
        year = int(f.stem.split("_")[1])
        if len(dates) < a.min_days:
            log.warning(f"{year}: only {len(dates)} days, left out")
            continue
        T, H, W = rain.shape
        for name, (bw, bs, be, bn) in boxes.items():
            c0, c1 = int(np.floor((bw - w) / px)), int(np.ceil((be - w) / px))
            if a.south_up:
                r0, r1 = int(np.floor((bs - s) / px)), int(np.ceil((bn - s) / px))
            else:
                r0, r1 = int(np.floor((n - bn) / px)), int(np.ceil((n - bs) / px))
            r0, r1, c0, c1 = max(r0, 0), min(r1, H), max(c0, 0), min(c1, W)
            if r1 <= r0 or c1 <= c0:
                log.warning(f"{year} {name}: the box is outside the CHIRPS grid")
                continue
            daily = np.nanmean(rain[:, r0:r1, c0:c1].reshape(T, -1), axis=1)
            roll = pd.Series(daily).rolling(10).sum().max()
            rows.append({"box": name, "year": year, "days": T, "season_sum_mm": float(np.nansum(daily)), "max10_mm": float(roll),
                         "oct_dec_mm": float(np.nansum(daily[dates.month >= 10]))})
        log.info(f"{year}: {T} days {dates.min().date()} to {dates.max().date()}")
    out = config.DATA_FINAL / "hazard" / "rain_box_year.csv"
    df = pd.DataFrame(rows)
    df.to_csv(out, index=False)
    log.info(f"{out.name}: {len(df)} rows")
    print(df.groupby("box")[["season_sum_mm", "max10_mm", "oct_dec_mm"]].mean().round(0))


if __name__ == "__main__":
    main()
