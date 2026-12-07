"""Maths engine tests on synthetic data with KNOWN truth (no real data, no network)."""
import numpy as np
import pytest

from ghats_dem.maths import baselines, bootstrap, conformal, huber, kernel, kriging, lasso, linalg, lm, metrics, model, physics, ridge, selection, synthetic


@pytest.fixture(scope="module")
def lin():
    rng = np.random.default_rng(1)
    n = 4000
    X = rng.normal(size=(n, 6))
    beta = np.array([2.0, 0, -1.0, 0, 0, 0.5])
    return X, X @ beta + 3 + rng.normal(size=n) * 0.5, beta


def test_cholesky_solves_and_adds_jitter_only_when_needed():
    A = np.array([[4.0, 1.0], [1.0, 3.0]])
    x, j = linalg.cholesky_solve(A, np.array([1.0, 2.0]))
    assert np.allclose(A @ x, [1, 2]) and j == 0.0
    S = np.ones((3, 3))                                                  # singular
    x, j = linalg.cholesky_solve(S, np.ones(3))
    assert np.isfinite(x).all()


def test_ridge_four_solvers_agree(lin):
    X, y, _ = lin
    a = ridge.ridge_fit(X, y, 0.01, method="cholesky")["coef"]
    b = ridge.ridge_fit(X, y, 0.01, method="svd")["coef"]
    g = ridge.gradient_descent(X, y, 0.01)
    nw = ridge.newton(X, y, 0.01)
    assert np.allclose(a, b, atol=1e-9)
    assert np.allclose(g["coef"], a, atol=1e-5) and g["converged"]
    assert np.allclose(nw["coef"], a, atol=1e-9) and len(nw["history"]) <= 3        # a quadratic: Newton lands in one step
    path = ridge.ridge_path(X, y, [0.01, 1.0])
    assert np.allclose(path[0], a, atol=1e-9)


def test_ridge_recovers_truth_and_shrinks_with_lambda(lin):
    X, y, beta = lin
    assert np.allclose(ridge.ridge_fit(X, y, 1e-8)["coef"], beta, atol=0.05)
    assert np.linalg.norm(ridge.ridge_fit(X, y, 10.0)["coef"]) < np.linalg.norm(ridge.ridge_fit(X, y, 0.01)["coef"])


def test_huber_resists_outliers_where_ridge_does_not(lin):
    X, y, beta = lin
    rng = np.random.default_rng(2)
    yb = y.copy()
    bad = rng.random(len(y)) < 0.08
    yb[bad] += 40
    r = ridge.ridge_fit(X, yb, 1e-6)["coef"]
    h = huber.huber_fit(X, yb, 1e-6)
    assert np.abs(h["coef"] - beta).max() < np.abs(r - beta).max() / 3
    assert h["info"]["converged"]


def test_lasso_finds_the_true_support(lin):
    X, y, beta = lin
    f = lasso.lasso_fit(X, y, 0.08)
    assert set(np.where(np.abs(f["coef"]) > 1e-9)[0]) == {0, 2, 5}
    p = lasso.lasso_path(X, y)
    assert p["n_nonzero"][0] == 0 and p["n_nonzero"][-1] >= 3


def test_levenberg_marquardt_exponential_fit_and_bounds():
    t = np.linspace(0, 3, 60)
    y = 2.5 * np.exp(-1.3 * t)
    r = lm.levenberg_marquardt(lambda p: p[0] * np.exp(-p[1] * t) - y, lambda p: np.column_stack([np.exp(-p[1] * t), -p[0] * t * np.exp(-p[1] * t)]), np.array([1.0, 0.5]))
    assert r.converged and np.allclose(r.x, [2.5, 1.3], atol=1e-6)
    rb = lm.levenberg_marquardt(lambda p: p[0] * np.exp(-p[1] * t) - y, lambda p: np.column_stack([np.exp(-p[1] * t), -p[0] * t * np.exp(-p[1] * t)]), np.array([1.0, 0.5]), bounds=([0, 0], [2.0, 5.0]))
    assert rb.x[0] <= 2.0 + 1e-12


def test_physics_recovers_shift_canopy_and_noise():
    df, _ = synthetic.make_golden(20000, 3, field_amp=0.0, ndvi_coef=0.0)     # no confounders: the physics terms are all there is
    gx, gy, hc, ts = df["grad_east"], df["grad_north"], df["canopy_h"], df["tan_slope"]
    f = physics.fit_physics(gx.to_numpy(), gy.to_numpy(), hc.to_numpy(), ts.to_numpy(), df["elevation_error_signed"].to_numpy())
    T = synthetic.TRUTH
    p = f.params
    assert abs(p["dx_m"] - T["dx_m"]) < 0.25 and abs(p["dy_m"] - T["dy_m"]) < 0.25 and abs(p["dz_m"] - T["dz_m"]) < 0.25
    assert abs(p["canopy_f"] - T["canopy_f"]) < 0.05 and 0 <= p["canopy_f"] <= 1
    assert abs(f.noise["a"] - T["noise_a"]) < 0.35 and abs(f.noise["b"] - T["noise_b"]) < 1.0
    assert f.checks["polar_dx_diff_m"] < 1e-6 and f.checks["polar_converged"]            # (a, b, c) polar form reaches the same optimum


def test_canopy_fraction_stays_within_bounds_when_truth_is_outside():
    rng = np.random.default_rng(0)
    n = 3000
    hc = rng.uniform(0, 20, n)
    z = np.zeros(n)
    f = physics.fit_physics(z + rng.normal(size=n) * 0.1, z + rng.normal(size=n) * 0.1, hc, rng.uniform(0, 1, n), -1.7 * hc + rng.normal(size=n) * 0.2)   # f_true = 1.7 > 1
    assert f.params["canopy_f"] == pytest.approx(1.0, abs=1e-9)


def test_variogram_and_kriging_recover_a_smooth_field():
    rng = np.random.default_rng(4)
    xy = rng.uniform(0, 80, (2500, 2))
    z = 2 * np.sin(xy[:, 0] / 12) + np.cos(xy[:, 1] / 15) + rng.normal(size=2500) * 0.2
    vg = kriging.fit_variogram(kriging.empirical_variogram(xy, z - z.mean(), 50))
    assert vg["nugget"] < 0.5 * (vg["nugget"] + vg["psill"]) and vg["range_km"] > 10
    tr, te = slice(0, 2000), slice(2000, None)
    pred, var = kriging.ordinary_kriging(xy[tr], z[tr] - z[tr].mean(), xy[te], vg)
    assert np.sqrt(np.mean((pred + z[tr].mean() - z[te]) ** 2)) < 0.45 * z[te].std()
    assert (var >= 0).all()


def test_nystrom_kernel_ridge_learns_a_nonlinear_function():
    rng = np.random.default_rng(5)
    X = rng.uniform(-3, 3, (3000, 2))
    y = np.sin(X[:, 0]) * np.cos(X[:, 1]) + rng.normal(size=3000) * 0.05
    m = kernel.NystromKRR(lam=1e-3, n_landmarks=200, gamma_factor=8.0).fit(X[:2400], y[:2400])
    assert np.sqrt(np.mean((m.predict(X[2400:]) - y[2400:]) ** 2)) < 0.15


def test_conformal_coverage_is_close_to_target():
    rng = np.random.default_rng(6)
    n = 20000
    slope = rng.uniform(0, 30, n)
    rough = rng.uniform(0, 50, n)
    res = rng.normal(size=n) * (0.5 + 0.1 * slope)
    c = conformal.GroupConformal(alpha=0.10).fit(slope[:10000], rough[:10000], res[:10000])
    hw = c.half_width(slope[10000:], rough[10000:])
    cov = np.mean(np.abs(res[10000:]) <= hw)
    assert 0.87 < cov < 0.93
    steep, flat = c.half_width(np.array([25.0]), np.array([10.0])), c.half_width(np.array([1.0]), np.array([10.0]))
    assert steep > flat                                              # wider intervals where the terrain is steep


def test_baselines_exact_on_training_points_and_clipped_when_extrapolating():
    rng = np.random.default_rng(7)
    xy = rng.uniform(0, 50, (400, 2))
    e = np.sin(xy[:, 0] / 10)
    for n in ("linear", "cubic", "nearest"):
        assert np.allclose(baselines.predict_baseline(n, xy, e, xy[:20]), e[:20], atol=1e-6)
    far = rng.uniform(200, 300, (30, 2))
    m = model.MathModel("spline", intervals=False).fit(__import__("pandas").DataFrame({"latitude": 11 + xy[:, 1] / 111, "longitude": 78 + xy[:, 0] / 111, "elevation_error_signed": e}))
    p = m.predict(__import__("pandas").DataFrame({"latitude": 11 + far[:, 1] / 111, "longitude": 78 + far[:, 0] / 111}))
    assert np.abs(p).max() <= 1.0 + 1e-9


def test_metrics_known_values():
    t = np.array([1.0, -1.0, 2.0, -2.0])
    s = metrics.summarise(t, np.zeros(4))
    assert s["rmse"] == pytest.approx(np.sqrt(2.5)) and s["bias"] == 0 and s["rmse_reduction_pct"] == 0
    s2 = metrics.summarise(t, t)
    assert s2["rmse"] == 0 and s2["rmse_reduction_pct"] == 100 and s2["r2"] == 1
    assert metrics.nmad(np.array([0, 0, 0, 0, 100.0])) == 0


def test_holm_and_bootstrap():
    assert np.allclose(bootstrap.holm(np.array([0.01, 0.04, 0.03])), [0.03, 0.06, 0.06])
    rng = np.random.default_rng(8)
    nb = 200
    n = np.full(nb, 20.0)
    good, bad = rng.normal(1.0, 0.1, nb) * n, rng.normal(2.0, 0.1, nb) * n
    out = bootstrap.paired_bootstrap(n, {"ref": bad, "new": good}, "ref", 400)
    r = out.set_index("technique").loc["new"]
    assert r["delta_vs_reference"] < 0 and r["significantly_better"]


def test_inner_folds_have_no_buffer_violations():
    df, _ = synthetic.make_golden(6000, 9)
    from ghats_dem.geo import sinusoidal_km
    from ghats_dem.splits import block_ids
    x, y = sinusoidal_km(df.longitude.to_numpy(), df.latitude.to_numpy())
    xy = np.column_stack([x, y])
    bx, by = block_ids(df.longitude.to_numpy(), df.latitude.to_numpy(), 10.0)
    from scipy.spatial import cKDTree
    for tr, va in selection.inner_block_folds(xy, np.column_stack([bx, by]), 4, 5.0):
        assert set(tr).isdisjoint(va)
        d, _ = cKDTree(xy[va]).query(xy[tr], k=1)
        assert d.min() >= 5.0


def test_feature_screening_drops_forbidden_and_collinear_columns():
    df, _ = synthetic.make_golden(5000, 10)
    cols = selection.candidate_columns(df)
    assert "h_canopy" not in cols and "h_te_uncertainty" not in cols and "n_te_photons" not in cols and "elevation_ref" not in cols
    m = model.MathModel("ridge", intervals=False).fit(df)
    kept = m.diag["features"]["kept"]
    assert not ({"band_B04", "noise_c"} <= set(kept))                      # one of the near-duplicate pair is removed


@pytest.mark.parametrize("technique", model.TECHNIQUES)
def test_every_technique_fits_predicts_and_contributions_sum_exactly(technique):
    df, sp = synthetic.make_golden(6000, 11)
    tr, te = df[sp.strip_id.to_numpy() <= 2], df[sp.strip_id.to_numpy() == 4]
    m = model.MathModel(technique, max_train=3000, max_krig=3000).fit(tr)
    p = m.predict(te)
    assert p.shape == (len(te),) and np.isfinite(p).all()
    assert np.allclose(m.contributions(te).sum(axis=1), p, atol=1e-8)
    pp, hw = m.predict_interval(te)
    assert np.allclose(pp, p) and (hw > 0).all()


def test_model_ranking_on_synthetic_truth():
    df, sp = synthetic.make_golden(12000, 12)
    tr, te = df[sp.strip_id.to_numpy() <= 2], df[sp.strip_id.to_numpy() == 4]
    r = {t: metrics.summarise(te.elevation_error_signed, model.MathModel(t, intervals=False).fit(tr).predict(te))["rmse"] for t in ("raw", "median_shift", "nuth_kaab", "physics", "ridge", "physics_ridge")}
    assert r["physics"] < 0.6 * r["raw"]                              # the canopy and noise structure is what matters
    assert r["physics"] < r["nuth_kaab"]                             # canopy term adds real skill
    assert r["physics_ridge"] <= r["physics"] + 0.02


def test_no_leakage_of_forbidden_columns_into_predictions():
    df, sp = synthetic.make_golden(5000, 13)
    tr, te = df[sp.strip_id.to_numpy() <= 2], df[sp.strip_id.to_numpy() == 4]
    p1 = model.MathModel("ridge", intervals=False).fit(tr).predict(te)
    te2 = te.copy()
    te2["elevation_ref"], te2["h_canopy"], te2["h_te_uncertainty"] = 0.0, 0.0, 0.0           # ICESat-2-derived columns, changed to garbage
    te2[model.TARGET] = 123.0
    p2 = model.MathModel("ridge", intervals=False).fit(tr).predict(te2)
    assert np.allclose(p1, p2)


def test_kriging_shrink_switches_kriging_off_when_there_is_no_spatial_signal():
    df, sp = synthetic.make_golden(8000, 14, field_amp=0.0)
    tr = df[sp.strip_id.to_numpy() <= 2]
    m = model.MathModel("reg_kriging", intervals=False).fit(tr)
    assert m.diag["kriging_shrink"] < 0.5


def test_kriging_helps_when_the_error_has_a_real_spatial_field():
    df, sp = synthetic.make_golden(15000, 15, field_amp=4.0)
    s = sp.strip_id.to_numpy()
    tr, te = df[(s == 0) | (s == 1) | (s == 3)], df[s == 2]                  # test strip sits BETWEEN training strips
    a = metrics.summarise(te[model.TARGET], model.MathModel("physics_ridge", intervals=False).fit(tr).predict(te))["rmse"]
    b = metrics.summarise(te[model.TARGET], model.MathModel("reg_kriging", intervals=False).fit(tr).predict(te))["rmse"]
    assert b <= a + 1e-6


def test_hills_plains_transfer_masks_have_data_and_no_overlap():
    from ghats_dem import config
    from ghats_dem.maths import cv
    df, sp = synthetic.make_golden(20000, 16)
    for d in ("plains_to_hills", "hills_to_plains"):
        tr, te = cv.transfer_masks(df, sp, 300.0, 5.0, d)
        assert tr.sum() > 500 and te.sum() > 500 and not (tr & te).any() and not (tr & sp.is_frozen.to_numpy()).any()
