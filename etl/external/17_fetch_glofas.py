"""EXTERNAL 17 - GloFAS river discharge (Copernicus Early Warning Data Store): daily history per year, optional 30-day forecast.

Needs CDSAPI_KEY in .env (the key only) and the GloFAS licence accepted once at
https://ewds.climate.copernicus.eu/datasets/cems-glofas-forecast?tab=download (scroll to 'Terms of use'); the historical dataset has its own page too.
Requests wait in the Copernicus queue: this is slow but safe to stop and re-run (finished years are skipped).

    uv run python etl/external/17_fetch_glofas.py --check              # one tiny request: tests key and licence
    uv run python etl/external/17_fetch_glofas.py --history            # all configured years
    uv run python etl/external/17_fetch_glofas.py --history --years 2018-2020
    uv run python etl/external/17_fetch_glofas.py --forecast           # latest 30-day ensemble forecast
"""
import argparse
import re
import time
from datetime import date, timedelta
from pathlib import Path

from ghats_dem import config
from ghats_dem.external.common import log, region_box, write_source


def client():
    import cdsapi

    if not config.CDSAPI_KEY:
        raise SystemExit("CDSAPI_KEY is not set in .env (profile page on https://ewds.climate.copernicus.eu ; the key only, no numbers or colon).")
    return cdsapi.Client(url=config.CDSAPI_URL, key=config.CDSAPI_KEY, quiet=True, progress=False)


def area() -> list[float]:
    w, s, e, n = region_box()
    return [n, w, s, e]                                       # EWDS order: north, west, south, east


def retrieve(c, dataset: str, req: dict, target: Path, tries: int = 3) -> bool:
    if target.exists() and target.stat().st_size > 0:
        log.info(f"  have {target.name}")
        return True
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    for i in range(1, tries + 1):
        try:
            t0 = time.time()
            c.retrieve(dataset, req, str(tmp))
            tmp.replace(target)
            log.info(f"  got {target.name} ({target.stat().st_size / 1e6:.1f} MB, {time.time() - t0:.0f} s)")
            return True
        except Exception as e:  # noqa: BLE001
            msg = str(e).replace("\n", " ")[:300]
            log.warning(f"  try {i}/{tries} failed for {target.name}: {msg}")
            if "401" in msg or "Unauthorized" in msg:
                log.error("  key rejected: copy the key again from your EWDS profile (key only).")
                return False
            if re.search(r"licen[cs]e", msg, re.I):
                log.error("  accept the GloFAS licence once on the dataset download page, then run again.")
                return False
            time.sleep(10 * i)
    return False


def hist_request(year: int, months: list[int], last_consolidated: int) -> dict:
    """Same request shape that worked in the plains project (GloFAS v4 daily mean flow)."""
    kind = "consolidated" if year <= last_consolidated else "intermediate"         # 2025 onward is not consolidated yet
    return {"system_version": ["version_4_0"], "hydrological_model": ["lisflood"], "product_type": [kind],
            "variable": ["average_river_discharge_in_the_last_24_hours"], "timespan": ["time_mean"],
            "year": [str(year)], "month": [f"{m:02d}" for m in months], "day": [f"{d:02d}" for d in range(1, 32)],
            "data_format": "netcdf", "download_format": "unarchived", "area": area()}


def forecast_request(issue: date, member_type: str) -> dict:
    return {"system_version": ["operational"], "hydrological_model": ["lisflood"], "product_type": [member_type],
            "variable": ["river_discharge_in_the_last_24_hours"], "year": [f"{issue.year}"], "month": [f"{issue.month:02d}"],
            "day": [f"{issue.day:02d}"], "leadtime_hour": [str(h) for h in range(24, 721, 24)],
            "data_format": "netcdf", "download_format": "unarchived", "area": area()}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--history", action="store_true")
    ap.add_argument("--forecast", action="store_true")
    ap.add_argument("--years", default=None, help="e.g. 2018-2020 (default: config)")
    ap.add_argument("--date", default=None, help="forecast issue date YYYY-MM-DD (default: 3 days ago)")
    a = ap.parse_args()
    if not (a.check or a.history or a.forecast):
        ap.print_help()
        return
    cfg = config.load_external_cfg()["glofas"]
    out = config.external_dir("glofas")
    c = client()
    if a.check:
        req = {**forecast_request(date.today() - timedelta(days=3), "control_forecast"), "leadtime_hour": ["24"], "area": [11.6, 76.6, 11.4, 76.8]}
        ok = retrieve(c, "cems-glofas-forecast", req, out / "forecast" / "_check.nc", tries=1)
        (out / "forecast" / "_check.nc").unlink(missing_ok=True)
        log.info("CHECK PASSED: key and licence work." if ok else "CHECK FAILED: see messages above.")
        return
    if a.history:
        y0, y1 = ([int(x) for x in a.years.split("-")] if a.years else cfg["years"])
        bad = [y for y in range(y0, y1 + 1) if not retrieve(c, "cems-glofas-historical", hist_request(y, cfg["months"], cfg["last_consolidated_year"]),
                                                              out / "historical" / f"glofas_hist_{y}.nc")]
        log.info(f"history done; failed years: {bad or 'none'} (re-run to retry)")
    if a.forecast:
        days = [date.fromisoformat(a.date)] if a.date else [date.today() - timedelta(days=k) for k in (0, 1, 2, 3)]
        done = False
        for d in days:                                    # the newest issue date is not always published yet: step back
            log.info(f"forecast issued {d}")
            if not retrieve(c, "cems-glofas-forecast", forecast_request(d, "control_forecast"), out / "forecast" / f"glofas_fc_{d:%Y%m%d}_control.nc", tries=1):
                continue
            if retrieve(c, "cems-glofas-forecast", forecast_request(d, "ensemble_perturbed_forecasts"), out / "forecast" / f"glofas_fc_{d:%Y%m%d}_ens.nc"):
                done = True
                break
        log.info("forecast fetched" if done else "forecast not fetched: try --date with an earlier issue date")
    write_source(out, {"source": "GloFAS v4 (LISFLOOD), Copernicus Emergency Management Service via EWDS", "area_nwse": area(), "months": cfg["months"],
                       "licence": "Copernicus licence (accepted by the user on the dataset page)",
                       "note": "river discharge forecast is not a flood map; 2025 onward is 'intermediate' (not consolidated)"})


if __name__ == "__main__":
    main()
