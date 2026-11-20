"""HAZARD 02 - district tables for Tamil Nadu: people, land cover, buildings, roads, facilities, crops, and (when stage h01 is done) the
part of each that lies in observed event-flood footprints inside the four GFM focus boxes.

Output (data/final/hazard/): districts.csv, district_exposure.csv, district_crops_apy.csv, prep_report.json
Exposure in flood footprints only exists inside the focus boxes; the columns *_in_flood_data_area say how much of each district was observed.

    uv run python etl/hazard/h02_district_exposure.py --skip buildings     # buildings are the slow part (240 files)
    uv run python etl/hazard/h02_district_exposure.py
"""
import argparse
import json

import numpy as np
import pandas as pd

from ghats_dem import config
from ghats_dem.external.common import log
from ghats_dem.hazard import districts as D
from ghats_dem.hazard import exposure as X


def apy_table(csv_path, districts):
    df = pd.read_csv(csv_path, low_memory=False)
    cs, cd = D.pick(df.columns, "state_name", "state"), D.pick(df.columns, "district_name", "district")
    cy, cc = D.pick(df.columns, "crop_year", "year"), D.pick(df.columns, "crop")
    ca, cp = D.pick(df.columns, "area"), D.pick(df.columns, "production")
    cse = D.pick(df.columns, "season")
    if None in (cs, cd, cc, ca):
        raise ValueError(f"cannot find state/district/crop/area columns in {csv_path.name}: {list(df.columns)}")
    tn = df[df[cs].map(D.norm_name).str.contains("tamilnadu")].copy()
    mp = D.match_names(tn[cd].unique(), districts)
    tn["district"] = tn[cd].map(mp)
    miss = sorted(k for k, v in mp.items() if v is None)
    if miss:
        log.warning(f"APY districts not matched to a geoBoundaries district (kept with district=NaN): {miss}")
    keep = {"district": "district", cd: "district_in_source", cy: "year", cse: "season", cc: "crop", ca: "area", cp: "production"}
    return tn[[c for c in keep if c]].rename(columns={k: v for k, v in keep.items() if k}), miss


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip", nargs="*", default=[], choices=["population", "landcover", "buildings", "osm", "health", "crops"])
    ap.add_argument("--flood-threshold", type=float, default=0.05, help="event frequency at or above which a pixel counts as flooded")
    ap.add_argument("--limit-files", type=int, default=None, help="only the first N building / OSM files (test)")
    a = ap.parse_args()
    ext, out = config.external_dir, config.DATA_FINAL / "hazard"
    out.mkdir(parents=True, exist_ok=True)
    districts = D.load_districts()
    log.info(f"{len(districts)} Tamil Nadu districts: {[d.name for d in districts][:6]} ...")
    pd.DataFrame({"id": [d.id for d in districts], "district": [d.name for d in districts], "centroid_lon": [d.geom.centroid.x for d in districts],
                  "centroid_lat": [d.geom.centroid.y for d in districts]}).to_csv(out / "districts.csv", index=False)
    table = pd.DataFrame({"district": [d.name for d in districts]})
    report = {"districts": len(districts)}

    floods = {}
    for name in config.load_external_cfg()["gfm"]["focus_boxes"]:
        p = out / f"flood_frequency_{name}.tif"
        if p.exists():
            floods[name] = X.load_flood(p, a.flood_threshold)
    log.info(f"flood footprints available for: {list(floods) or 'none yet (run h01 first for the flood columns)'}")
    report["flood_boxes"] = list(floods)

    def add_flood_columns(label, path, value_fn, factor=1):
        tot, cov, fl = {}, {}, {}
        for fd in floods.values():
            for k, (t, c, f) in X.raster_exposure(path, districts, fd, value_fn, factor).items():
                cov[k] = cov.get(k, 0) + c
                fl[k] = fl.get(k, 0) + f
        table[f"{label}_in_flood_data_area"] = table.district.map(cov).fillna(0.0)
        table[f"{label}_in_observed_flood"] = table.district.map(fl).fillna(0.0)

    if "population" not in a.skip:
        pop = next(iter(sorted(ext("population", "worldpop").glob("*.tif"))), None)
        if pop is None:
            log.warning("no WorldPop raster")
        else:
            log.info("population ...")
            table["population"] = table.district.map(X.population_by_district(pop, districts))
            if floods:
                add_flood_columns("population", pop, lambda arr, tr: arr)
    wc = sorted(ext("landcover", "worldcover").glob("*.tif"))
    if "landcover" not in a.skip and wc:
        log.info("land cover (50 m sampling of the 10 m map) ...")
        lc = X.landcover_by_district(wc, districts)
        table = table.merge(lc, on="district", how="left")
        if floods:
            def crop_km2(arr, tr):
                return (arr == 40) * X.pixel_area_km2(X.lat_of_rows(tr, arr.shape[0]), abs(tr.a), abs(tr.e))[:, None]
            tot, cov, fl = {}, {}, {}
            for fd in floods.values():
                for t in wc:
                    for k, (tt, c, f) in X.raster_exposure(t, districts, fd, crop_km2, 5).items():
                        cov[k] = cov.get(k, 0) + c
                        fl[k] = fl.get(k, 0) + f
            table["cropland_km2_in_flood_data_area"] = table.district.map(cov).fillna(0.0)
            table["cropland_km2_in_observed_flood"] = table.district.map(fl).fillna(0.0)
    if "buildings" not in a.skip:
        files = sorted(ext("buildings", "vida").glob("*.parquet"))[: a.limit_files]
        log.info(f"buildings: {len(files)} files ...")
        if files:
            fd = None
            if floods:
                log.info("  (flood columns for buildings are computed per box, see below)")
            b = X.buildings_by_district(files, districts)
            for name, fd in floods.items():
                bb = X.buildings_by_district(files, districts, fd)[["district", "buildings_in_flood_data_area", "buildings_in_observed_flood"]]
                b = b.merge(bb.rename(columns=lambda c: c if c == "district" else f"{c}__{name}"), on="district")
            for col in ("buildings_in_flood_data_area", "buildings_in_observed_flood"):
                cols = [c for c in b.columns if c.startswith(col + "__")]
                if cols:
                    b[col] = b[cols].sum(axis=1)
                    b = b.drop(columns=cols)
            table = table.merge(b, on="district", how="left")
    if "osm" not in a.skip:
        files = sorted(ext("osm").glob("osm_*.json"))[: a.limit_files]
        if files:
            log.info(f"OSM: {len(files)} files ...")
            roads, fac = X.osm_by_district(files, districts)
            table = table.merge(roads, on="district", how="left").merge(fac, on="district", how="left")
    if "health" not in a.skip:
        hp = next(iter(sorted(ext("health_facilities").glob("*.csv"))), None)
        if hp:
            table = table.merge(X.health_by_district(hp, districts), on="district", how="left")
    if "crops" not in a.skip:
        ap_csv = next(iter(sorted(ext("crops", "apy").glob("*.csv"))), None)
        if ap_csv:
            crops, miss = apy_table(ap_csv, districts)
            crops.to_csv(out / "district_crops_apy.csv", index=False)
            report["apy_rows"], report["apy_unmatched_districts"] = len(crops), miss
            log.info(f"crop table: {len(crops)} Tamil Nadu rows")
    table.to_csv(out / "district_exposure.csv", index=False)
    (out / "prep_report.json").write_text(json.dumps({**report, "columns": list(table.columns)}, indent=2), encoding="utf-8")
    log.info(f"district_exposure.csv: {len(table)} districts x {table.shape[1] - 1} columns")
    num = table.select_dtypes("number")
    log.info("column totals: " + "; ".join(f"{c}={num[c].sum():,.0f}" for c in list(num.columns)[:8]))


if __name__ == "__main__":
    main()
