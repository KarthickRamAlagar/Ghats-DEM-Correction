"""Evaluation protocol (nested, spatial, leakage-controlled).

OUTER   5 latitude strips; the frozen strip is held out of everything. Each remaining strip is the test set once; training = other non-frozen strips
        minus every point within buffer_km of the test strip.  All hyper-parameters are tuned INSIDE the training rows by inner 10 km block folds.
FROZEN  train on everything outside the frozen strip (minus buffer), score the frozen strip ONCE per technique.
TRANSFER hills -> plains and plains -> hills (hills = raw_z >= hills_min_elev_m); replaces the old cross-region test.
Predictions are kept row by row so the bootstrap, Moran's I and the terrain breakdowns can be computed afterwards.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from ghats_dem import splits as S
from ghats_dem.geo import sinusoidal_km
from ghats_dem.io_utils import get_logger
from ghats_dem.maths import bootstrap as B
from ghats_dem.maths import metrics as M
from ghats_dem.maths.model import BASELINES, MathModel


def _make_model(t, **kw):
    if t.startswith("ml_"):
        from ghats_dem.ml import MLModel                      # the ML comparison arm lives outside the maths package
        return MLModel(t, **kw)
    return MathModel(t, **kw)

log = get_logger("maths_cv")
TARGET = "elevation_error_signed"


def _sub(idx: np.ndarray, n: int, seed: int) -> np.ndarray:
    return idx if len(idx) <= n else np.sort(np.random.default_rng(seed).choice(idx, n, replace=False))


def transfer_masks(df, split, hills_min: float, buffer_km: float, direction: str):
    ok = ~split["is_frozen"].to_numpy()
    hills = (pd.to_numeric(df["raw_z"], errors="coerce").to_numpy() >= hills_min)
    train, test = ((~hills & ok), (hills & ok)) if direction == "plains_to_hills" else ((hills & ok), (~hills & ok))
    x, y = sinusoidal_km(df["longitude"].to_numpy(), df["latitude"].to_numpy())
    xy = np.column_stack([x, y])
    ti = np.where(train)[0]
    train[ti[S.buffer_exclusion(xy[ti], xy[test], buffer_km)]] = False
    return train, test


def run(df: pd.DataFrame, split: pd.DataFrame, cfg: dict, techniques: list[str] | None = None, out_dir: Path | None = None,
        stages=("cv", "frozen", "hills_to_plains", "plains_to_hills"), progress=True) -> dict:
    mc, sc = cfg["maths"], cfg["splits"]
    techniques = techniques or mc["techniques"]
    df = df.reset_index(drop=True)
    split = split.reset_index(drop=True)
    buf = float(sc["buffer_km"])
    region = df["region"].iloc[0]
    n_strips = int(sc["n_strips"])
    frozen_strip = int(split["frozen_strip_of_region"].iloc[0])
    jobs = []
    if "cv" in stages:
        for s in range(n_strips):
            if s != frozen_strip:
                tr, te = S.cv_masks(df, split, region, s, buf)
                jobs.append(("cv", s, tr, te))
    if "frozen" in stages:
        tr, te = S.frozen_masks(df, split, region, buf)
        jobs.append(("frozen", frozen_strip, tr, te))
    for st in ("hills_to_plains", "plains_to_hills"):
        if st in stages:
            tr, te = transfer_masks(df, split, float(mc["hills_min_elev_m"]), buf, "plains_to_hills" if st == "plains_to_hills" else "hills_to_plains")
            jobs.append((st, -1, tr, te))
    rows, infos = [], []
    for stage, fold, tr, te in jobs:
        tri = _sub(np.where(tr)[0], int(mc["max_train"]) * 3, 1)          # the model subsamples again to max_train; this just bounds memory
        tei = _sub(np.where(te)[0], int(mc["max_test"]), 2 + fold)
        if len(tri) < 500 or len(tei) < 200:
            log.warning(f"{stage} fold {fold}: too few rows (train {len(tri)}, test {len(tei)}), skipped")
            continue
        dtr, dte = df.iloc[tri], df.iloc[tei]
        truth = dte[TARGET].to_numpy(float)
        bx, by = split["block_x"].to_numpy()[tei], split["block_y"].to_numpy()[tei]
        for t in techniques:
            t0 = time.time()
            try:
                m = _make_model(t, seed=fold + 11, max_train=int(mc["max_train"]), n_inner=int(mc["n_inner_folds"]), buffer_km=buf, alpha=float(mc["alpha"]),
                                weights=bool(mc["weights"])).fit(dtr)
                t_fit = time.time() - t0
                t1 = time.time()
                p = m.predict(dte)
                t_pred = time.time() - t1
                hw = m.predict_interval(dte)[1] if m.conf is not None else np.full(len(dte), np.nan)
                info = m.info()
            except Exception as e:                                   # one failing technique must not kill the whole run
                log.error(f"{stage} fold {fold} {t}: {type(e).__name__}: {e}")
                continue
            rows.append(pd.DataFrame({"stage": stage, "fold": fold, "technique": t, "row": tei, "truth": truth, "pred": p, "half_width": hw, "block_x": bx, "block_y": by}))
            infos.append({"stage": stage, "fold": fold, "technique": t, "n_train": int(len(tri)), "n_test": int(len(tei)), "seconds": round(time.time() - t0, 2),
                          "fit_seconds": round(t_fit, 2), "predict_seconds": round(t_pred, 3), "info": info})
            if progress:
                s = M.summarise(truth, p)
                log.info(f"{stage:16s} fold {fold:2d} {t:14s} RMSE {s['rmse']:.3f} (raw {s['rmse_raw']:.3f}, {s['rmse_reduction_pct']:+.1f}%) {time.time() - t0:.1f}s")
    if not rows:
        raise SystemExit("no fold could be evaluated (too few rows?)")
    pred = pd.concat(rows, ignore_index=True)
    res = report(pred, df, infos, cfg)
    if out_dir:
        save(out_dir, pred, infos, res)
    return {"predictions": pred, "infos": infos, **res}


def _xy(df, rows):
    x, y = sinusoidal_km(df["longitude"].to_numpy()[rows], df["latitude"].to_numpy()[rows])
    return np.column_stack([x, y])


def report(pred: pd.DataFrame, df: pd.DataFrame, infos: list[dict], cfg: dict) -> dict:
    mc = cfg["maths"]
    out: dict = {}
    # 1. pooled metrics per stage and technique
    rows = []
    for (stage, t), g in pred.groupby(["stage", "technique"]):
        rows.append({"stage": stage, "technique": t, **M.summarise(g["truth"], g["pred"])})
    out["metrics"] = pd.DataFrame(rows)
    # 2. per-fold RMSE (stability)
    cvp = pred[pred["stage"] == "cv"]
    fold_rows = [{"fold": f, "technique": t, **{k: v for k, v in M.summarise(g["truth"], g["pred"]).items() if k in ("n", "rmse", "mae", "nmad", "bias", "rmse_reduction_pct")}}
                 for (f, t), g in cvp.groupby(["fold", "technique"])]
    out["per_fold"] = pd.DataFrame(fold_rows)
    # 3. paired block bootstrap on the pooled outer CV
    if len(cvp):
        piv = {t: g.set_index("row")["pred"] for t, g in cvp.groupby("technique")}
        common = sorted(set.intersection(*[set(v.index) for v in piv.values()]))
        if common:
            base = cvp[cvp["technique"] == next(iter(piv))].drop_duplicates("row").set_index("row").loc[common]
            truth = base["truth"].to_numpy()
            key = base["block_x"].astype(str).to_numpy() + "_" + base["block_y"].astype(str).to_numpy()
            n, sse = B.block_sums(truth, {t: v.loc[common].to_numpy() for t, v in piv.items()}, key)
            rmse_all = {t: float(np.sqrt(v.sum() / n.sum())) for t, v in sse.items()}
            cand = [t for t in rmse_all if t in BASELINES]
            ref = min(cand, key=rmse_all.get) if cand else min(rmse_all, key=rmse_all.get)
            out["bootstrap"] = B.paired_bootstrap(n, sse, ref, int(mc["bootstrap_reps"]))
            out["best_maths_technique"] = min((t for t in rmse_all if t not in BASELINES and t != "raw" and not t.startswith("ml_")), key=rmse_all.get, default=None)
            mlt = [t for t in rmse_all if t.startswith("ml_")]
            out["best_ml_technique"] = min(mlt, key=rmse_all.get) if mlt else None
    # 4. Moran's I before/after and 5. terrain breakdown and 6. interval coverage (per stage/technique)
    mor, terr, cov = [], [], []
    for (stage, t), g in pred.groupby(["stage", "technique"]):
        rr = g["row"].to_numpy()
        if len(g) > 20000:
            sel = np.random.default_rng(0).choice(len(g), 20000, replace=False)
            gg, xyg = g.iloc[sel], _xy(df, rr[sel])
        else:
            gg, xyg = g, _xy(df, rr)
        before = M.morans_i(xyg, gg["truth"].to_numpy())
        after = M.morans_i(xyg, (gg["truth"] - gg["pred"]).to_numpy())
        mor.append({"stage": stage, "technique": t, "I_before": before["I"], "I_after": after["I"], "z_before": before["z"], "z_after": after["z"]})
        slope = pd.to_numeric(df["slope_deg"], errors="coerce").to_numpy()[rr]
        cls = pd.cut(slope, [-1, 2, 8, 20, 90], labels=["flat<2", "gentle2-8", "moderate8-20", "steep>20"])
        can = pd.to_numeric(df["canopy_h"], errors="coerce").to_numpy()[rr] if "canopy_h" in df else np.zeros(len(g))
        cc = pd.cut(can, [-1e-9, 1.0, 10.0, 1e3], labels=["open<1m", "low1-10m", "tall>10m"])
        for name, lab in (("slope", cls), ("canopy", cc)):
            for k in pd.unique(lab.dropna()):
                m = np.asarray(lab == k)
                if m.sum() >= 30:
                    s = M.summarise(g["truth"].to_numpy()[m], g["pred"].to_numpy()[m])
                    terr.append({"stage": stage, "technique": t, "by": name, "class": str(k), "n": s["n"], "rmse": s["rmse"], "rmse_raw": s["rmse_raw"], "bias": s["bias"]})
        if g["half_width"].notna().any():
            c = M.interval_coverage(g["truth"], g["pred"], g["half_width"])
            cov.append({"stage": stage, "technique": t, "target": 1 - float(mc["alpha"]), **c})
    out["morans_i"], out["terrain_breakdown"], out["interval_coverage"] = pd.DataFrame(mor), pd.DataFrame(terr), pd.DataFrame(cov)
    # 7. parameter stability across CV folds (physics parameters, chosen hyper-parameters, lasso support)
    stab = []
    for r in infos:
        if r["stage"] != "cv":
            continue
        inf = r["info"]
        rec = {"fold": r["fold"], "technique": r["technique"]}
        if "physics" in inf:
            rec.update({k: v for k, v in inf["physics"]["params"].items()})
            rec.update({"noise_a": inf["physics"]["noise"]["a"], "noise_b": inf["physics"]["noise"]["b"]})
        if "tuning" in inf:
            for kind, tv in inf["tuning"].items():
                rec.update({f"hp_{k}": v for k, v in tv["chosen"].items()})
        if "n_nonzero" in inf:
            rec["n_nonzero_features"] = inf["n_nonzero"]
        stab.append(rec)
    out["parameter_stability"] = pd.DataFrame(stab)
    # 8. timing: fit and predict cost per technique (mean over folds), predict cost per 1000 rows
    tim = pd.DataFrame([{"stage": r["stage"], "technique": r["technique"], "fit_s": r.get("fit_seconds", np.nan), "predict_s": r.get("predict_seconds", np.nan),
                         "n_train": r["n_train"], "n_test": r["n_test"]} for r in infos])
    if len(tim):
        g = tim.groupby("technique").agg(fit_s=("fit_s", "mean"), predict_s=("predict_s", "mean"), n_test=("n_test", "mean")).reset_index()
        g["predict_s_per_1k_rows"] = g["predict_s"] / g["n_test"] * 1000
        out["timing"] = g.drop(columns="n_test").round(3)
    return out


def save(out_dir: Path, pred: pd.DataFrame, infos: list[dict], res: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    pred.to_parquet(out_dir / "predictions.parquet", index=False)
    for k, v in res.items():
        if isinstance(v, pd.DataFrame):
            v.to_csv(out_dir / f"{k}.csv", index=False)
    (out_dir / "model_info.json").write_text(json.dumps(infos, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o), indent=1), encoding="utf-8")
    summary = {"best_maths_technique": res.get("best_maths_technique"), "best_ml_technique": res.get("best_ml_technique")}
    m = res["metrics"]
    for st in m["stage"].unique():
        summary[st] = m[m["stage"] == st].sort_values("rmse")[["technique", "rmse", "rmse_reduction_pct", "nmad", "le90", "r2"]].round(4).to_dict("records")
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
