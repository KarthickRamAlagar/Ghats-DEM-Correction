"""HAZARD 04 - observed flooding per YEAR for Tamil Nadu, with a conservative and an upper bound, then people and cropland per district per year.

Stage 1 (reads the GFM scenes, slow, safe to stop and re-run; finished year files are skipped):
    for every focus box and year, the annual-maximum flood extent = "flooded in at least one scene that year" on the same grid as h01.
      lower bound  = scenes GFM did NOT flag as anomalous        (conservative)
      upper bound  = every scene, flagged or not                  (upper)
    permanent water (from flood_frequency_<box>.tif, band 5) is removed, as in h01.
    Writes data/final/hazard/yearly/flood_year_<box>_<year>_<bound>.tif in the same 5-band layout as h01, so the h02 exposure code reads it unchanged,
    and flood_year_summary.csv (box, year, bound, scenes, flooded_km2).
Stage 2 (fast): district_exposure_by_year.csv = people (WorldPop 2020) and cropland (WorldCover class 40) inside each year's footprint, per district.
    Same district polygons, same sampling code and same coverage rule as h02. Buildings are not repeated per year (240 files).

    uv run python etl/hazard/h04_flood_by_year.py --limit 30        # test: first 30 scenes per box and year
    uv run python etl/hazard/h04_flood_by_year.py                   # everything
    uv run python etl/hazard/h04_flood_by_year.py --stage 2         # only rebuild the district table from the year files
"""
import argparse
import csv
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import rasterio

from ghats_dem import config
from ghats_dem.external.common import log
from ghats_dem.hazard import flood_frequency as ff

BOUNDS = ("lower", "upper")


def year_tif(out, box, year, bound, sub="yearly"):
    return out / sub / f"flood_year_{box}_{year}_{bound}.tif"


def load_year(p):
    """Footprint of one year file: band 2 = flooded that year (1) or not (0), NaN where no valid scene; band 5 = permanent water.
    Same dict that exposure.load_flood returns, but 'covered' here means at least one valid scene (the year files hold 0/1, not counts)."""
    with rasterio.open(p) as ds:
        ev, perm, tr = ds.read(2), ds.read(5), ds.transform
    covered = np.isfinite(ev)
    flooded = covered & (perm == 0) & (np.nan_to_num(ev, nan=0.0) >= 0.5)
    return {"transform": tr, "covered": covered, "flooded": flooded, "crs": "EPSG:4326"}


def stage1(a, out, gfm, cfg):
    scenes = ff.list_scenes(gfm)
    anomaly = {}
    ic = gfm / "items.csv"
    if ic.exists():
        for r in csv.DictReader(open(ic, encoding="utf-8")):
            anomaly[ff.stem_key(r["id"])] = str(r.get("anomaly_detected", "")).lower() == "true"
    for s in scenes:
        s["year"] = int(s["date"][:4])
        s["flag"] = anomaly.get(s["key"], False)
    years = sorted({s["year"] for s in scenes})
    log.info(f"{len(scenes)} scenes, years {years[0]}-{years[-1]}; {sum(s['flag'] for s in scenes)} carry the GFM anomaly flag")
    sub = "yearly_test" if a.limit else "yearly"        # a --limit test never touches the real year files
    (out / sub).mkdir(parents=True, exist_ok=True)
    summ_path = out / ("flood_year_summary_test.csv" if a.limit else "flood_year_summary.csv")
    rows = list(csv.DictReader(open(summ_path, encoding="utf-8"))) if summ_path.exists() else []
    for name, bbox in cfg["focus_boxes"].items():
        if a.box and name not in a.box:
            continue
        grid = ff.BoxGrid(name, tuple(bbox), a.res_deg)
        pf = out / f"flood_frequency_{name}.tif"
        if not pf.exists():
            log.warning(f"{name}: run h01 first (needs {pf.name} for permanent water). Skipped.")
            continue
        with rasterio.open(pf) as src:
            perm = src.read(5) > 0
        km2 = float(a.res_deg * 111.32 * np.cos(np.radians((bbox[1] + bbox[3]) / 2)) * a.res_deg * 110.57)
        for y in years:
            todo_b = [b for b in BOUNDS if a.force or not year_tif(out, name, y, b, sub).exists()]
            if not todo_b:
                continue
            todo = [s for s in scenes if s["year"] == y]
            if a.limit:
                todo = todo[: a.limit]
            fl = {b: np.zeros((grid.height, grid.width), bool) for b in todo_b}
            va = {b: np.zeros((grid.height, grid.width), bool) for b in todo_b}
            used = {b: 0 for b in todo_b}
            t0 = time.time()

            def work(s):
                try:
                    return s, ff.scene_masks(s, grid)
                except Exception as e:  # noqa: BLE001
                    return s, str(e)[:100]

            with ThreadPoolExecutor(a.workers) as ex:
                for s, r in ex.map(work, todo):
                    if isinstance(r, str):
                        log.warning(f"  {s['path'].name}: {r}")
                    elif r is not None:
                        f, v = r
                        for b in todo_b:
                            if b == "lower" and s["flag"]:
                                continue
                            fl[b] |= f
                            va[b] |= v
                            used[b] += 1
            for b in todo_b:
                flood = (fl[b] & ~perm)
                ev = np.where(va[b], flood.astype("float32"), np.nan).astype("float32")
                ff.write_box_tif(year_tif(out, name, y, b, sub), grid, flood.astype("float32"), va[b].astype("float32"), ev, perm.astype("uint8"), ev)
                rows = [r for r in rows if not (r["box"] == name and str(r["year"]) == str(y) and r["bound"] == b)]
                rows.append({"box": name, "year": y, "bound": b, "scenes": used[b], "flooded_km2": round(float(flood.sum()) * km2, 3)})
            log.info(f"{name} {y}: {todo_b} done, scenes {used} | {time.time() - t0:.0f}s")
            with open(summ_path, "w", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=["box", "year", "bound", "scenes", "flooded_km2"])
                w.writeheader()
                w.writerows(rows)


def stage2(a, out, ext):
    from ghats_dem.hazard import districts as D
    from ghats_dem.hazard import exposure as X

    districts = D.load_districts()
    pop = next(iter(sorted(ext("population", "worldpop").glob("*.tif"))), None)
    wc = sorted(ext("landcover", "worldcover").glob("*.tif"))
    boxes = list(config.load_external_cfg()["gfm"]["focus_boxes"])
    files = sorted((out / "yearly").glob("flood_year_*.tif"))
    if not files:
        raise SystemExit("no year files yet: run stage 1 first")
    keys = sorted({(p.stem.split("_")[-2], p.stem.split("_")[-1]) for p in files})   # (year, bound)

    def crop_km2(arr, tr):
        return (arr == 40) * X.pixel_area_km2(X.lat_of_rows(tr, arr.shape[0]), abs(tr.a), abs(tr.e))[:, None]

    res = []
    for year, bound in keys:
        people, crop = {}, {}
        for box in boxes:
            p = year_tif(out, box, year, bound)
            if not p.exists():
                continue
            fd = load_year(p)
            if pop is not None:
                for k, (_, _, f) in X.raster_exposure(pop, districts, fd, lambda arr, tr: arr, 1).items():
                    people[k] = people.get(k, 0) + f
            for t in wc:
                for k, (_, _, f) in X.raster_exposure(t, districts, fd, crop_km2, 5).items():
                    crop[k] = crop.get(k, 0) + f
        for d in districts:
            res.append({"district": d.name, "year": int(year), "bound": bound, "people_exposed": people.get(d.name, 0.0), "cropland_km2_exposed": crop.get(d.name, 0.0)})
        log.info(f"{year} {bound}: people {sum(people.values()):,.0f}, cropland {sum(crop.values()):,.1f} km2")
    df = pd.DataFrame(res).sort_values(["bound", "year", "district"])
    df.to_csv(out / "district_exposure_by_year.csv", index=False)
    # sanity: a year can never expose more than the "ever flooded" table says is observed at all in the data area
    base = pd.read_csv(out / "district_exposure.csv")[["district", "population_in_flood_data_area"]]
    chk = df.merge(base, on="district")
    bad = chk[chk.people_exposed > chk.population_in_flood_data_area * 1.001]
    log.info(f"district_exposure_by_year.csv: {len(df)} rows; rows above the data-area population: {len(bad)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", type=int, choices=[1, 2], default=None, help="default: both")
    ap.add_argument("--box", action="append")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--res-deg", type=float, default=0.0002)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    out = config.DATA_FINAL / "hazard"
    gfm = config.external_dir("flood_observed", "gfm")
    if a.stage in (None, 1):
        stage1(a, out, gfm, config.load_external_cfg()["gfm"])
    if a.stage in (None, 2) and not a.limit:
        stage2(a, out, config.external_dir)


if __name__ == "__main__":
    main()
