"""EXTERNAL 15 - CHIRPS v3.0 daily rainfall, only the study-area window, one compressed file per year (data/external/rainfall/chirps/chirps_<year>.npz).

Each daily file is global (16 MB); only the rows/columns of the study window are read from the remote file, so this is small and fast.
A year file is rewritten when new days appear, so re-running keeps the current year up to date.

    uv run python etl/external/15_fetch_chirps.py --dry-run
    uv run python etl/external/15_fetch_chirps.py --years 2023
    uv run python etl/external/15_fetch_chirps.py
"""
import argparse
import datetime as dt
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from ghats_dem import config
from ghats_dem.external.common import chirps_url, daily_dates, log, region_box, write_source


def read_day(day: dt.date, box: tuple, tries: int = 4) -> np.ndarray | None:
    import time

    import rasterio
    from rasterio.windows import from_bounds

    w, s, e, n = box
    for k in range(tries):
        try:
            with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="3", GDAL_HTTP_RETRY_DELAY="3"):
                with rasterio.open("/vsicurl/" + chirps_url(day)) as d:
                    win = from_bounds(w, s, e, n, d.transform).round_offsets().round_lengths()
                    a = d.read(1, window=win).astype("float32")
                    nd = d.nodata if d.nodata is not None else -9999.0
            a[a == nd] = np.nan
            a[a < 0] = np.nan
            return a
        except Exception as ex:  # noqa: BLE001
            if "HTTP response code: 404" in str(ex) or "No such file" in str(ex):
                return None                                    # day not published (yet)
            time.sleep(3 * (k + 1))
    raise RuntimeError(f"could not read {day}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--years", nargs="+", type=int, default=None)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cfg = config.load_external_cfg()["chirps"]
    box = region_box()
    years = a.years or cfg["years"]
    out = config.external_dir("rainfall", "chirps")
    log.info(f"window W S E N = {box}; years {years[0]}-{years[-1]}; months {cfg['months']}")
    if a.dry_run:
        log.info(f"{len(daily_dates(years, cfg['months']))} daily files would be read (window only)")
        return
    out.mkdir(parents=True, exist_ok=True)
    for y in years:
        days = daily_dates([y], cfg["months"])
        dest = out / f"chirps_{y}.npz"
        have = {}
        if dest.exists():
            z = np.load(dest, allow_pickle=False)
            have = {str(d): z["rain_mm"][i] for i, d in enumerate(z["dates"])}
        todo = [d for d in days if d.isoformat() not in have]
        if not todo:
            log.info(f"{y}: complete ({len(have)} days)")
            continue
        with ThreadPoolExecutor(cfg["workers"]) as ex:
            got = list(ex.map(lambda d: read_day(d, box), todo))
        for d, arr in zip(todo, got):
            if arr is not None:
                have[d.isoformat()] = arr
        if not have:
            log.warning(f"{y}: nothing available")
            continue
        keys = sorted(have)
        shape = {have[k].shape for k in keys}
        if len(shape) != 1:
            raise RuntimeError(f"{y}: inconsistent window shapes {shape}")
        np.savez_compressed(dest.with_suffix(".part.npz"), dates=np.array(keys), rain_mm=np.stack([have[k] for k in keys]).astype("float32"),
                            bbox_wsen=np.array(box), pixel_deg=0.05)
        dest.with_suffix(".part.npz").replace(dest)
        log.info(f"{y}: {len(keys)} days saved ({len(todo) - sum(g is not None for g in got)} not published)")
    write_source(out, {"source": "CHIRPS v3.0 daily final (satellite-only), Climate Hazards Center UCSB", "url": cfg["base"], "licence": "public domain / CC0 per CHC (check before publishing)",
                       "bbox_wsen": box, "months": cfg["months"], "format": "npz: dates (str), rain_mm (days, rows, cols; NaN = missing), bbox_wsen, pixel_deg",
                       "note": "v3.0, not the v2.0 used in the plains project (v2.0 is no longer served); units mm per day"})


if __name__ == "__main__":
    main()
