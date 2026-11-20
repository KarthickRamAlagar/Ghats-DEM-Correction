"""EXTERNAL 12 - VIDA building footprints (Google + Microsoft merged), clipped remotely to 0.25-degree pieces that touch Tamil Nadu.

Reads only the needed part of a ~64 GB remote GeoParquet with DuckDB. Finished pieces are skipped, so it can be stopped and re-run.

    uv run python etl/external/12_fetch_buildings_vida.py --dry-run     # counts the pieces
    uv run python etl/external/12_fetch_buildings_vida.py --limit 2     # try two pieces first
    uv run python etl/external/12_fetch_buildings_vida.py
"""
import argparse
import time

from ghats_dem import config
from ghats_dem.external.common import log, pieces_in_polygon, write_source
from ghats_dem.regions import build_regions, union_polygon


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    cfg = config.load_external_cfg()["buildings"]
    url = cfg["url"].format(iso=cfg["iso"])
    out = config.external_dir("buildings", "vida")
    pieces = pieces_in_polygon(union_polygon(build_regions()), float(cfg["piece_deg"]))
    todo = [p for p in pieces if not (out / f"buildings_{p[0]:.2f}_{p[2]:.2f}.parquet").exists()]
    log.info(f"{len(pieces)} pieces touch Tamil Nadu, {len(todo)} still to do")
    if a.dry_run:
        return
    import duckdb

    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial;")
    total, failed = 0, []
    for i, (x0, x1, y0, y1) in enumerate(todo[: a.limit] if a.limit else todo, 1):
        dest = out / f"buildings_{x0:.2f}_{y0:.2f}.parquet"
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".part")
        # a building belongs to the piece that holds its lower-left corner, so none is counted twice
        q = f"""COPY (SELECT boundary_id, bf_source, confidence, area_in_meters, bbox.xmin AS xmin, bbox.ymin AS ymin,
                       bbox.xmax AS xmax, bbox.ymax AS ymax, ST_AsWKB(geometry) AS geometry_wkb
                FROM read_parquet('{url}')
                WHERE bbox.xmin >= {x0} AND bbox.xmin < {x1} AND bbox.ymin >= {y0} AND bbox.ymin < {y1})
                TO '{tmp.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)"""
        for k in range(3):
            try:
                con.execute(q)
                break
            except Exception as e:  # noqa: BLE001
                log.warning(f"  retry {k + 1}: {str(e)[:100]}")
                time.sleep(5)
        else:
            failed.append((x0, y0))
            continue
        tmp.replace(dest)
        n = con.execute(f"SELECT count(*) FROM read_parquet('{dest.as_posix()}')").fetchone()[0]
        total += n
        log.info(f"piece {i}/{len(todo)} ({x0},{y0}): {n:,} buildings")
    log.info(f"new buildings this run: {total:,}; failed pieces: {failed or 'none'} (re-run to retry)")
    write_source(out, {"source": "VIDA merged Google V3 Open Buildings + Microsoft footprints (Source Cooperative)", "url": url,
                       "licence": "ODbL (see bf_source for Google/Microsoft terms)", "piece_deg": cfg["piece_deg"],
                       "note": "footprints only: no damage, no height; geometry stored as WKB in geometry_wkb"})


if __name__ == "__main__":
    main()
