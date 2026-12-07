"""The position-aware Maths techniques: they fit, predict, and their additive parts add up exactly to the prediction."""
import numpy as np
import pytest

from ghats_dem.maths import synthetic
from ghats_dem.maths.model import MathModel, XY_MODELS


@pytest.fixture(scope="module")
def data():
    df, _ = synthetic.make_golden(6000)
    return df.iloc[:4500], df.iloc[4500:]


@pytest.mark.parametrize("t", XY_MODELS)
def test_fit_predict_and_parts_sum(data, t):
    tr, te = data
    m = MathModel(t, max_train=3000, intervals=False, max_krig=2000).fit(tr)
    p = m.predict(te)
    assert np.isfinite(p).all() and len(p) == len(te)
    assert np.allclose(m.contributions(te).sum(axis=1), p)
    assert np.sqrt(np.mean((te["elevation_error_signed"].to_numpy() - p) ** 2)) < np.std(te["elevation_error_signed"]) * 1.2


def test_additive_splits_into_feature_and_spatial_surface(data):
    tr, te = data
    m = MathModel("additive_xy", max_train=3000, intervals=False).fit(tr)
    assert {"baseline", "feature_surface", "spatial_surface"} <= set(m.contributions(te).columns)
