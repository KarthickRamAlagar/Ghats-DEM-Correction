"""Low-lying-land exposure and recovery-need tables for Tamil Nadu, from the Maths-corrected DEM.

What it answers: if land at or below H metres above mean sea level were inundated, how much land, cropland, built-up land, people and rupees is that,
and how much does the choice of DEM (raw CartoDEM, Maths-corrected, or the ICESat-2 laser reference at the same points) change the answer?

It is a TERRAIN WHAT-IF. No tide, surge, rain, drainage or flow physics; not a forecast, not a flood warning.
Method: points on ICESat-2 tracks stand for the land around them. Share of land points at or below H, times district land area, gives low-lying area.
Uncertainty: block bootstrap over 10 km blocks (points on one track are not independent). Accuracy of the classification is scored on the frozen strip only,
the one stretch of latitude the final model never saw.
"""
from __future__ import annotations

import time

import numpy as np
import pandas as pd

from . import geo

SRC = ("raw", "cor", "ref")
BLOCK_DEG = 0.09           # about 10 km


def _prf(pred: np.ndarray, truth: np.ndarray) -> dict:
    tp, fp, fn = int((pred & truth).sum()), int((pred & ~truth).sum()), int((~pred & truth).sum())
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f = 2 * p * r / (p + r) if p and r else None
    return {"precision": p, "recall": r, "f1": f, "tp": tp, "fp": fp, "fn": fn}


def accuracy(h: dict, frozen: np.ndarray, thresholds) -> dict:
    """Classification 'at or below H' for raw and corrected against the laser reference, on frozen-strip land points only."""
    rows = []
    for H in thresholds:
        ref = h["ref"][frozen] <= H
        row = {"threshold_m": H, "n": int(frozen.sum()), "share_ref": float(ref.mean()), "n_ref_positive": int(ref.sum())}
        for k in ("raw", "cor"):
            pr = h[k][frozen] <= H
            m = _prf(pr, ref)
            m["share"] = float(pr.mean())
            m["bias"] = float(pr.mean() - ref.mean())
            row[k] = m
        rows.append(row)
    return {"rows": rows, "n_frozen_land": int(frozen.sum())}


def _boot_share(counts: pd.DataFrame, n_boot: int, rng) -> tuple[float, float]:
    """95% interval of sum(below)/sum(n) resampling whole blocks."""
    b, n = counts["below"].to_numpy(float), counts["n"].to_numpy(float)
    if len(b) < 3:
        return float("nan"), float("nan")
    idx = rng.integers(0, len(b), size=(n_boot, len(b)))
    s = b[idx].sum(1) / np.maximum(n[idx].sum(1), 1)
    return float(np.percentile(s, 2.5)), float(np.percentile(s, 97.5))


def build(df: pd.DataFrame, h_raw, h_cor, h_ref, frozen, districts, norms: dict, datum: dict, pop=None, boundary_source: str = "", district_source: str = "",
          n_boot: int = 200, seed: int = 0) -> dict:
    """df: golden rows (outliers already removed) with latitude, longitude, wc_class, wc_crop_frac, wc_built_frac.
    h_*: heights above mean sea level at the same rows. frozen: bool mask of rows in the frozen strip. pop: people per 100 m cell at the rows (or None)."""
    rng = np.random.default_rng(seed)
    T = [float(t) for t in norms["thresholds_m"]]
    lat, lon = df["latitude"].to_numpy(float), df["longitude"].to_numpy(float)
    didx = geo.assign(lon, lat, districts)
    wc = pd.to_numeric(df.get("wc_class"), errors="coerce").to_numpy() if "wc_class" in df else np.full(len(df), np.nan)
    land = (wc != 80) & np.isfinite(h_raw) & np.isfinite(h_cor) & np.isfinite(h_ref)
    crop = np.nan_to_num(pd.to_numeric(df.get("wc_crop_frac"), errors="coerce").to_numpy(float)) if "wc_crop_frac" in df else np.zeros(len(df))
    built = np.nan_to_num(pd.to_numeric(df.get("wc_built_frac"), errors="coerce").to_numpy(float)) if "wc_built_frac" in df else np.zeros(len(df))
    popv = None if pop is None else np.asarray(pop, float)
    blk = (np.floor(lat / BLOCK_DEG).astype(np.int64) * 100000 + np.floor(lon / BLOCK_DEG).astype(np.int64))
    h = {"raw": np.asarray(h_raw, float), "cor": np.asarray(h_cor, float), "ref": np.asarray(h_ref, float)}

    acc = accuracy({k: v for k, v in h.items()}, np.asarray(frozen, bool) & land, T)
    hs = norms["household_size"]
    cl, ch = norms["crop_loss_per_ha"]["low"]["value"], norms["crop_loss_per_ha"]["high"]["value"]
    relief = norms["relief_cash_per_household"]["value"]
    hit = float(norms.get("hit_share", 1.0))

    out_d = []
    for k, d in enumerate(districts):
        sel = (didx == k)
        n_all = int(sel.sum())
        sl = sel & land
        n_land = int(sl.sum())
        a_km2 = geo.area_km2(d["geom"])
        land_share = n_land / n_all if n_all else None
        land_km2 = a_km2 * land_share if land_share is not None else None
        rec = {"id": k, "name": d["name"], "kind": d["kind"], "area_km2": round(a_km2, 1), "n_points": n_all, "n_land_points": n_land,
               "land_km2": None if land_km2 is None else round(land_km2, 1), "by_threshold": []}
        for H in T:
            e: dict = {"threshold_m": H}
            if n_land < 30 or land_km2 is None:
                e["status"] = "No data" if n_land == 0 else "Too few points"
                rec["by_threshold"].append(e)
                continue
            for s in SRC:
                below = sl & (h[s] <= H)
                sh = float(below.sum() / n_land)
                e[f"share_{s}"] = sh
                e[f"low_km2_{s}"] = float(sh * land_km2 * hit)
            below_c = sl & (h["cor"] <= H)
            bl = pd.DataFrame({"blk": blk[sl], "below": (h["cor"][sl] <= H).astype(float)}).groupby("blk").agg(below=("below", "sum"), n=("below", "size"))
            lo, hi = _boot_share(bl, n_boot, rng)
            e["share_cor_lo"], e["share_cor_hi"] = lo, hi
            e["low_km2_cor_lo"], e["low_km2_cor_hi"] = lo * land_km2 * hit, hi * land_km2 * hit
            nb = int(below_c.sum())
            e["n_below_cor"] = nb
            if nb > 0:
                e["crop_ha_cor"] = float(crop[below_c].mean() * e["low_km2_cor"] * 100)
                e["built_km2_cor"] = float(built[below_c].mean() * e["low_km2_cor"])
                e["crop_ha_raw"] = float(crop[sl & (h["raw"] <= H)].mean() * e["low_km2_raw"] * 100) if (sl & (h["raw"] <= H)).any() else 0.0
                if popv is not None and np.isfinite(popv[below_c]).any():
                    e["people_cor"] = float(np.nanmean(popv[below_c]) * e["low_km2_cor"] * 100)
                    pb = sl & (h["raw"] <= H)
                    e["people_raw"] = float(np.nanmean(popv[pb]) * e["low_km2_raw"] * 100) if pb.any() and np.isfinite(popv[pb]).any() else 0.0
            else:
                e["crop_ha_cor"], e["built_km2_cor"], e["crop_ha_raw"] = 0.0, 0.0, 0.0
                if popv is not None:
                    e["people_cor"], e["people_raw"] = 0.0, 0.0
            for s in ("cor", "raw"):
                crop_ha = e.get(f"crop_ha_{s}")
                ppl = e.get(f"people_{s}")
                lo_n = crop_ha * cl
                hi_n = crop_ha * ch
                if ppl is not None:
                    lo_n += ppl / hs["high"] * relief
                    hi_n += ppl / hs["low"] * relief
                e[f"need_min_{s}"], e[f"need_max_{s}"] = float(lo_n), float(hi_n)
            e["need_includes_people"] = popv is not None
            e["status"] = "ok"
            rec["by_threshold"].append(e)
        out_d.append(rec)

    # state totals = sum over districts
    state = []
    for i, H in enumerate(T):
        row: dict = {"threshold_m": H}
        ok = [d["by_threshold"][i] for d in out_d if d["by_threshold"][i].get("status") == "ok"]
        for key in ("low_km2_raw", "low_km2_cor", "low_km2_ref", "low_km2_cor_lo", "low_km2_cor_hi", "crop_ha_cor", "crop_ha_raw", "built_km2_cor", "people_cor", "people_raw",
                    "need_min_cor", "need_max_cor", "need_min_raw", "need_max_raw"):
            vals = [e[key] for e in ok if key in e]
            row[key] = float(sum(vals)) if vals else None
        row["n_districts"] = len(ok)
        row["need_includes_people"] = popv is not None
        state.append(row)
    return {
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "region": "Tamil Nadu", "boundary_source": boundary_source, "district_source": district_source,
        "district_kind": out_d[0]["kind"] if out_d else None, "n_points": int(len(df)), "n_land_points": int(land.sum()),
        "datum": datum, "thresholds_m": T, "default_threshold_m": norms.get("default_threshold_m", 5),
        "accuracy": acc, "state": state, "districts": out_d, "population_available": popv is not None,
    }
