"""Monthly tables: Chennai lake storage, district rainfall (CHIRPS), weather (NASA POWER), and the Chennai rain-storage join."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd
import shapely

from ghats_dem.hazard.districts import District, norm_name, pick

MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
LAKES = ["poondi", "cholavaram", "redhills", "chembarambakkam", "kannankottai", "thervoy", "veeranam"]


def _month_start(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, errors="coerce", dayfirst=False).dt.to_period("M").dt.to_timestamp()


def tidy_lake_file(path: Path) -> pd.DataFrame:
    """One OpenCity lake CSV -> (lake, month, storage_mcft). Handles long (date, lake, value), wide (date + one column per lake) and one-lake files."""
    df = pd.read_csv(path)
    cols = list(df.columns)
    mcols = {c: MONTHS.index(str(c).strip().lower()[:3]) + 1 for c in cols if str(c).strip().lower()[:3] in MONTHS}
    ycol0 = pick(cols, "year")
    if ycol0 is not None and len(mcols) >= 6:                                       # one row per year, one column per month (OpenCity layout)
        lake = next((l for l in LAKES if l in norm_name(path.name)), norm_name(path.stem))
        long = df.melt(id_vars=ycol0, value_vars=list(mcols), var_name="m", value_name="storage_mcft")
        long["year"] = pd.to_numeric(long[ycol0], errors="coerce")
        long["storage_mcft"] = pd.to_numeric(long["storage_mcft"].astype(str).str.replace(",", "").str.strip(), errors="coerce")
        long = long.dropna(subset=["year", "storage_mcft"])
        long["month"] = pd.to_datetime(dict(year=long.year.astype(int), month=long.m.map(mcols), day=1))
        return long.assign(lake=lake)[["lake", "month", "storage_mcft"]]
    dcol = pick(cols, "date", "month_year", "period")
    if dcol is None and pick(cols, "year") is not None and pick(cols, "month") is not None:
        ycol, mcol = pick(cols, "year"), pick(cols, "month")
        df["_date"] = pd.to_datetime(df[ycol].astype(str) + "-" + df[mcol].astype(str) + "-01", errors="coerce", format="mixed")
        dcol = "_date"
    if dcol is None:
        raise ValueError(f"{path.name}: no date column in {cols}")
    df["_m"] = _month_start(df[dcol])
    num = [c for c in cols if c != dcol and pd.api.types.is_numeric_dtype(df[c]) and str(c).lower() not in ("year", "month", "id", "_id")]
    lcol = pick(cols, "lake", "reservoir", "name")
    vcol = pick(cols, "storage", "level", "mcft", "value")
    if lcol is not None and vcol is not None and lcol != vcol:                    # long
        out = df[["_m", lcol, vcol]].rename(columns={"_m": "month", lcol: "lake", vcol: "storage_mcft"})
    elif len(num) == 1 and any(l in norm_name(path.name) for l in LAKES):          # one lake per file
        lake = next(l for l in LAKES if l in norm_name(path.name))
        out = df[["_m", num[0]]].rename(columns={"_m": "month", num[0]: "storage_mcft"}).assign(lake=lake)
    else:                                                                          # wide
        out = df.melt(id_vars="_m", value_vars=num, var_name="lake", value_name="storage_mcft").rename(columns={"_m": "month"})
    out["lake"] = out["lake"].map(lambda s: next((l for l in LAKES if l in norm_name(s)), norm_name(s)))
    out["storage_mcft"] = pd.to_numeric(out["storage_mcft"], errors="coerce")
    return out.dropna(subset=["month", "storage_mcft"])[["lake", "month", "storage_mcft"]]


def lake_monthly(files: list[Path]) -> pd.DataFrame:
    """Combined monthly lake table + percent of each lake's own record maximum + Chennai total (months with every lake reported)."""
    parts = []
    for f in files:
        try:
            parts.append(tidy_lake_file(f))
        except Exception as e:  # noqa: BLE001
            print(f"  skipped {f.name}: {e}")
    if not parts:
        return pd.DataFrame(columns=["lake", "month", "storage_mcft", "pct_of_record_max"])
    df = pd.concat(parts).groupby(["lake", "month"], as_index=False).storage_mcft.mean()
    df["pct_of_record_max"] = 100 * df.storage_mcft / df.groupby("lake").storage_mcft.transform("max").replace(0, np.nan)
    return df.sort_values(["lake", "month"]).reset_index(drop=True)


def lake_total(df: pd.DataFrame, min_share: float = 0.8) -> pd.DataFrame:
    """Total over the lakes with a long record (a lake with under `min_share` of the longest record, like Kannankottai from 2020, is left out
    of the total), for months in which all of those lakes reported."""
    counts = df.groupby("lake").month.nunique()
    keep = counts[counts >= min_share * counts.max()].index
    df = df[df.lake.isin(keep)]
    n = len(keep)
    t = df.groupby("month").agg(total_mcft=("storage_mcft", "sum"), lakes_reported=("lake", "nunique")).reset_index()
    t = t[t.lakes_reported == n].drop(columns="lakes_reported")
    t["pct_of_record_max"] = 100 * t.total_mcft / t.total_mcft.max()
    return t


def chirps_monthly(npz_files: list[Path], districts: list[District]) -> pd.DataFrame:
    """Mean daily-sum rainfall per district and month: (district, month, rain_mm, rain_days_over_2p5mm)."""
    rows = []
    for f in sorted(npz_files):
        z = np.load(f, allow_pickle=False)
        dates, rain = pd.to_datetime(z["dates"]), z["rain_mm"]
        w, s, e, n = (float(v) for v in z["bbox_wsen"])
        step = float(z["pixel_deg"])
        lon0, lat0 = round(w / step) * step, round(n / step) * step           # the window starts on the 0.05 degree CHIRPS grid
        nr, nc = rain.shape[1:]
        lons = lon0 + (np.arange(nc) + 0.5) * step
        lats = lat0 - (np.arange(nr) + 0.5) * step
        LON, LAT = np.meshgrid(lons, lats)
        for d in districts:
            m = shapely.contains_xy(d.geom, LON, LAT)
            if not m.any():                                                    # a small district may hold no pixel centre: use the nearest pixel
                c = d.geom.centroid
                j = np.unravel_index(np.argmin((LON - c.x) ** 2 + (LAT - c.y) ** 2), LON.shape)
                m = np.zeros_like(m)
                m[j] = True
            series = np.nanmean(rain[:, m], axis=1)
            df = pd.DataFrame({"date": dates, "mm": series})
            df["month"] = df.date.dt.to_period("M").dt.to_timestamp()
            g = df.groupby("month").agg(rain_mm=("mm", "sum"), rain_days_over_2p5mm=("mm", lambda v: int((v >= 2.5).sum())), days=("mm", "count")).reset_index()
            g.insert(0, "district", d.name)
            rows.append(g)
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def power_monthly(csv_files: list[Path]) -> pd.DataFrame:
    """Monthly weather per NASA POWER grid point."""
    rows = []
    for f in sorted(csv_files):
        m = re.search(r"power_(-?[\d.]+)_(-?[\d.]+)\.csv", f.name)
        if not m:
            continue
        df = pd.read_csv(f, parse_dates=["date"])
        df["month"] = df.date.dt.to_period("M").dt.to_timestamp()
        agg = {c: ("sum" if c == "PRECTOTCORR" else "mean") for c in df.columns if c not in ("date", "month")}
        g = df.groupby("month").agg(agg).reset_index()
        g.insert(0, "lon", float(m.group(2)))
        g.insert(0, "lat", float(m.group(1)))
        rows.append(g)
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def chennai_join(rain: pd.DataFrame, lakes: pd.DataFrame, names=("chennai", "tiruvallur", "kancheepuram", "chengalpattu")) -> pd.DataFrame:
    """Lake storage next to rainfall of the Chennai-area districts, one row per month (rain months are June-December only)."""
    if rain.empty or lakes.empty:
        return pd.DataFrame()
    keep = rain[rain.district.map(lambda s: any(n in norm_name(s) for n in names))]
    wide = keep.pivot_table(index="month", columns="district", values="rain_mm").add_prefix("rain_mm_").reset_index()
    wide["rain_mm_mean"] = wide.drop(columns="month").mean(axis=1)
    tot = lake_total(lakes)
    return tot.merge(wide, on="month", how="outer").sort_values("month").reset_index(drop=True)
