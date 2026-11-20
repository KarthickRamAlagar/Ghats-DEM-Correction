"""EXTERNAL 23 - NASA POWER daily weather (temperature, humidity, wind, solar, rain) at a 1-degree point grid over Tamil Nadu.

One CSV per grid point in data/external/weather/nasa_power/. Resumable: points already on disk are skipped.

    uv run python etl/external/23_fetch_nasa_power.py --dry-run
    uv run python etl/external/23_fetch_nasa_power.py
"""
import argparse
import csv
import datetime as dt
from concurrent.futures import ThreadPoolExecutor

from ghats_dem import config
from ghats_dem.external.common import http_json, log, region_box, write_source
from ghats_dem.regions import build_regions, union_polygon


def grid_points(box: tuple, step: float, poly=None) -> list[tuple[float, float]]:
    """Cell-centre points every `step` degrees inside the box; with a polygon, keep points within `step` of it."""
    from shapely.geometry import Point

    w, s, e, n = box
    pts, lat = [], s + step / 2
    while lat < n:
        lon = w + step / 2
        while lon < e:
            if poly is None or poly.distance(Point(lon, lat)) <= step:
                pts.append((round(lat, 3), round(lon, 3)))
            lon += step
        lat += step
    return pts


def fetch_point(lat: float, lon: float, cfg: dict, out) -> str:
    dest = out / f"power_{lat:.3f}_{lon:.3f}.csv"
    if dest.exists() and dest.stat().st_size > 0:
        return "skip"
    end = dt.date.today() - dt.timedelta(days=7)
    q = (f"{cfg['api']}?parameters={','.join(cfg['parameters'])}&community={cfg['community']}&longitude={lon}&latitude={lat}"
         f"&start={cfg['start_year']}0101&end={end:%Y%m%d}&format=JSON")
    try:
        par = http_json(q, tries=5, timeout=240)["properties"]["parameter"]
    except Exception as e:  # noqa: BLE001
        return f"FAILED: {str(e)[:90]}"
    names = list(par)
    days = sorted(par[names[0]])
    tmp = dest.with_name(dest.name + ".part")
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["date", *names])
        for d in days:
            w.writerow([f"{d[:4]}-{d[4:6]}-{d[6:]}", *[("" if par[k][d] == -999 else par[k][d]) for k in names]])
    tmp.replace(dest)
    return "ok"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cfg = config.load_external_cfg()["nasa_power"]
    pts = grid_points(region_box(), float(cfg["grid_deg"]), union_polygon(build_regions()))
    log.info(f"{len(pts)} grid points, {cfg['start_year']} to today, parameters {cfg['parameters']}")
    if a.dry_run:
        return
    out = config.external_dir("weather", "nasa_power")
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(int(cfg["workers"])) as ex:
        res = list(ex.map(lambda p: fetch_point(p[0], p[1], cfg, out), pts))
    for p, r in zip(pts, res):
        if r.startswith("FAILED"):
            log.warning(f"{p}: {r}")
    log.info(f"done: {res.count('ok')} ok, {res.count('skip')} skipped, {sum(r.startswith('FAILED') for r in res)} failed")
    write_source(out, {"name": "NASA POWER daily", "url": cfg["api"], "licence": "NASA open data", "parameters": cfg["parameters"]})
    if any(r.startswith("FAILED") for r in res):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
