import numpy as np
import pandas as pd
import pytest

from ghats_dem import eda_stats as E


def test_target_summary_known_values():
    s = E.target_summary([-2.0, -1.0, 0.0, 1.0, 2.0, np.nan])
    assert s["n"] == 5 and s["mean"] == 0 and s["median"] == 0 and s["rmse"] == pytest.approx(np.sqrt(2))
    assert s["mae"] == pytest.approx(1.2) and s["nmad"] == pytest.approx(1.4826) and s["le90"] == pytest.approx(2.0)
    assert E.target_summary([np.nan])["n"] == 0


def test_nmad_is_robust_to_one_wild_outlier():
    e = np.r_[np.random.default_rng(0).normal(0, 1, 1000), 1e4]
    s = E.target_summary(e)
    assert s["nmad"] == pytest.approx(1.0, abs=0.15) and s["rmse"] > 100


def test_binned_error_and_histogram():
    df = pd.DataFrame({"slope": [1, 1, 6, 6, 40], "e": [1.0, 3.0, -2.0, -2.0, 10.0]})
    b = E.binned_error(df, "slope", [0, 5, 10, 90], "e")
    assert [x["n"] for x in b] == [2, 2, 1] and b[0]["median"] == 2.0 and b[1]["median"] == -2.0
    h = E.histogram([0, 1, 2, 100], 4, clip=(0, 4))
    assert sum(h["counts"]) == 4 and len(h["edges"]) == 5


def test_correlation_vif_pca_on_collinear_features():
    rng = np.random.default_rng(1)
    a = rng.normal(size=2000); b = a + rng.normal(0, 0.05, 2000); c = rng.normal(size=2000)
    df = pd.DataFrame({"a": a, "b": b, "c": c, "y": 2 * a + rng.normal(0, 0.1, 2000)})
    cor = E.correlations(df, ["a", "b", "c"], "y")
    assert cor[0]["feature"] in ("a", "b") and cor[-1]["feature"] == "c" and abs(cor[0]["pearson"]) > 0.95
    v = {r["feature"]: r["vif"] for r in E.vif(df, ["a", "b", "c"])}
    assert v["a"] > 100 and v["b"] > 100 and v["c"] < 1.1
    p = E.pca_svd(df, ["a", "b", "c"])
    assert p["components_to_95pct"] == 2 and p["explained_ratio"][0] > 0.6
    assert E.vif(df.assign(d=df["a"]), ["a", "d"])[0]["vif"] > 1e6          # exact duplicate stays finite, huge
    assert np.isfinite(E.vif(df.assign(d=df["a"]), ["a", "d"])[0]["vif"])


def test_variogram_recovers_known_exponential_model():
    """Simulate a Gaussian field with an exponential covariance (range parameter 15 km) and fit it back."""
    rng = np.random.default_rng(3)
    n = 1200
    xy = rng.uniform(0, 80, (n, 2))
    d = np.sqrt(((xy[:, None] - xy[None]) ** 2).sum(-1))
    cov = 4.0 * np.exp(-d / 15.0) + 0.25 * np.eye(n)                  # sill 4 m^2, nugget 0.25 m^2
    v = np.linalg.cholesky(cov + 1e-9 * np.eye(n)) @ rng.standard_normal(n)
    vg = E.empirical_variogram(xy[:, 0], xy[:, 1], v, n_bins=20, max_lag_km=40, subsample=1200)
    fit = E.fit_exponential_variogram(vg["lags_km"], vg["gamma"], vg["counts"])
    assert fit["ok"] and 8 < fit["range_param_km"] < 30 and fit["partial_sill"] == pytest.approx(4.0, rel=0.5)
    assert fit["practical_range_km"] == pytest.approx(3 * fit["range_param_km"])


def test_variogram_degenerate_inputs():
    assert E.empirical_variogram([1, 2], [1, 2], [1, 2])["lags_km"] == []
    assert E.fit_exponential_variogram([1.0], [1.0], [10])["ok"] is False


def test_grid_aggregate_and_missingness():
    df = pd.DataFrame({"longitude": [76.01] * 6 + [77.5], "latitude": [11.01] * 6 + [8.0], "e": [1, 2, 3, 4, 5, 6, 99.0], "x": [1, np.nan, 3, 4, 5, 6, 7]})
    cells = E.grid_aggregate(df, "e", 0.05, min_n=5)
    assert len(cells) == 1 and cells[0]["n"] == 6 and cells[0]["median"] == 3.5
    assert E.missingness(df, ["x"])[0]["missing_fraction"] == pytest.approx(1 / 7)
