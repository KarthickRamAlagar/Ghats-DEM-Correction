"""Fetch extra independent height maps for Tamil Nadu and read them at every golden point (Maths build).

Sources (all 30 m, free):
  fab   FABDEM V1-0   Copernicus GLO-30 with building and tree height removed (University of Bristol; non-commercial licence). Only the 1-degree tiles needed are taken
        out of the big zip files with partial downloads, about 35 MB each.
  aw    AW3D30        ALOS World 3D, JAXA, through Microsoft Planetary Computer (no key needed)
  nasa  NASADEM       SRTM re-processed, NASA, through Microsoft Planetary Computer (no key needed)
Run from the repo root:
  uv pip install pystac-client planetary-computer remotezip rasterio pyarrow
  uv run python scripts/fetch_dems_extra.py                    # all three sources, golden dataset from config
  uv run python scripts/fetch_dems_extra.py --sources fab aw   # only some
  uv run python scripts/fetch_dems_extra.py --merge            # also write the columns into the golden dataset (a .bak copy is kept first)
Output: data/interim/dems_extra/points_extra.parquet with columns fab_z, aw_z, nasa_z in the SAME row order as the golden dataset.
Tiles are cached in data/interim/dems_extra/<source>/ so a second run downloads nothing. Changes no other data."""
from __future__ import annotations

import argparse
import shutil
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
FAB_BASE = "https://data.bris.ac.uk/datasets/25wfy0f9ukoge2gs7a5mqpq2j7/"
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
COLUMN = {"fab": "fab_z", "aw": "aw_z", "nasa": "nasa_z"}


def ns(v: int) -> str:
    return f"{'N' if v >= 0 else 'S'}{abs(v):02d}"


def ew(v: int) -> str:
    return f"{'E' if v >= 0 else 'W'}{abs(v):03d}"


def tile_id(src: str, la: int, lo: int) -> str:
    if src == "fab":
        return f"{ns(la)}{ew(lo)}_FABDEM_V1-0.tif"
    if src == "aw":
        return f"ALPSMLC30_{'N' if la >= 0 else 'S'}{abs(la):03d}{ew(lo)}_DSM"      # this collection writes the latitude with 3 digits
    return f"NASADEM_HGT_{ns(la).lower()}{ew(lo).lower()}"


def _retry(fn, what: str, tries: int = 8):
    """Run fn(); on a dropped connection wait (3, 6, 12 ... 60 s) and try again. Returns None when every try failed."""
    for i in range(tries):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001  (network errors come in many classes)
            if i == tries - 1:
                print(f"    {what}: gave up after {tries} tries ({type(e).__name__})", flush=True)
                return None
            wait = min(60, 3 * 2**i)
            print(f"    {what}: {type(e).__name__}, trying again in {wait}s ({i + 1}/{tries - 1})", flush=True)
            time.sleep(wait)


def get_fab(tiles: list[tuple[int, int]], cache: Path) -> list[str]:
    """Returns the tiles that could not be fetched (re-run the script to try only those again)."""
    from remotezip import RemoteZip
    failed: list[str] = []
    by_zip: dict[str, list[str]] = {}
    for la, lo in tiles:
        name = tile_id("fab", la, lo)
        if (cache / name).exists():
            continue
        bl, bo = la // 10 * 10, lo // 10 * 10
        by_zip.setdefault(f"{ns(bl)}{ew(bo)}-{ns(bl + 10)}{ew(bo + 10)}_FABDEM_V1-0.zip", []).append(name)
    for z, names in by_zip.items():
        print(f"  FABDEM {z}: taking {len(names)} tiles by partial download", flush=True)
        have = _retry(lambda: set(RemoteZip(FAB_BASE + z, timeout=60).namelist()), f"{z} directory")
        if have is None:
            failed += names
            continue
        for n in names:
            if n not in have:
                print(f"    {n}: not in the zip (open sea), skipped")
                continue

            def one(n=n, z=z):                       # a fresh connection for every attempt: a broken one cannot be resumed
                with RemoteZip(FAB_BASE + z, timeout=60) as rz:
                    return rz.read(n)
            data = _retry(one, n)
            if data is None:
                failed.append(n)
                continue
            tmp = cache / (n + ".part")
            tmp.write_bytes(data)
            tmp.rename(cache / n)                    # a tile is either complete or absent
            print(f"    {n} ok", flush=True)
    return failed


def get_stac(src: str, tiles: list[tuple[int, int]], cache: Path) -> list[str]:
    import planetary_computer as pc
    import pystac_client
    cat = pystac_client.Client.open(STAC, modifier=pc.sign_inplace)
    col, asset = ("alos-dem", "data") if src == "aw" else ("nasadem", "elevation")
    failed: list[str] = []
    for la, lo in tiles:
        out = cache / f"{tile_id(src, la, lo)}.tif"
        if out.exists():
            continue

        def one(la=la, lo=lo, out=out):
            items = list(cat.search(collections=[col], ids=[tile_id(src, la, lo)]).items())
            if not items:
                return "none"
            href = pc.sign(items[0].assets[asset].href)          # a fresh signed link every attempt (the links expire)
            tmp = out.with_suffix(".part")
            with urllib.request.urlopen(href, timeout=120) as r, open(tmp, "wb") as f:
                shutil.copyfileobj(r, f)
            tmp.rename(out)
            return "ok"
        got = _retry(one, tile_id(src, la, lo))
        if got is None:
            failed.append(out.name)
        elif got == "none":
            print(f"    {tile_id(src, la, lo)}: no tile (open sea), skipped")
        else:
            print(f"    {out.name} ok", flush=True)
    return failed


def tile_path(src: str, la: int, lo: int, cache: Path) -> Path:
    n = tile_id(src, la, lo)
    return cache / (n if src == "fab" else n + ".tif")


def sample(src: str, lon: np.ndarray, lat: np.ndarray, cache: Path) -> np.ndarray:
    """Bilinear height at each point; NaN where a tile or a pixel is missing (voids, sea)."""
    import rasterio
    out = np.full(len(lon), np.nan)
    la, lo = np.floor(lat).astype(int), np.floor(lon).astype(int)
    key = la * 1000 + lo
    for k in np.unique(key):
        idx = np.where(key == k)[0]
        p = tile_path(src, int(la[idx[0]]), int(lo[idx[0]]), cache)
        if not p.exists():
            continue
        with rasterio.open(p) as r:
            a = r.read(1).astype("float64")
            nod = r.nodata
            t = r.transform
        a[(a < -500) | (a > 9000)] = np.nan
        if nod is not None:
            a[a == nod] = np.nan
        c = (lon[idx] - t.c) / t.a - 0.5
        rr = (lat[idx] - t.f) / t.e - 0.5
        c0, r0 = np.floor(c).astype(int), np.floor(rr).astype(int)
        fc, fr = c - c0, rr - r0
        H, W = a.shape
        ok = (c0 >= 0) & (c0 + 1 < W) & (r0 >= 0) & (r0 + 1 < H)
        c0, r0 = np.clip(c0, 0, W - 2), np.clip(r0, 0, H - 2)
        v = (a[r0, c0] * (1 - fc) * (1 - fr) + a[r0, c0 + 1] * fc * (1 - fr) + a[r0 + 1, c0] * (1 - fc) * fr + a[r0 + 1, c0 + 1] * fc * fr)
        near = a[np.clip(np.rint(rr).astype(int), 0, H - 1), np.clip(np.rint(c).astype(int), 0, W - 1)]
        v = np.where(np.isnan(v), near, v)               # one void neighbour: fall back to the nearest pixel
        out[idx] = np.where(ok, v, near)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sources", nargs="+", default=["fab", "aw", "nasa"], choices=list(COLUMN))
    ap.add_argument("--golden", default=None, help="golden dataset parquet (default: from config)")
    ap.add_argument("--out", default=None, help="output parquet (default data/interim/dems_extra/points_extra.parquet)")
    ap.add_argument("--merge", action="store_true", help="write the new columns into the golden dataset too (keeps a .bak copy)")
    a = ap.parse_args()
    if a.golden:
        gp = Path(a.golden)
    else:
        sys.path.insert(0, str(ROOT / "src"))
        from ghats_dem import config
        gp = Path(config.GOLDEN_DATASET)
    g = pd.read_parquet(gp, columns=["longitude", "latitude"])
    lon, lat = g["longitude"].to_numpy(float), g["latitude"].to_numpy(float)
    tiles = sorted({(int(x), int(y)) for x, y in zip(np.floor(lat), np.floor(lon))})
    base = ROOT / "data" / "interim" / "dems_extra"
    print(f"{len(g):,} points in {len(tiles)} one-degree tiles ({lat.min():.2f}-{lat.max():.2f} N, {lon.min():.2f}-{lon.max():.2f} E)")
    res = pd.DataFrame(index=np.arange(len(g)))
    problems: list[str] = []
    for s in a.sources:
        cache = base / s
        cache.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        print(f"[{s}] fetching tiles ...", flush=True)
        failed = (get_fab if s == "fab" else (lambda t, c, s=s: get_stac(s, t, c)))(tiles, cache)     # one source failing never stops the others
        res[COLUMN[s]] = sample(s, lon, lat, cache)
        cov = float(res[COLUMN[s]].notna().mean())
        print(f"[{s}] sampled: {cov:.1%} of points have a value ({time.time() - t0:.0f}s)", flush=True)
        if failed or cov < 0.95:
            problems.append(f"{s}: {len(failed)} tile(s) not fetched, coverage {cov:.1%}")
    out = Path(a.out) if a.out else base / "points_extra.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    res.to_parquet(out)
    print("wrote", out)
    if problems:
        print("\nINCOMPLETE:\n  " + "\n  ".join(problems))
        print("Run the same command again: tiles already fetched are kept, only the missing ones are tried. Nothing was merged into the golden dataset.")
        return 2
    if a.merge:
        full = pd.read_parquet(gp)
        bak = gp.with_suffix(".parquet.bak")
        if not bak.exists():
            shutil.copyfile(gp, bak)
        for c in res:
            full[c] = res[c].to_numpy()
        full.to_parquet(gp, index=False)
        print(f"merged {list(res.columns)} into {gp} (backup {bak.name})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
