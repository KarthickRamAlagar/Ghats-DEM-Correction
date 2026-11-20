"""End-to-end run of ETL stages 02-07 on synthetic data (one real-size tile, no network). ~1-2 minutes.

    uv run pytest tests/integration -m slow
The truth is known: ICESat-2 heights = DEM + 4 m, so the target must come out as +4 m (plus a little noise).
"""
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import rasterio
from rasterio.transform import from_origin

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.slow


def run(script, env, *args):
    r = subprocess.run([sys.executable, str(ROOT / "etl" / script), *args], env=env, capture_output=True, text=True, cwd=ROOT, timeout=900)
    assert r.returncode == 0, f"{script} failed:\n{r.stdout[-2000:]}\n{r.stderr[-3000:]}"
    return r.stdout + r.stderr


def test_stages_02_to_07_on_synthetic_tile(tmp_path):
    data = tmp_path / "data"
    env = {**os.environ, "GHATS_DATA_ROOT": str(data), "PYTHONPATH": str(ROOT / "src")}
    # --- fake CartoDEM tile N11E076 on a 0.002 deg grid: tilted plane plus a ridge
    n = 500; step = 1.0 / n
    yy, xx = np.mgrid[0:n, 0:n]
    dem = (600 + 800 * (xx + 0.5) / n + 150 * np.sin((yy + 0.5) / 150.0)).astype(np.float32)   # values at pixel CENTRES
    tdir = data / "raw" / "cartodem" / "tiles"; tdir.mkdir(parents=True)
    with rasterio.open(tdir / "fake.tif", "w", driver="GTiff", height=n, width=n, count=1, dtype="float32",
                       crs="EPSG:4326", transform=from_origin(76.0, 12.0, step, step), nodata=-32768.0) as d:
        d.write(dem, 1)
    # --- fake filtered ICESat-2 points: truth = DEM + 4 m
    rng = np.random.default_rng(0)
    lon = rng.uniform(76.05, 76.95, 3000); lat = rng.uniform(11.05, 11.95, 3000)
    z = 600 + 800 * (lon - 76.0) + 150 * np.sin((12.0 - lat) / step / 150.0)
    cols = ["latitude", "longitude", "elevation_ref", "h_te_uncertainty", "h_te_std", "atl08_terrain_slope", "n_te_photons", "h_canopy",
            "n_ca_photons", "terrain_flg", "segment_landcover", "night_flag", "cloud_flag_atm", "layer_flag", "msw_flag", "geoid", "dem_h",
            "beam", "spot", "beam_strength", "granule_id", "source_date", "source_year", "rgt", "cycle"]
    pts = pd.DataFrame({c: np.nan for c in cols}, index=range(3000))
    pts["latitude"], pts["longitude"], pts["elevation_ref"] = lat, lon, z + 4.0 + rng.normal(0, 0.3, 3000)
    pts["h_te_uncertainty"], pts["n_te_photons"], pts["terrain_flg"] = 2.0, 100, 0
    pts["beam_strength"], pts["layer_flag"], pts["source_year"] = "strong", 0, 2022
    (data / "raw" / "icesat2" / "points_by_granule").mkdir(parents=True)
    pts.to_parquet(data / "raw" / "icesat2" / "points_by_granule" / "ATL08_fake.parquet", index=False)

    out = run("02_consolidate_icesat2.py", env); assert "3,000" in out or "3000" in out
    out = run("03_index_cartodem.py", env)
    run("04_build_aligned_layers.py", env, "--tile", "N11E076", "--sources", "cartodem")
    run("05_build_features.py", env, "--tile", "N11E076")
    run("06_merge_tiles.py", env, "--tile", "N11E076")
    run("07_assemble_golden.py", env)

    g = pd.read_parquet(data / "final" / "golden_dataset.parquet")
    sp = pd.read_parquet(data / "final" / "split_manifest.parquet")
    from ghats_dem.regions import assign_region
    inside = (assign_region(lon, lat) != "").sum()               # points outside Tamil Nadu must be dropped, nothing else
    assert len(g) == inside < 3000 and len(sp) == len(g)
    assert set(g["region"]) == {"tamil_nadu"}                       # this tile is cut by the Kerala/Karnataka border, so only part of it is inside
    t = g["elevation_error_signed"]
    assert abs(t.median() - 4.0) < 0.3 and (t - 4.0).abs().quantile(0.9) < 1.5                           # the planted +4 m error is recovered
    assert g["slope_deg"].between(0, 90).all() and g["raw_z"].between(500, 1700).all()
    assert {"tan_slope", "grad_east", "grad_north", "aspect_sin", "tri"} <= set(g.columns)
    assert (data / "meta" / "golden_audit.json").exists() and (data / "meta" / "datum_check.csv").exists()
    out = run("08_cleanup_aligned.py", env, "--dry-run"); assert "would" in out
    r = subprocess.run([sys.executable, str(ROOT / "eda" / "run_all.py")], env=env, capture_output=True, text=True, cwd=ROOT, timeout=600)
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-2500:]
    import json
    pre = ROOT / "eda" / "precomputed"
    v = json.loads((pre / "variogram.json").read_text())
    assert v["all"]["empirical"]["lags_km"] and "exponential_fit" in v["all"]
    drv = json.loads((pre / "error_drivers.json").read_text())
    assert drv["all"]["slope_deg"] and json.loads((pre / "overview.json").read_text())["rows"] == len(g)
    assert any(c["feature"] == "slope_deg" for c in json.loads((pre / "correlations.json").read_text())["all"]["target_correlation"])
    for f in pre.glob("*.json"):
        f.unlink()                                  # the synthetic run must not leave fake results in the real folder
    (ROOT / "docs" / "data_dictionary.md").unlink(missing_ok=True)
