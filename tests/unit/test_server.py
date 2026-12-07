"""Server routes against a small synthetic fitted model and a small synthetic evaluation run."""
import importlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "scripts"))


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from fastapi.testclient import TestClient
    from ghats_dem import config
    from ghats_dem.maths import cv, synthetic
    tmp = tmp_path_factory.mktemp("srv")
    df, sp = synthetic.make_golden(9000)
    cfg = config.load_pipeline_cfg()
    cfg["maths"].update({"max_train": 3000, "max_test": 3000, "bootstrap_reps": 100})
    run = tmp / "maths"
    cv.run(df, sp, cfg, ["raw", "median_shift", "kriging_ok", "physics", "ridge", "reg_kriging"], run, ["cv", "frozen"], progress=False)
    import train_final_maths
    model = tmp / "models" / "maths_final.joblib"
    sys.argv = ["x", "--synthetic", "--n", "9000", "--out", str(model), "--eval-dir", str(run), "--max-train", "4000"]
    train_final_maths.main()
    import os
    os.environ.update({"GHATS_MODEL": str(model), "GHATS_RUN_MATHS": str(run), "GHATS_RUN_COMPARE": str(tmp / "none"), "GHATS_DATA_FINAL": str(tmp)})
    for m in ("state", "routes", "main"):
        sys.modules.pop(m, None)
    main = importlib.import_module("main")
    return TestClient(main.app)


def test_health(client):
    r = client.get("/api/health").json()
    assert r["status"] == "ok" and r["model_loaded"] and r["results_available"] and not r["comparison_available"]


def test_results_schema(client):
    d = client.get("/api/maths/results").json()
    fx = json.load(open(ROOT / "client" / "public" / "data" / "maths_results.json"))
    assert set(d) == set(fx)
    assert d["stages"]["cv"]["rows"][0].keys() == fx["stages"]["cv"]["rows"][0].keys()
    assert d["selected"] in {t["id"] for t in d["techniques"]}


def test_compare_absent_is_404(client):
    assert client.get("/api/maths/compare").status_code == 404


def test_technical_contributions_sum_to_prediction(client):
    r = client.post("/api/predict/technical", json={"feature_values": {"raw_z": 120.0, "slope_deg": 3.0}, "latitude": 11.0, "longitude": 78.5}).json()
    assert r["spatial_term_applied"] is True
    assert abs(sum(r["contributions"].values()) - r["predicted_error"]) < 1e-3
    assert r["interval_lower"] < r["predicted_error"] < r["interval_upper"]
    assert {"model_used", "is_reliable", "validated_rmse", "model_version"} <= set(r)


def test_technical_without_position_drops_spatial_term(client):
    r = client.post("/api/predict/technical", json={"feature_values": {"raw_z": 120.0}}).json()
    assert r["spatial_term_applied"] is False
    assert not any("kriging" in k.lower() for k in r["contributions"])


def test_explain_terms_sum(client):
    r = client.post("/api/model/explain", json={"features": {"raw_z": 120.0}, "latitude": 11.0, "longitude": 78.5}).json()
    assert abs(sum(t["contribution_m"] for t in r["terms"]) - r["prediction"]) < 1e-3


def test_explain_unknown_feature_422(client):
    assert client.post("/api/model/explain", json={"features": {"not_a_feature": 1}}).status_code == 422


def test_out_of_range_input_warns(client):
    feats = client.get("/api/model/features").json()["feature_order"]
    r = client.post("/api/predict/technical", json={"feature_values": {feats[0]: 1e9}}).json()
    assert r["is_reliable"] is False and "warning" in r


def test_info_and_globals(client):
    info = client.get("/api/model/info").json()
    assert info["training_rows"] > 0 and info["n_features"] > 0
    g = client.get("/api/model/contributions/global").json()
    assert g["terms"]


def test_area_outside_tiles_is_404(client):
    assert client.post("/api/predict/area", json={"latitude": 40.0, "longitude": 10.0}).status_code == 404


def test_area_lookup_reads_the_feature_tile(client, tmp_path, monkeypatch):
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin
    from ghats_dem import config
    feats = client.get("/api/model/features").json()["feature_order"]
    names = ["raw_z", "slope_deg"] + [f for f in feats if f not in ("raw_z", "slope_deg")][:3]
    folder = tmp_path / "features"
    folder.mkdir()
    with rasterio.open(folder / "features_N11E078.tif", "w", driver="GTiff", height=20, width=20, count=len(names), dtype="float32", crs="EPSG:4326",
                       transform=from_origin(78.0, 12.0, 0.05, 0.05)) as dst:
        for i, n in enumerate(names, 1):
            dst.write(np.full((20, 20), 150.0 if n == "raw_z" else 2.0, dtype="float32"), i)
            dst.set_band_description(i, n)
    monkeypatch.setattr(config, "DATA_INTERIM", tmp_path)
    r = client.post("/api/predict/area", json={"latitude": 11.5, "longitude": 78.5})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["raw_elevation"] == 150.0
    assert abs(d["corrected_elevation"] - (150.0 + d["predicted_correction"])) < 1e-6
    assert d["corrected_interval"][0] < d["corrected_elevation"] < d["corrected_interval"][1]


# ---------------------------------------------------------------- pages ported from the ML prototype (EDA, Datasets, Ask, Elevation Correction)
def test_eda_groups_and_features(client):
    g = client.get("/api/eda/groups").json()
    assert "terrain" in g and "target" in g
    f = client.get("/api/eda/features/terrain").json()
    assert "raw_z" in f["features"] and f["features"]["raw_z"]["full_name"]
    assert client.get("/api/eda/features/nope").status_code == 404


def test_eda_compute_script_writes_every_file(tmp_path, monkeypatch):
    import pandas as pd
    from ghats_dem import config
    from ghats_dem.maths import synthetic
    sys.path.insert(0, str(ROOT / "eda"))
    import compute_eda_page
    df, _ = synthetic.make_golden(3000)
    pq = tmp_path / "g.parquet"
    df.to_parquet(pq)
    monkeypatch.setattr(config, "EDA_PRECOMPUTED", tmp_path / "pre")
    monkeypatch.setattr(sys, "argv", ["x", "--golden", str(pq)])
    compute_eda_page.main()
    names = {p.name for p in (tmp_path / "pre").glob("*.json")}
    assert {"boxplot_stats.json", "histograms.json", "correlations_by_group.json", "correlation_with_target.json", "scatter_samples.json",
            "spatial_grid.json", "spatial_hexbin.json", "morans_scatter.json", "variogram.json"} <= names
    h = json.load(open(tmp_path / "pre" / "histograms.json"))["raw_z"]
    assert len(h["counts"]) == 40 and len(h["bin_edges"]) == 41


def test_datasets_listing(client):
    rows = client.get("/api/datasets").json()
    assert len(rows) >= 10 and all({"id", "name", "status", "sizeGB", "boundingBox"} <= set(r) for r in rows)
    assert all(r["boundingBox"] == "76.2, 8.0, 80.4, 13.6" for r in rows)
    assert client.get("/api/datasets/icesat2-atl08").json()["id"] == "icesat2-atl08"
    assert client.get("/api/datasets/nope").status_code == 404


def test_ask_schema_question_needs_no_llm_and_empty_is_400(client):
    r = client.post("/api/ask", json={"question": "list all groups"}).json()
    assert "schema-metadata" in r["provider"] and "Terrain shape" in r["answer"]
    assert client.post("/api/ask", json={"question": "  "}).status_code == 400


def test_sql_safety_layer_rejects_writes():
    import duckdb_service
    for bad in ("DROP TABLE golden_dataset", "DELETE FROM golden_dataset", "SELECT 1; DROP TABLE x"):
        with pytest.raises(duckdb_service.UnsafeSQLError):
            duckdb_service.validate_sql(bad)


def test_dem_comparison_and_error_points(client, tmp_path, monkeypatch):
    import numpy as np
    import pandas as pd
    import rasterio
    from rasterio.transform import from_origin
    from ghats_dem import config
    from ghats_dem.maths import synthetic
    from ghats_dem.serve.engine import MathsEngine
    import apply_correction_tile as A
    import dem_routes, state
    assert client.get("/api/dem/comparison/2022").status_code == 404           # nothing applied yet
    e = MathsEngine.load(state.MODEL_PATH)
    names = list(dict.fromkeys(["raw_z", "slope_deg"] + e.feature_order()))
    (tmp_path / "features").mkdir()
    rng = np.random.default_rng(0)
    with rasterio.open(tmp_path / "features" / "features_N10E078.tif", "w", driver="GTiff", height=120, width=120, count=len(names), dtype="float32",
                       crs="EPSG:4326", transform=from_origin(78.0, 11.0, 1 / 120, 1 / 120)) as d:
        for i, n in enumerate(names, 1):
            d.write((120 + 30 * np.sin(np.arange(120) / 15)[None, :] * np.ones((120, 1)) if n == "raw_z" else e.medians.get(n, 0) + rng.normal(0, .1, (120, 120))).astype("float32"), i)
            d.set_band_description(i, n)
    monkeypatch.setattr(config, "DATA_INTERIM", tmp_path)
    out = tmp_path / "corrected_rasters"
    s = A.apply_tile(e, "N10E078", 2, out)
    assert s["pixels_corrected"] == 60 * 60
    monkeypatch.setattr(dem_routes, "RASTERS", out)
    monkeypatch.setattr(dem_routes, "PNG", out / "png")
    c = client.get("/api/dem/comparison/2022").json()
    assert c["tile"] == "N10E078" and c["bounds"]["west"] == 78.0
    png = client.get(c["corrected_dem_url"].replace("http://testserver", "")).content
    assert png[:4] == b"\x89PNG"
    assert client.get("/api/dem/image/difference/N10E078.png").status_code == 200
    assert client.get("/api/dem/image/confidence/N10E078.png").status_code == 200
    df, _ = synthetic.make_golden(9000)                                           # same frame the fixture's run was made from (fixed seed)
    pq = tmp_path / "golden.parquet"
    df.to_parquet(pq)
    monkeypatch.setattr(config, "GOLDEN_DATASET", pq)
    dem_routes._oof.cache_clear()
    ep = client.get("/api/dem/error-points/2022?sample_size=100").json()
    assert len(ep["points"]) == 100 and "→" in ep["avg_correction_m"] and ep["technique"]
