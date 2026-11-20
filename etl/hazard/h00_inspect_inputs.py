"""HAZARD 00 - print what the raw files look like (columns, sample names, raster properties). Nothing is written.
Run this first; if a later script stops with a message about a column or a file name, send me this output.

    uv run python etl/hazard/h00_inspect_inputs.py
"""
import csv
import json
from pathlib import Path

import rasterio

from ghats_dem import config


def head_csv(p: Path, n: int = 2):
    with open(p, newline="", encoding="utf-8", errors="replace") as f:
        r = csv.reader(f)
        rows = [next(r, None) for _ in range(n + 1)]
    print(f"  {p.name}: columns {rows[0]}")
    for x in rows[1:]:
        print("     ", x)


def main() -> None:
    ext = config.external_dir
    print("== GFM")
    g = ext("flood_observed", "gfm")
    for layer in ("ensemble_flood_extent", "exclusion_mask", "advisory_flags"):
        fs = sorted((g / layer).rglob("*.tif")) if (g / layer).exists() else []
        print(f"  {layer}: {len(fs)} files; sample: {[f.name for f in fs[:2]]}")
        if fs and layer != "advisory_flags":
            with rasterio.open(fs[0]) as d:
                a = d.read(1, out_shape=(200, 200))
                print(f"     crs={str(d.crs)[:50]} dtype={d.dtypes[0]} nodata={d.nodata} size={d.width}x{d.height} res={d.res} values={sorted(set(a.ravel().tolist()))[:8]}")
    if (g / "items.csv").exists():
        head_csv(g / "items.csv")
    print("== lake / water files")
    for p in sorted(ext("water_scarcity").rglob("*.csv"))[:12]:
        head_csv(p)
    print("== crops (APY), health, landslides")
    for sub in (("crops", "apy"), ("health_facilities",), ("landslides",)):
        for p in sorted(ext(*sub).rglob("*.csv"))[:2]:
            head_csv(p, 1)
    print("== boundaries")
    for p in sorted(ext("boundaries", "geoboundaries").glob("*.geojson")):
        feats = json.loads(p.read_text(encoding="utf-8"))["features"]
        print(f"  {p.name}: {len(feats)} features; properties {list(feats[0]['properties'])}; first names {[f['properties'].get('shapeName') for f in feats[:3]]}")
    print("== rasters")
    for p in list(ext("population", "worldpop").glob("*.tif"))[:1] + list(ext("landcover", "worldcover").glob("*.tif"))[:1]:
        with rasterio.open(p) as d:
            print(f"  {p.name}: crs={d.crs} dtype={d.dtypes[0]} nodata={d.nodata} res={d.res} size={d.width}x{d.height}")


if __name__ == "__main__":
    main()
