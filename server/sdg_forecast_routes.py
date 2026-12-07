"""SDG future-prediction routes (read-only). Statistics on the 2019-2025 satellite flood record, tested on years the model has not seen.

  GET /api/sdg/forecast/outlook   district outlook: a range for a typical coming year (people, cropland, need) and the chance of any flooding
  GET /api/sdg/forecast/rain      does knowing how wet a season was help? leave-one-year-out test, then dry / typical / wet scenarios (flood areas)
  GET /api/sdg/forecast/place     river-flow climatology for a place (GloFAS history): flow reached once in 2, 5 and 20 years

These are scenarios drawn from a seven-year record, NOT flood warnings or weather forecasts. Every number is a range.
"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException

import sdg_routes as S

router = APIRouter(prefix="/api/sdg/forecast", tags=["sdg-forecast"])
QS = (0.1, 0.5, 0.9)
HALF_LIFE = 3.0
MIN_TRAIN = 3
CMD_RAIN = "uv run python etl/hazard/h05_rain_features.py"


# ---------------------------------------------------------------- models: each takes (years, values, target_year) -> (p10, p50, p90)
def wquant(v, w, q):
    v, w = np.asarray(v, float), np.asarray(w, float)
    o = np.argsort(v)
    v, w = v[o], w[o]
    c = (np.cumsum(w) - 0.5 * w) / w.sum()
    return float(np.interp(q, c, v))


def m_history(yrs, v, t):
    w = np.ones(len(v))
    return tuple(wquant(v, w, q) for q in QS)


def m_recent(yrs, v, t):
    w = 0.5 ** ((t - np.asarray(yrs, float)) / HALF_LIFE)
    return tuple(wquant(v, w, q) for q in QS)


def m_trend(yrs, v, t):
    y, x = np.log1p(np.asarray(v, float)), np.asarray(yrs, float)
    sl = float(np.median([(y[j] - y[i]) / (x[j] - x[i]) for i in range(len(x)) for j in range(i + 1, len(x))])) if len(x) > 2 else 0.0
    ic = float(np.median(y - sl * x))
    res = y - (sl * x + ic)
    mid = sl * t + ic
    r = [wquant(res, np.ones(len(res)), q) for q in QS]
    return tuple(max(0.0, float(np.expm1(mid + ri))) for ri in r)


MODELS = {"history": m_history, "recent_weighted": m_recent, "trend": m_trend}


def pinball(y, preds):
    return float(np.mean([max(q * (y - p), (q - 1) * (y - p)) for q, p in zip(QS, preds)]))


def beta_interval(k, n):
    """Chance of any flooding in a year: Jeffreys prior, 10th to 90th percentile."""
    try:
        from scipy.stats import beta
        b = beta(k + 0.5, n - k + 0.5)
        return float(b.ppf(0.1)), float(b.mean()), float(b.ppf(0.9))
    except Exception:  # noqa: BLE001
        p = (k + 0.5) / (n + 1)
        return None, p, None


def backtest(series: dict[str, tuple[list, list]]):
    """Forward test: train on earlier years, predict the next. Returns total pinball loss per model, and per-year wins over history."""
    loss = {m: 0.0 for m in MODELS}
    per_year = {m: {} for m in MODELS}
    n = 0
    for _, (yrs, v) in series.items():
        for i in range(MIN_TRAIN, len(yrs)):
            n += 1
            for m, f in MODELS.items():
                l_ = pinball(v[i], f(yrs[:i], v[:i], yrs[i]))
                loss[m] += l_
                per_year[m][yrs[i]] = per_year[m].get(yrs[i], 0.0) + l_
    wins = {m: sum(per_year[m][y] < per_year["history"][y] for y in per_year["history"]) for m in MODELS}
    return loss, wins, n, len(per_year["history"])


def pick_model(loss, wins, ntest_years):
    """The plain history is used unless another model has lower total loss AND beats history in more than half of the test years."""
    best, bl = "history", loss["history"]
    for m in MODELS:
        if m != "history" and loss[m] < bl and wins[m] > ntest_years / 2:
            best, bl = m, loss[m]
    return best


@lru_cache(maxsize=8)
def _outlook(st, bound: str, min_cover: float):
    d = pd.read_csv(S.HAZ / "district_exposure_by_year.csv")
    d = d[d["bound"] == bound]
    cov = S._table()[["district", "coverage"]]
    keep = set(cov[cov["coverage"] >= max(min_cover, 1e-9)]["district"])
    d = d[d["district"].isin(keep)]
    if d.empty:
        return None
    all_years = sorted(d["year"].unique())
    # the table lists only years with flooding for some districts; a covered district-year with no row means no flooding
    yrs = [int(y) for y in range(all_years[0], all_years[-1] + 1)]
    n = S._norms()
    hh_lo, hh_hi = float(n["household_size"]["low"]), float(n["household_size"]["high"])
    rc_lo, rc_hi = float(n["relief_cash_low_per_household"]["value"]), float(n["relief_cash_per_household"]["value"])
    cr_lo, cr_hi = float(n["crop_loss_per_ha"]["low"]["value"]), float(n["crop_loss_per_ha"]["high"]["value"])
    target = {"people": "people_exposed", "cropland_ha": "cropland_km2_exposed"}
    series = {t: {} for t in target}
    for dist, g in d.groupby("district"):
        g = g.set_index("year")
        for t, col in target.items():
            vals = [float(g[col].get(y, 0.0)) * (100.0 if t == "cropland_ha" else 1.0) for y in yrs]
            series[t][dist] = (yrs, vals)
    bt, chosen = {}, {}
    for t in target:
        loss, wins, ntest, nty = backtest(series[t])
        chosen[t] = pick_model(loss, wins, nty)
        bt[t] = {"loss": loss, "years_better_than_history": wins, "test_years": nty, "district_tests": ntest, "model_used": chosen[t]}
    nxt = yrs[-1] + 1
    rows = []
    for dist in sorted(series["people"]):
        r = {"district": dist}
        for t in target:
            y_, v_ = series[t][dist]
            r[t] = list(MODELS[chosen[t]](y_, v_, nxt))
        p_any = sum(1 for a, b in zip(series["people"][dist][1], series["cropland_ha"][dist][1]) if a > 0 or b > 0)
        r["p_any"] = list(beta_interval(p_any, len(yrs)))
        r["years_flooded"] = p_any
        ppl, crp = r["people"], r["cropland_ha"]
        r["need"] = [ppl[0] / hh_hi * rc_lo + crp[0] * cr_lo, ppl[1] / hh_lo * rc_hi + crp[1] * cr_hi, ppl[2] / hh_lo * rc_hi + crp[2] * cr_hi]
        rows.append(r)
    rows.sort(key=lambda r: -(r["need"][1] or 0))
    return {"rows": rows, "years": yrs, "next_year": nxt, "backtest": bt, "bound": bound}


@router.get("/outlook")
def outlook(bound: str = "lower", min_cover: float = 0.5, limit: int = 15):
    py = S.HAZ / "district_exposure_by_year.csv"
    if not py.exists():
        return {"rows": [], "note": f"Per-year flood footprints are not built yet. Run: {S.CMD_YEARLY}. Nothing is estimated in their place."}
    bound = "upper" if bound == "upper" else "lower"
    res = _outlook(S._stamp(py, S.HAZ / "district_exposure.csv"), bound, round(min_cover, 3))
    if res is None:
        return {"rows": [], "note": "No district has flood-data coverage at this level."}
    used = {t: v["model_used"] for t, v in res["backtest"].items()}
    return {**res, "rows": [{k: ([None if x is None else float(x) for x in v] if isinstance(v, list) else v) for k, v in r.items()} for r in res["rows"][: max(1, min(limit, 60))]],
            "model_used": used, "districts_total": len(res["rows"]),
            "note": (f"A typical coming year ({res['next_year']}) if it looks like the {res['years'][0]}-{res['years'][-1]} record, as a 10th to 90th percentile range, "
                     "inside the four mapped flood areas only. Model chosen by a forward test on years it had not seen; the plain history is used unless another model clearly beat it. "
                     "Not a flood warning or a weather forecast.")}


# ---------------------------------------------------------------- rain what-if (flood areas)
@lru_cache(maxsize=4)
def _rain(st, bound: str):
    rf = S.HAZ / "rain_box_year.csv"
    sm = S.HAZ / "flood_year_summary.csv"
    r = pd.read_csv(rf)
    f = pd.read_csv(sm)
    f = f[f["bound"] == bound][["box", "year", "flooded_km2"]]
    d = r.merge(f, on=["box", "year"])
    d["y"] = np.log1p(d["flooded_km2"].astype(float))
    return d


def _loyo(d: pd.DataFrame, feat: str | None):
    """Leave one year out. feat None = box mean only (history). Otherwise pooled slope on the box-centred rain anomaly."""
    yrs = sorted(d["year"].unique())
    errs = []
    for t in yrs:
        tr, te = d[d.year != t], d[d.year == t]
        mu = tr.groupby("box")["y"].mean()
        if feat is None:
            pred = te["box"].map(mu)
        else:
            x = tr[feat] / tr.groupby("box")[feat].transform("mean") - 1.0
            yy = tr["y"] - tr["box"].map(mu)
            slope = float((x * yy).sum() / max((x * x).sum(), 1e-12))
            xt = te[feat] / te["box"].map(tr.groupby("box")[feat].mean()) - 1.0
            pred = te["box"].map(mu) + slope * xt
        errs.append(float(np.mean(np.abs(te["y"] - pred))))
    return errs


@router.get("/rain")
def rain(bound: str = "lower"):
    rf, sm = S.HAZ / "rain_box_year.csv", S.HAZ / "flood_year_summary.csv"
    if not rf.exists() or not sm.exists():
        return {"rows": [], "note": f"Rain features or per-year flood areas are not built yet. Run: {CMD_RAIN} and {S.CMD_YEARLY}. Nothing is estimated in their place."}
    bound = "upper" if bound == "upper" else "lower"
    d = _rain(S._stamp(rf, sm), bound)
    if d["year"].nunique() < 4:
        return {"rows": [], "note": "Fewer than four years have both rain and flood data, too few to test a rain model."}
    feats = [c for c in ("season_sum_mm", "max10_mm", "oct_dec_mm") if c in d.columns]
    base = _loyo(d, None)
    tests = {}
    for f in feats:
        e = _loyo(d, f)
        tests[f] = {"mean_abs_error": float(np.mean(e)), "years_better_than_history": int(sum(a < b for a, b in zip(e, base)))}
    ny = len(base)
    bestf = min(tests, key=lambda k: tests[k]["mean_abs_error"])
    helps = tests[bestf]["mean_abs_error"] < float(np.mean(base)) and tests[bestf]["years_better_than_history"] > ny / 2
    out = {"history_mean_abs_error": float(np.mean(base)), "tests": tests, "test_years": ny, "driver": bestf, "rain_helps": bool(helps), "bound": bound,
           "rows": [], "scenarios": [], "units": "log(1 + km² flooded) in the four mapped areas; errors are in those log units"}
    if not helps:
        out["note"] = ("Rainfall did not help on years the model had not seen, so no rain-based numbers are given. "
                       "Seven years of flood record are too few for a rain-driven model to beat each area's own history.")
        return out
    # scenarios: dry / typical / wet = lower / middle / upper third of the rain seen
    mu = d.groupby("box")["y"].mean()
    x = d[bestf] / d.groupby("box")[bestf].transform("mean") - 1.0
    yy = d["y"] - d["box"].map(mu)
    slope = float((x * yy).sum() / max((x * x).sum(), 1e-12))
    q = x.quantile([1 / 6, 0.5, 5 / 6]).tolist()
    for label, a in zip(("Dry season", "Typical season", "Wet season"), q):
        out["scenarios"].append({"label": label, "rain_vs_usual_pct": 100 * a,
                                 "rows": [{"box": b, "flooded_km2": float(np.expm1(mu[b] + slope * a))} for b in mu.index]})
    out["slope"] = slope
    out["note"] = "Dry / typical / wet = the drier, middle and wetter third of the seasons seen. A scenario, not a forecast of one named season."
    return out


# ---------------------------------------------------------------- place forecast (GloFAS river discharge, history)
SEARCH_KM = 15.0
MIN_RIVER_M3S = 5.0           # a cell whose average flow is below this is not a river at GloFAS resolution (about 5 km cells)
TIERS = [("rl2", "Above the 1-in-2-year flow", 2, 1.0), ("rl5", "Above the 1-in-5-year flow", 5, 2.0), ("rl20", "Above the 1-in-20-year flow", 20, 4.0)]


@lru_cache(maxsize=2)
def _glofas(st):
    """Annual maximum and mean daily discharge per cell from the historical GloFAS files (June to January of each year)."""
    import xarray as xr
    files = sorted((S.EXT / "glofas" / "historical").glob("glofas_hist_*.nc"))
    if not files:
        return None
    years, amax, means, lat, lon = [], [], [], None, None
    for f in files:
        try:
            ds = xr.open_dataset(f)
        except Exception:  # noqa: BLE001
            ds = xr.open_dataset(f, decode_timedelta=False)
        v = next((n for n in ds.data_vars if ds[n].ndim == 3), None)
        if v is None:
            continue
        a = ds[v].values.astype("float64")
        years.append(int(f.stem.split("_")[-1]))
        amax.append(np.nanmax(a, axis=0))
        means.append(np.nanmean(a, axis=0))
        lat, lon = ds["latitude"].values.astype("float64"), ds["longitude"].values.astype("float64")
        ds.close()
    if not years:
        return None
    return {"years": years, "amax": np.stack(amax), "mean": np.nanmean(np.stack(means), axis=0), "lat": lat, "lon": lon}


def gumbel_levels(x, periods=(2, 5, 20), boot=400):
    """Return levels by the Gumbel (method of moments) fit to annual maxima, with a 10th to 90th percentile range from a bootstrap."""
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]

    def fit(v):
        b = float(np.std(v, ddof=1)) * math.sqrt(6) / math.pi
        m = float(np.mean(v)) - 0.5772 * b
        return {t: m - b * math.log(-math.log(1 - 1 / t)) for t in periods}
    base = fit(x)
    rng = np.random.default_rng(0)
    bs = [fit(rng.choice(x, len(x), replace=True)) for _ in range(boot)]
    return {t: [float(np.percentile([b[t] for b in bs], 10)), float(base[t]), float(np.percentile([b[t] for b in bs], 90))] for t in periods}


@router.get("/place")
def place(lat: float, lon: float):
    if not (8.0 <= lat <= 13.7 and 76.2 <= lon <= 80.4):
        raise HTTPException(status_code=400, detail="This place is outside Tamil Nadu.")
    d = S.EXT / "glofas" / "historical"
    files = sorted(d.glob("glofas_hist_*.nc")) if d.exists() else []
    if not files:
        return {"available": False, "note": "No GloFAS files under data/external/glofas/historical. Nothing is estimated in their place."}
    try:
        g = _glofas(tuple(f.stat().st_mtime for f in files))
    except ImportError as ex:
        return {"available": False, "note": f"Needs xarray and netCDF4 to read GloFAS ({ex})."}
    if g is None:
        return {"available": False, "note": "The GloFAS files have no discharge variable I can read."}
    LA, LO = np.meshgrid(g["lat"], g["lon"], indexing="ij")
    dist = np.hypot((LO - lon) * 111.32 * math.cos(math.radians(lat)), (LA - lat) * 110.57)
    near = dist <= SEARCH_KM
    if not near.any():
        return {"available": False, "note": "No GloFAS cell within 15 km of this place."}
    mean = np.where(near, g["mean"], -np.inf)
    i, j = np.unravel_index(int(np.nanargmax(mean)), mean.shape)
    flow = float(g["mean"][i, j])
    cell = {"lat": float(g["lat"][i]), "lon": float(g["lon"][j]), "distance_km": float(dist[i, j]), "mean_m3s": flow}
    if flow < MIN_RIVER_M3S:
        return {"available": True, "river": False, "cell": cell, "note": f"No river large enough for GloFAS within {SEARCH_KM:g} km (the largest cell near here averages {flow:.1f} m³/s). No flow outlook is given."}
    amax = g["amax"][:, i, j]
    rl = gumbel_levels(amax)
    return {"available": True, "river": True, "cell": cell, "years": g["years"], "annual_max_m3s": [float(v) for v in amax],
            "return_levels": [{"id": k, "label": lab, "period_years": t, "m3s": rl[t], "assumed_rise_m": r} for k, lab, t, r in TIERS],
            "note": ("River-flow climatology from the GloFAS reanalysis, " f"{g['years'][0]} to {g['years'][-1]} (June to January of each year): the strongest day of each year, and the flow level that is reached or beaten once in 2, 5 and 20 years. "
                     "It is NOT a forecast of a coming flood. The river-rise values (1, 2, 4 m) are planning assumptions, not measured water levels: use them with the River rises what-if on the Place chain.")}
