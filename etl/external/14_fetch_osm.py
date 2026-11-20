"""EXTERNAL 14 - OpenStreetMap roads, rivers, bridges, schools, hospitals, shelters for 0.5-degree pieces that touch Tamil Nadu.
Uses the free public Overpass servers: slow and polite on purpose. Finished pieces are skipped; failed pieces are listed.

    uv run python etl/external/14_fetch_osm.py --dry-run
    uv run python etl/external/14_fetch_osm.py --limit 2
    uv run python etl/external/14_fetch_osm.py
"""
import argparse
import json
import shutil
import subprocess
import time
import urllib.parse

from ghats_dem import config
from ghats_dem.external.common import http_get, log, pieces_in_polygon, write_source
from ghats_dem.regions import build_regions, union_polygon


def fetch(server: str, body: bytes, timeout: int = 300) -> bytes:
    """POST the query. Uses the system `curl` when there is one: on some networks (checked on a faculty machine) Python's own
    HTTPS client is reset by the Overpass server (WinError 10054) while curl on the same machine gets through."""
    if shutil.which("curl"):
        r = subprocess.run(["curl", "-sS", "--fail", "--compressed", "-m", str(timeout), "-A", "ghats-dem-math/1.0 (university research)",
                            "-H", "Content-Type: application/x-www-form-urlencoded", "--data-binary", "@-", server],
                           input=body, capture_output=True)
        if r.returncode != 0:
            raise RuntimeError(f"curl exit {r.returncode}: {r.stderr.decode('utf-8', 'replace').strip()[:150]}")
        return r.stdout
    return http_get(server, data=body, timeout=timeout, tries=1)


def query(tags: dict, s: float, w: float, n: float, e: float) -> str:
    b = f"({s},{w},{n},{e})"
    amen = tags["amenity"]
    return f"""[out:json][timeout:180];
(
 way["highway"~"{tags['highway']}"]{b};
 way["waterway"~"{tags['waterway']}"]{b};
 way["bridge"="{tags['bridge']}"]["highway"]{b};
 node["amenity"~"{amen}"]{b};
 way["amenity"~"{amen}"]{b};
);
out geom tags;"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    cfg = config.load_external_cfg()["osm"]
    out = config.external_dir("osm")
    pieces = pieces_in_polygon(union_polygon(build_regions()), float(cfg["piece_deg"]))
    todo = [p for p in pieces if not (out / f"osm_{p[0]:.2f}_{p[2]:.2f}.json").exists()]
    log.info(f"{len(pieces)} pieces touch Tamil Nadu, {len(todo)} still to do")
    if a.dry_run:
        return
    failed = []
    for i, (x0, x1, y0, y1) in enumerate(todo[: a.limit] if a.limit else todo, 1):
        dest = out / f"osm_{x0:.2f}_{y0:.2f}.json"
        body = urllib.parse.urlencode({"data": query(cfg["tags"], y0, x0, y1, x1)}).encode()
        ok = False
        for k in range(6):
            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                raw = fetch(cfg["servers"][k % len(cfg["servers"])], body, timeout=300)
                n = len(json.loads(raw)["elements"])
                tmp = dest.with_name(dest.name + ".part")
                tmp.write_bytes(raw)
                tmp.replace(dest)
                log.info(f"piece {i}/{len(todo)} ({x0},{y0}): {n:,} features")
                ok = True
                break
            except Exception as e:  # noqa: BLE001
                log.warning(f"  retry {k + 1}: {str(e)[:100]}")
                time.sleep(15 * (k + 1))
        if not ok:
            failed.append((x0, y0))
        time.sleep(float(cfg["pause_s"]))
    log.info(f"failed pieces: {failed or 'none'} (re-run to retry)")
    write_source(out, {"source": "OpenStreetMap contributors via Overpass API", "licence": "ODbL: credit 'OpenStreetMap contributors'",
                       "tags": cfg["tags"], "note": "schools and clinics are incompletely mapped: always say 'mapped in OpenStreetMap'"})


if __name__ == "__main__":
    main()
