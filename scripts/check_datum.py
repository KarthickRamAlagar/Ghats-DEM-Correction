"""Compare the fitted geoid offset with the EGM2008 geoid, if PROJ can supply it.

    uv run python scripts/check_datum.py

Golden-table heights are ellipsoid heights. The SDG step adds a fitted offset N(lat, lon) to get heights above sea level.
This script draws sample points over Tamil Nadu and prints the difference between that fit and EGM2008 (needs pyproj and the
egm08_25.gtx grid, which pyproj can fetch with `projsync --file us_nga_egm08_25.tif`). With no grid it says so and exits 0."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def main() -> int:
    import json
    from ghats_dem.sdg import datum
    p = ROOT / "data/final/sdg/tn_sdg.json"
    if not p.exists():
        print("Run scripts/build_sdg.py first: the fitted offset is stored in its output."); return 0
    fit = json.loads(p.read_text())["datum"]
    try:
        from pyproj import Transformer
        tr = Transformer.from_crs("EPSG:4979", "EPSG:9518+3855", always_xy=True) if False else Transformer.from_crs("EPSG:4326+4979", "EPSG:4326+3855", always_xy=True)
    except Exception as e:  # noqa: BLE001
        print(f"EGM2008 not available here ({e}). Install pyproj and fetch the grid, then run again."); return 0
    rng = np.random.default_rng(0)
    lat, lon = rng.uniform(8.0, 13.5, 2000), rng.uniform(76.3, 80.3, 2000)
    try:
        _, _, h = tr.transform(lon, lat, np.zeros_like(lat))
    except Exception as e:  # noqa: BLE001
        print(f"Transform failed ({e}). The EGM2008 grid is probably missing."); return 0
    n_egm = -np.asarray(h)            # height above ellipsoid of sea level = geoid undulation
    if not np.isfinite(n_egm).all():
        print("Grid returned no values here."); return 0
    n_fit = datum.offset(lat, lon, fit)
    d = n_fit - n_egm
    print(f"fitted offset minus EGM2008 undulation: mean {d.mean():+.2f} m, std {d.std():.2f} m, max abs {np.abs(d).max():.2f} m")
    print("Note: the fit is made against Copernicus, which is itself EGM2008-based, so a large mean difference means a different datum, not noise.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
