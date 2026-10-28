import numpy as np
import pandas as pd
import pytest

from ghats_dem import config, splits as S
from ghats_dem.geo import sinusoidal_km
from ghats_dem.processing import quality as Q


def _df(n=4000, seed=0):
    rng = np.random.default_rng(seed)
    # western points along the corridor 77.0-77.5 E, 8-21 N
    lat = rng.uniform(8.0, 21.0, n); lon = rng.uniform(73.5, 77.5, n)
    return pd.DataFrame({"latitude": lat, "longitude": lon, "region": "western_ghats",
                         "slope_deg": rng.gamma(2.0, 4.0, n) + 2 * (lat > 18)})


def test_lat_strips_cover_range_and_are_ordered():
    sid = S.lat_strip_ids([8.0, 10.7, 10.9, 21.8], 8.0, 21.8, 5)
    assert list(sid) == [0, 0, 1, 4]            # strip width is 2.76 deg
    assert S.lat_strip_ids(np.linspace(8, 21.8, 1000), 8.0, 21.8, 5).tolist() == sorted(S.lat_strip_ids(np.linspace(8, 21.8, 1000), 8.0, 21.8, 5).tolist())


def test_blocks_are_about_block_km_wide():
    lon = np.array([76.0, 76.0]); lat = np.array([11.0, 11.0 + 10.0 / 110.6])
    bx, by = S.block_ids(lon, lat, 10.0)
    assert by[1] - by[0] in (0, 1)
    x0, _ = sinusoidal_km(76.0, 11.0); x1, _ = sinusoidal_km(76.0 + 10.0 / 109.2, 11.0)
    assert (x1 - x0) == pytest.approx(10.0, rel=0.02)


def test_frozen_strip_rule_is_deterministic_and_picks_median_like_strip():
    sid = np.repeat([0, 1, 2, 3, 4], 100)
    slope = np.concatenate([np.full(100, v) for v in (2.0, 10.0, 9.0, 20.0, 30.0)])
    # strip medians 2,10,9,20,30; overall median 10; gaps 8,0,1,10,20 -> strip 1
    assert S.choose_frozen_strip(sid, slope) == 1
    assert S.choose_frozen_strip(sid, slope) == S.choose_frozen_strip(sid, slope)
    with pytest.raises(ValueError):
        S.choose_frozen_strip(sid, slope, rule="made_up")


def test_make_splits_and_masks_have_no_leakage():
    df = _df(); sp = S.make_splits(df)
    assert set(sp["strip_id"].unique()) == {0, 1, 2, 3, 4}
    fz = int(sp["frozen_strip_of_region"].iloc[0])
    assert sp.loc[sp["is_frozen"], "strip_id"].eq(fz).all()
    test_strip = 0 if fz != 0 else 1
    train, test = S.cv_masks(df, sp, "western_ghats", test_strip, buffer_km=5.0)
    assert train.any() and test.any() and not (train & test).any()
    assert not train[sp["is_frozen"].to_numpy()].any() and not test[sp["is_frozen"].to_numpy()].any()
    # buffer guarantee: nearest train point to any test point is farther than 5 km
    x, y = sinusoidal_km(df["longitude"].to_numpy(), df["latitude"].to_numpy())
    from scipy.spatial import cKDTree
    d, _ = cKDTree(np.c_[x[test], y[test]]).query(np.c_[x[train], y[train]], k=1)
    assert d.min() >= 5.0


def test_frozen_and_cross_region_masks():
    df = _df(); sp = S.make_splits(df)
    tr, te = S.frozen_masks(df, sp, "western_ghats", 5.0)
    assert te.sum() == sp["is_frozen"].sum() and not (tr & te).any()
    df2 = pd.concat([df, df.assign(region="eastern_ghats")], ignore_index=True)
    sp2 = S.make_splits(df2)
    a, b = S.cross_region_masks(sp2, "western_ghats", "eastern_ghats")
    assert not (a & b).any() and a.any() and b.any()


def test_buffer_exclusion_basic():
    train = np.array([[0.0, 0.0], [3.0, 0.0], [10.0, 0.0]]); test = np.array([[0.0, 1.0]])
    assert S.buffer_exclusion(train, test, 5.0).tolist() == [True, True, False]
    assert S.buffer_exclusion(train, np.empty((0, 2)), 5.0).tolist() == [False, False, False]


def _pts():
    return pd.DataFrame({
        "elevation_ref": [100.0, 5000.0, 200.0, 300.0, 400.0, 500.0],
        "terrain_flg": [0, 0, 1, 0, 0, 0], "h_te_uncertainty": [1.0, 1.0, 1.0, 50.0, 2.0, 2.0],
        "n_te_photons": [100, 100, 100, 100, 10, 100], "beam_strength": ["strong"] * 5 + ["weak"],
        "layer_flag": [0] * 6})


def test_point_filters_apply_in_order_and_report():
    kept, steps = Q.apply_point_filters(_pts())
    assert kept["elevation_ref"].tolist() == [100.0]
    assert [s["filter"] for s in steps][0] == "elevation range" and steps[-1]["remaining"] == 1
    assert sum(s["removed"] for s in steps) == 5


def test_filters_skip_when_field_missing():
    df = _pts().assign(h_te_uncertainty=np.nan, beam_strength="unknown")
    _, steps = Q.apply_point_filters(df)
    inactive = {s["filter"] for s in steps if not s["active"]}
    assert {"h_te_uncertainty", "strong beams only", "layer_flag == 0"} <= inactive


def test_audit_and_outlier_flag_and_datum_check():
    t = config.TARGET_COLUMN
    rng = np.random.default_rng(3)
    df = pd.DataFrame({t: np.r_[rng.normal(0, 4, 500), [400.0]], "h_te_uncertainty": rng.uniform(0, 15, 501),
                       "tile_id": ["N11E076"] * 501, "region": "western_ghats", "source_year": 2022})
    assert Q.flag_gross_outliers(df).iloc[-1] and Q.flag_gross_outliers(df).sum() <= 10
    rep = Q.audit_dataset(df)
    assert rep["rows"] == 501 and rep["target"]["le90_empirical"] > 0 and rep["uncertainty_tiers"]
    shifted = df.assign(**{t: df[t] + 60.0})
    assert Q.datum_check_by_tile(shifted, 10.0)["suspect_datum"].all()
    assert not Q.datum_check_by_tile(df, 10.0)["suspect_datum"].any()
