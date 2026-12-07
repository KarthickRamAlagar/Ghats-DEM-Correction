"""A map click reaches the engine without AW3D30 / NASADEM / FABDEM (the feature rasters do not carry them).
The engine must read them from the cached tiles, or fall back to the typical DIFFERENCE to CartoDEM: never to the typical height."""
import numpy as np
import pandas as pd
import pytest

from ghats_dem.maths.model import MathModel, raw_inputs
from ghats_dem.serve import engine as E
from ghats_dem.serve import extra_dems

from test_datum_rk import _world


@pytest.fixture(scope="module")
def eng():
    d = _world(3000)
    r = np.random.default_rng(5)
    d["aw_z"] = d["cop_z"] + r.normal(0, 1.2, len(d))
    d["nasa_z"] = d["cop_z"] + r.normal(0, 1.5, len(d))
    m = MathModel("datum_rk", intervals=False).fit(d)
    cols = raw_inputs(list(m.prep["cols"]))
    num = d[[c for c in dict.fromkeys(cols + E.CORE_COLS) if c in d]].apply(pd.to_numeric, errors="coerce")
    art = {"model": m, "technique": "datum_rk", "version": "t", "created_utc": "x", "n_train": len(d), "n_rows_available": len(d), "feature_cols": cols,
           "medians": {c: float(num[c].median()) for c in num}, "quantiles": {c: (float(num[c].quantile(.005)), float(num[c].quantile(.995))) for c in cols if c in num},
           "validated": {"rmse": 0.8, "mae": None, "raw_rmse": 2.2, "improvement_pct": 60, "source": "t"}, "centre": {"latitude": 11.0, "longitude": 78.5}, "info": {}, "region": "x"}
    return E.MathsEngine(art), d


def _vals(raw):
    return {"raw_z": raw, "cop_z": raw + 93.0, "tan_slope": 0.02, "tri": 1.0, "wc_tree_frac": 0.3, "canopy_h": 5.0, "ndvi": 0.5}


def test_missing_extra_maps_use_neutral_difference_not_median_height(eng, monkeypatch, tmp_path):
    e, d = eng
    monkeypatch.setattr(extra_dems, "_cache_dir", lambda src: tmp_path / src)          # empty cache: nothing to read
    hill = _vals(1292.0)                                                                  # a hill point, far above the median height
    full = dict(hill, aw_z=1292.0 + 93.4, nasa_z=1292.0 + 92.7)
    p_full = e.correct(full, 11.78, 78.9)["predicted_error"]
    p_miss = e.correct(hill, 11.78, 78.9)["predicted_error"]
    assert abs(p_miss - p_full) < 1.0, (p_miss, p_full)                                   # with the old median-height fill this was tens of metres off
    old = dict(hill, aw_z=e.medians["aw_z"], nasa_z=e.medians["nasa_z"])
    assert abs(e.correct(old, 11.78, 78.9)["predicted_error"] - p_full) > abs(p_miss - p_full) + 0.5     # the old fill was clearly worse (documents the bug)


def test_sample_point_reads_tile_and_returns_none_when_unavailable(monkeypatch, tmp_path):
    rasterio = pytest.importorskip("rasterio")
    from rasterio.transform import from_origin
    monkeypatch.setattr(extra_dems, "_cache_dir", lambda src: tmp_path / src)
    (tmp_path / "aw").mkdir()
    arr = np.full((3601, 3601), 1385, dtype="int16")
    arr[0:50, 0:50] = -32768
    with rasterio.open(tmp_path / "aw" / "ALPSMLC30_N011E078_DSM.tif", "w", driver="GTiff", height=3601, width=3601, count=1, dtype="int16",
                       crs="EPSG:4326", transform=from_origin(77.99986, 12.00014, 1 / 3600, 1 / 3600), nodata=-32768) as w:
        w.write(arr, 1)
    assert extra_dems.sample_point("aw_z", 11.78, 78.9) == pytest.approx(1385.0)
    assert extra_dems.sample_point("aw_z", 12.0 - 5 / 3600, 78.0 + 5 / 3600) is None     # void corner
    assert extra_dems.sample_point("nasa_z", 11.78, 78.9) is None                          # no tile on disk
    assert extra_dems.sample_point("aw_z", 5.0, 70.0) is None
    assert extra_dems.sample_point("raw_z", 11.78, 78.9) is None                           # not an extra map
