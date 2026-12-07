"""datum_rk: second-DEM difference + smooth datum tilt + terrain/vegetation, label-noise weighted, then kriging of the leftovers.
Synthetic world with a KNOWN structure: the CartoDEM error is 0.6 x (real disagreement between the two DEMs); the Copernicus height also carries a smooth geoid tilt.
"""
import numpy as np
import pandas as pd
import pytest

from ghats_dem.maths.model import EXTRA_DEMS, FX_GROUP, MathModel, fusion_frame, label_noise_weights, raw_inputs


def _world(n=3000, seed=0):
    r = np.random.default_rng(seed)
    lon, lat = r.uniform(77.0, 80.0, n), r.uniform(9.0, 13.0, n)
    raw = r.uniform(0, 200, n)
    dis = r.normal(0, 1.6, n)                                    # real disagreement between the two DEMs
    tilt = -93.0 + 0.9 * (lon - 78.5) - 1.4 * (lat - 11.0)        # smooth geoid/datum surface hidden inside cop_z - raw_z
    err = 0.6 * dis - 1.5 + r.normal(0, 0.5, n)
    return pd.DataFrame({"longitude": lon, "latitude": lat, "raw_z": raw, "cop_z": raw + (-tilt) + dis,
                         "tan_slope": r.uniform(0.001, 0.05, n), "tri": r.uniform(0.2, 3, n), "wc_tree_frac": r.uniform(0, 1, n),
                         "canopy_h": r.uniform(0, 15, n), "ndvi": r.uniform(0, 0.8, n), "h_te_uncertainty": r.uniform(0.1, 2.0, n), "elevation_error_signed": err})


def test_fusion_frame_columns_and_groups():
    f = fusion_frame(_world(50))
    assert list(f.columns) == [c for c in FX_GROUP if c not in EXTRA_DEMS]     # no extra DEM columns in this frame
    assert np.isfinite(f["fx_cm"]).all()


def test_noise_weights_downweight_noisy_points():
    w = label_noise_weights(pd.DataFrame({"h_te_uncertainty": [0.1, 0.5, 3.0]}))
    assert w[0] > w[1] > w[2] and np.all(w >= 0.1) and np.all(w <= 10)
    assert np.all(label_noise_weights(pd.DataFrame({"x": [1, 2]})) == 1)


def test_datum_rk_learns_the_structure_and_parts_add_up():
    d = _world()
    tr, te = d.iloc[:2200].reset_index(drop=True), d.iloc[2200:].reset_index(drop=True)
    m = MathModel("datum_rk", intervals=False).fit(tr)
    p = m.predict(te)
    y = te["elevation_error_signed"].to_numpy()
    r2 = 1 - ((y - p) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    assert r2 > 0.55, r2                                         # known ceiling is about 0.6 x var(dis) / var(err) = 0.8
    parts = m.contributions(te)
    assert np.allclose(parts.sum(axis=1).to_numpy(), p)
    assert "two_dems_features" in parts and "datum_features" in parts


def test_datum_rk_needs_a_second_dem():
    d = _world(300).drop(columns=["cop_z"])
    with pytest.raises(ValueError):
        MathModel("datum_rk", intervals=False).fit(d)


def test_extra_dems_are_used_when_present_and_ignored_when_absent():
    d = _world()
    d["fab_z"] = d["raw_z"] + (d["elevation_error_signed"] + 1.5) * 0.8 + np.random.default_rng(1).normal(0, 0.4, len(d))
    tr, te = d.iloc[:2200].reset_index(drop=True), d.iloc[2200:].reset_index(drop=True)
    m = MathModel("datum_rk", intervals=False).fit(tr)
    assert "fx_fab" in m.prep["cols"] and "fab_z" in raw_inputs(m.prep["cols"])
    p_with = m.predict(te)
    p_miss = m.predict(te.drop(columns=["fab_z"]))                 # a map click without that map: filled with the training median, still works
    assert np.isfinite(p_miss).all()
    y = te["elevation_error_signed"].to_numpy()
    r2 = lambda p: 1 - ((y - p) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    assert r2(p_with) > r2(p_miss)
    m0 = MathModel("datum_rk", intervals=False).fit(tr.drop(columns=["fab_z"]))
    assert "fx_fab" not in m0.prep["cols"]
