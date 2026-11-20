"""EXTERNAL 18 - landslide event inventory (NASA Global Landslide Catalog / COOLR), for the landslide engine's validation.

Tries, in order: the GLC CSV export, then the COOLR ArcGIS services listed in config/external.yaml. If none answers (the NASA
addresses change; they could not be checked from the build machine), save a CSV by hand and re-run this script to validate it:
  * https://gpm.nasa.gov/landslides/data.html -> Download Landslide Catalog   (or a Kaggle copy of the GLC export)
  * save as  data/external/landslides/glc/Global_Landslide_Catalog_Export_rows.csv
The catalogue ends in 2016-2017: rain-trigger tests can only use CHIRPS years up to then (config chirps.years starts in 2007 for this reason).

    uv run python etl/external/18_fetch_landslides.py
"""
import csv
import hashlib
import json
from datetime import datetime, timezone

from ghats_dem import config
from ghats_dem.external.common import UA, http_get, http_json, log, region_box, write_source


def try_glc(dest) -> bool:
    url = config.load_external_cfg()["landslides"]["glc_url"]
    try:
        data = http_get(url, timeout=120, tries=2)
    except Exception as e:  # noqa: BLE001
        log.warning(f"GLC export not available: {str(e)[:120]}")
        return False
    head = data[:600].decode("utf-8", "replace").lower()
    if "latitude" not in head or "longitude" not in head:
        log.warning("downloaded file does not look like the catalogue (no latitude/longitude header)")
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return True


def try_coolr(out_csv) -> bool:
    import urllib.parse

    w, s, e, n = region_box()
    for base in config.load_external_cfg()["landslides"]["coolr_candidates"]:
        try:
            svc = http_json(base + "?f=json", tries=2, timeout=60)
            layers = svc.get("layers") or []
            if not layers:
                continue
            rows, fields = [], set()
            for l in layers:
                info = http_json(f"{base}/{l['id']}?f=json", tries=2, timeout=60)
                if "Point" not in str(info.get("geometryType", "")):
                    continue
                off = 0
                while True:
                    q = urllib.parse.urlencode({"where": "1=1", "geometry": f"{w},{s},{e},{n}", "geometryType": "esriGeometryEnvelope", "inSR": 4326,
                                                "spatialRel": "esriSpatialRelIntersects", "outFields": "*", "returnGeometry": "true", "outSR": 4326,
                                                "resultOffset": off, "resultRecordCount": 1000, "f": "json"})
                    d = http_json(f"{base}/{l['id']}/query?{q}", tries=3, timeout=120)
                    feats = d.get("features", [])
                    for f in feats:
                        at, g = dict(f.get("attributes") or {}), f.get("geometry") or {}
                        if "x" in g:
                            at["longitude"], at["latitude"] = g["x"], g["y"]
                        at["_layer"] = l.get("name")
                        rows.append(at)
                        fields.update(at)
                    off += len(feats)
                    if not feats or (not d.get("exceededTransferLimit") and len(feats) < 1000):
                        break
            if not rows:
                continue
            for r in rows:                                           # epoch-millisecond date fields -> ISO dates
                for k in list(r):
                    if "date" in k.lower() and isinstance(r[k], (int, float)) and r[k] > 1e11:
                        r[k] = datetime.fromtimestamp(r[k] / 1000, timezone.utc).strftime("%Y-%m-%d")
            cols = sorted(fields)
            out_csv.parent.mkdir(parents=True, exist_ok=True)
            with open(out_csv, "w", newline="", encoding="utf-8") as f:
                wr = csv.DictWriter(f, fieldnames=cols)
                wr.writeheader()
                wr.writerows(rows)
            log.info(f"COOLR from {base}: {len(rows)} events, fields {cols[:20]}")
            return True
        except Exception as ex:  # noqa: BLE001
            log.warning(f"COOLR candidate failed ({base[:70]}): {str(ex)[:100]}")
    return False


def main() -> None:
    cfg = config.load_external_cfg()["landslides"]
    manual = config.external_dir(*cfg["manual_file"].split("/"))
    out_glc, out_coolr = manual, config.external_dir("landslides", "coolr", "coolr_events_points.csv")
    got = []
    if manual.exists():
        log.info(f"found a manual file: {manual}")
        got.append(manual)
    elif try_glc(out_glc):
        got.append(out_glc)
    if try_coolr(out_coolr):
        got.append(out_coolr)
    if not got:
        raise SystemExit("No landslide inventory could be downloaded. Save the CSV by hand (see the top of this file) and re-run.")
    for p in got:
        n = sum(1 for _ in open(p, "rb")) - 1
        write_source(p.parent, {"source": "NASA Global Landslide Catalog / COOLR", "file": p.name, "rows": n,
                                "citations": ["Kirschbaum et al. 2015 Geomorphology 249:4-15", "Kirschbaum et al. 2010 Natural Hazards 52:561-575",
                                              "Juang, Stanley, Kirschbaum 2019 PLOS ONE 14(7):e0218657"],
                                "note": "no licence text found on the pages read; read NASA's terms before publishing. Locations have a stated accuracy field."}, [p])
        log.info(f"{p}: about {n} rows")


if __name__ == "__main__":
    main()
