"""EXTERNAL 19 - district crop Area / Production / Yield table (India Data Portal CKAN, from the Ministry of Agriculture). All India, filter to the five states later.

    uv run python etl/external/19_fetch_apy.py
"""
import csv
import urllib.parse

from ghats_dem import config
from ghats_dem.external.common import http_json, log, write_source

PAGE = 10000


def main() -> None:
    cfg = config.load_external_cfg()["apy"]
    out = config.external_dir("crops", "apy")
    out.mkdir(parents=True, exist_ok=True)
    final, part = out / "apy_district_crops.csv", out / "apy_district_crops.csv.part"

    def page(offset):
        q = urllib.parse.urlencode({"resource_id": cfg["resource"], "limit": PAGE, "offset": offset, "sort": "_id asc"})
        j = http_json(f"{cfg['base']}/api/3/action/datastore_search?{q}", tries=6)
        if not j.get("success"):
            raise RuntimeError("portal said success=false")
        return j["result"]

    first = page(0)
    total = first["total"]
    cols = [f["id"] for f in first["fields"] if f["id"] != "_id"]
    log.info(f"rows to fetch: {total}")
    n, res, offset = 0, first, 0
    with open(part, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        while res["records"]:
            w.writerows(res["records"])
            n += len(res["records"])
            offset += len(res["records"])
            log.info(f"  {n}/{total}")
            if n >= total:
                break
            res = page(offset)
    if n != total:
        raise SystemExit(f"got {n} rows but the portal says {total}; not saved. Run again.")
    part.replace(final)
    write_source(out, {"dataset": "Crop Wise Area Production Yield (district level)", "publisher": "Directorate of Economics and Statistics, Ministry of Agriculture and Farmers Welfare",
                       "via": f"{cfg['base']}/dataset/area-production-yield-apy/resource/{cfg['resource']}", "licence": "Open Data Commons Attribution License", "rows": n,
                       "note": "year is text like 1997-1998; keep crop_code with crop_name; the host name is a dev server, keep this copy"}, [final])
    log.info(f"done: {n} rows -> {final}")


if __name__ == "__main__":
    main()
