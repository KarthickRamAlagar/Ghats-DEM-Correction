"""Build the Tamil Nadu SDG tables from the golden dataset and the fitted Maths model.

    uv run python scripts/build_sdg.py                       # about 5 to 15 minutes
    uv run python scripts/build_sdg.py --max-rows 100000     # quicker
    uv run python scripts/build_sdg.py --no-pop              # skip the WorldPop lookup

Needs: data/final/golden_dataset.parquet, data/final/models/maths_final.joblib (scripts/train_final_maths.py).
Optional: data/external/population/**/*.tif (WorldPop), data/external/boundaries/**/*ADM2*.geojson (district polygons), data/final/hazard/flood_frequency_*.tif.
Writes data/final/sdg/tn_sdg.json and data/final/sdg/districts.geojson, which the server and the SDG page read.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from ghats_dem import config
from ghats_dem.sdg import datum, engine, geo

ROOT = Path(getattr(config, "ROOT", Path(__file__).resolve().parents[1]))


def sample_worldpop(lon, lat, root: Path):
    """people per 100 m cell at each point (NaN where unavailable), plus the file used."""
    try:
        import rasterio
    except Exception:
        return None, "rasterio not installed"
    files = sorted((root / "data" / "external" / "population").rglob("*.tif")) if (root / "data" / "external" / "population").exists() else []
    if not files:
        return None, "no WorldPop file under data/external/population"
    ind = [f for f in files if "ind" in f.name.lower() and "npl" not in f.name.lower()] or files
    f = max(ind, key=lambda p: p.stat().st_size)
    out = np.full(len(lon), np.nan)
    with rasterio.open(f) as src:
        nd = src.nodata
        for a in range(0, len(lon), 200000):
            vals = np.array([v[0] for v in src.sample(zip(lon[a:a + 200000], lat[a:a + 200000]), indexes=1)], dtype=float)
            if nd is not None:
                vals[vals == nd] = np.nan
            vals[vals < 0] = np.nan
            out[a:a + 200000] = vals
    return out, f.name


def clean(o):
    """JSON-safe copy: NaN and infinity become null, numpy numbers become Python numbers."""
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return float(o) if np.isfinite(o) else None
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def gfm_summary(root: Path) -> list[dict]:
    """Observed flood footprint per focus box from the h01 rasters (bands: frequency, event_frequency, flood_count, valid_count, permanent_water)."""
    res = []
    d = root / "data" / "final" / "hazard"
    try:
        import rasterio
    except Exception:
        return res
    for f in sorted(d.glob("flood_frequency_*.tif")) if d.exists() else []:
        try:
            with rasterio.open(f) as s:
                fr = s.read(1).astype(float)
                perm = s.read(5) if s.count >= 5 else np.zeros_like(fr)
                b = s.bounds
                cell_km2 = (abs(s.transform.a) * 111.32 * np.cos(np.radians((b.top + b.bottom) / 2))) * (abs(s.transform.e) * 110.57)
                valid = np.isfinite(fr) & (perm == 0)
                res.append({"box": f.stem.replace("flood_frequency_", ""), "bounds": [b.left, b.bottom, b.right, b.top], "valid_km2": float(valid.sum() * cell_km2),
                            "flooded_ever_km2": float(((fr > 0) & valid).sum() * cell_km2), "flooded_10pct_km2": float(((fr >= 0.10) & valid).sum() * cell_km2),
                            "flooded_30pct_km2": float(((fr >= 0.30) & valid).sum() * cell_km2)})
        except Exception as e:  # noqa: BLE001
            res.append({"box": f.stem, "error": str(e)[:120]})
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--golden", default=str(config.GOLDEN_DATASET))
    ap.add_argument("--splits", default=str(config.SPLITS_PATH))
    ap.add_argument("--model", default=str(config.DATA_FINAL / "models" / "maths_final.joblib"))
    ap.add_argument("--out", default=str(config.DATA_FINAL / "sdg"))
    ap.add_argument("--max-rows", type=int, default=250000)
    ap.add_argument("--n-boot", type=int, default=200)
    ap.add_argument("--no-pop", action="store_true")
    ap.add_argument("--root", default=str(ROOT))
    a = ap.parse_args()
    t0 = time.time()
    root = Path(a.root)
    norms = yaml.safe_load((root / "config" / "sdg_norms.yaml").read_text(encoding="utf-8"))
    from ghats_dem.serve.engine import MathsEngine
    if not Path(a.model).exists():
        raise SystemExit(f"fitted model not found: {a.model}\nRun first:  uv run python scripts/train_final_maths.py")
    eng = MathsEngine.load(a.model)

    df, sp = pd.read_parquet(a.golden), pd.read_parquet(a.splits)
    keep = ~df["is_gross_outlier"].to_numpy() if "is_gross_outlier" in df else np.ones(len(df), bool)
    df, sp = df[keep].reset_index(drop=True), sp[keep].reset_index(drop=True)
    if len(df) > a.max_rows:
        # keep every frozen-strip row up to half the budget (accuracy needs them), fill the rest at random
        rng = np.random.default_rng(0)
        fz = np.flatnonzero(sp["is_frozen"].to_numpy())
        rest = np.flatnonzero(~sp["is_frozen"].to_numpy())
        take_f = rng.choice(fz, size=min(len(fz), a.max_rows // 3), replace=False)
        take_r = rng.choice(rest, size=min(len(rest), a.max_rows - len(take_f)), replace=False)
        sel = np.sort(np.concatenate([take_f, take_r]))
        df, sp = df.iloc[sel].reset_index(drop=True), sp.iloc[sel].reset_index(drop=True)
    print(f"{len(df):,} golden rows used ({int(sp['is_frozen'].sum()):,} in the frozen strip)")

    lat, lon = df["latitude"].to_numpy(float), df["longitude"].to_numpy(float)
    fit = datum.fit_offset(lat, lon, df["cop_z"].to_numpy(float), df["raw_z"].to_numpy(float))
    print(f"datum: golden heights sit {fit['mean_offset_m']:.1f} m below Copernicus (latitude corr {fit['corr_with_latitude']:.2f}); fitted offset surface residual MAD {fit['resid_mad_m']:.2f} m")
    N = datum.offset(lat, lon, fit)

    pred = np.empty(len(df))
    for i in range(0, len(df), 40000):
        pred[i:i + 40000] = eng.model.predict(df.iloc[i:i + 40000].reset_index(drop=True))
        print(f"  predicted {min(i + 40000, len(df)):,} / {len(df):,}", end="\r")
    print()
    raw = df["raw_z"].to_numpy(float)
    h_raw, h_cor, h_ref = raw + N, raw + pred + N, df["elevation_ref"].to_numpy(float) + N

    pop, pop_src = (None, "skipped (--no-pop)") if a.no_pop else (None, "")
    if not a.no_pop:
        need = np.flatnonzero(np.isfinite(h_cor) & (h_cor <= max(norms["thresholds_m"])))
        vals, pop_src = sample_worldpop(lon[need], lat[need], root)
        if vals is not None:
            pop = np.full(len(df), np.nan)
            pop[need] = vals
            print(f"population: {np.isfinite(vals).sum():,} of {len(need):,} low-lying points read from {pop_src}")
        else:
            print(f"population: not available ({pop_src}); recovery need will count cropland only")

    boundary, bsrc = geo.load_boundary(root)
    districts, dsrc = geo.load_districts(root, boundary)
    print(f"{len(districts)} {districts[0]['kind']}s from {dsrc}; boundary {bsrc}")
    res = engine.build(df, h_raw, h_cor, h_ref, sp["is_frozen"].to_numpy(), districts, norms, fit, pop=pop, boundary_source=bsrc, district_source=dsrc, n_boot=a.n_boot)
    res["population_source"] = pop_src
    res["model_version"] = eng.art.get("version")
    res["gfm_observed"] = gfm_summary(root)
    res["norms"] = {k: norms[k] for k in ("crop_loss_per_ha", "relief_cash_per_household", "household_size", "house_damage", "hit_share", "currency")}
    res["rmse_frozen_m"] = {"raw": float(np.sqrt(np.mean((h_raw - h_ref)[sp["is_frozen"].to_numpy()] ** 2))), "corrected": float(np.sqrt(np.mean((h_cor - h_ref)[sp["is_frozen"].to_numpy()] ** 2)))}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "tn_sdg.json").write_text(json.dumps(clean(res), allow_nan=False), encoding="utf-8")
    (out / "districts.geojson").write_text(json.dumps(geo.simplified_geojson(districts)), encoding="utf-8")
    print(f"wrote {out / 'tn_sdg.json'} and districts.geojson in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
