"""EXTERNAL 20 - NIN health-facilities directory with coordinates (data.gov.in). If data/external/health_facilities/nin_health_facilities.csv already exists (for example copied from the plains project) nothing is downloaded and no key is needed.
Otherwise it needs your free key in .env as DATA_GOV_IN_KEY (the public sample key returns only 10 records). The key is never written to disk.

    uv run python etl/external/20_fetch_health_nin.py
"""
import csv
import urllib.parse

from ghats_dem import config
from ghats_dem.external.common import http_json, log, write_source

PAGE = 1000


def main() -> None:
    out = config.external_dir("health_facilities")
    out.mkdir(parents=True, exist_ok=True)
    final, part = out / "nin_health_facilities.csv", out / "nin_health_facilities.csv.part"
    if final.exists() and final.stat().st_size > 0:        # e.g. copied from the plains project: no key needed
        n = sum(1 for _ in open(final, "rb")) - 1
        log.info(f"{final} already exists (about {n:,} rows): nothing to download. Delete it to fetch again.")
        write_source(out, {"dataset": "NIN Health Facilities with Geo Code", "publisher": "Government of India (data.gov.in)",
                           "licence": "GODL-India (attribution required)", "rows": n, "file": final.name,
                           "note": "file supplied by the user (copied from the plains project); check the snapshot date before relying on it"}, [final])
        return
    key = (config.DATA_GOV_IN_KEY or "").strip()
    if not key:
        raise SystemExit("No key and no file. Either copy the plains project's nin_health_facilities.csv to data/external/health_facilities/ "
                         "(no key needed), or set DATA_GOV_IN_KEY in .env (data.gov.in -> My Account).")
    rid = config.load_external_cfg()["health"]["resource"]
    url = f"https://api.data.gov.in/resource/{rid}"

    def page(offset):
        return http_json(url + "?" + urllib.parse.urlencode({"api-key": key, "format": "json", "offset": offset, "limit": PAGE}), tries=6)

    first = page(0)
    total, recs = int(first.get("total", 0)), first.get("records", [])
    if not recs:
        raise SystemExit("no records returned: " + str(first)[:300])
    cols = [f["id"] for f in first.get("field", [])] or list(recs[0])
    log.info(f"portal says {total} rows; first page gave {len(recs)}")
    n, offset, res = 0, 0, first
    with open(part, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        while res.get("records"):
            w.writerows(res["records"])
            n += len(res["records"])
            offset += len(res["records"])
            if n >= total:
                break
            res = page(offset)
    if n != total:
        raise SystemExit(f"got {n} rows but the portal says {total}; not saved. Run again.")
    part.replace(final)
    write_source(out, {"dataset": "NIN Health Facilities with Geo Code", "publisher": "Government of India (data.gov.in)", "resource_id": rid,
                       "licence": "GODL-India (attribution required)", "rows": n, "note": "a snapshot (2019-era in the plains project); check the update date before relying on it"}, [final])
    log.info(f"done: {n} rows -> {final}")


if __name__ == "__main__":
    main()
