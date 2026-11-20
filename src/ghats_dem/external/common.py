"""Shared helpers for the external-data fetchers: web access with retries, resumable downloads, provenance records, pieces, tiles.

Everything that does not touch the network is a pure function and is unit-tested (tests/unit/test_external.py).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import time
import urllib.request
from pathlib import Path
from typing import Iterable, Iterator

from shapely.geometry import box

from ghats_dem import config
from ghats_dem.io_utils import atomic_write_text, get_logger

UA = {"User-Agent": "ghats-dem-math/1.0 (university research)"}
log = get_logger("external")


# ----------------------------------------------------------------------------- region boxes and pieces
def region_box() -> tuple[float, float, float, float]:
    """(W, S, E, N) of the study area from config/external.yaml: explicit box or the corridors' bounds plus margin."""
    cfg = config.load_external_cfg()
    if cfg["region_box"] != "auto":
        return tuple(float(x) for x in cfg["region_box"])
    from ghats_dem.regions import build_regions, union_polygon

    w, s, e, n = union_polygon(build_regions()).bounds
    m = float(cfg["margin_deg"])
    return (round(w - m, 4), round(s - m, 4), round(e + m, 4), round(n + m, 4))


def frange(a: float, b: float, step: float) -> Iterator[tuple[float, float]]:
    """Consecutive (start, end) intervals of width `step` covering [a, b)."""
    n = max(int(math.ceil((b - a) / step - 1e-9)), 0)
    for i in range(n):
        yield round(a + i * step, 6), round(min(a + (i + 1) * step, b), 6)


def _overlaps(poly, b) -> bool:
    """True when the two shapes share area (boxes that only touch along an edge or corner do not count)."""
    return poly.intersects(b) and not poly.touches(b)


def pieces_in_polygon(poly, step: float) -> list[tuple[float, float, float, float]]:
    """(x0, x1, y0, y1) pieces of width `step`, snapped to multiples of `step`, that overlap `poly`."""
    w, s, e, n = poly.bounds
    w0, s0 = math.floor(w / step) * step, math.floor(s / step) * step
    out = []
    for y0, y1 in frange(s0, n, step):
        for x0, x1 in frange(w0, e, step):
            if _overlaps(poly, box(x0, y0, x1, y1)):
                out.append((x0, x1, y0, y1))
    return out


def worldcover_tile_name(lat: float, lon: float) -> str:
    """ESA WorldCover 3-degree tile that contains (lat, lon): named by its south-west corner, e.g. N09E075."""
    la, lo = int(math.floor(lat / 3) * 3), int(math.floor(lon / 3) * 3)
    return f"{'N' if la >= 0 else 'S'}{abs(la):02d}{'E' if lo >= 0 else 'W'}{abs(lo):03d}"


def worldcover_tiles(poly) -> list[str]:
    w, s, e, n = poly.bounds
    out = []
    for la in range(int(math.floor(s / 3) * 3), int(math.ceil(n / 3) * 3), 3):
        for lo in range(int(math.floor(w / 3) * 3), int(math.ceil(e / 3) * 3), 3):
            if _overlaps(poly, box(lo, la, lo + 3, la + 3)):
                out.append(worldcover_tile_name(la + 0.5, lo + 0.5))
    return out


# ----------------------------------------------------------------------------- dates
def month_chunks(start: dt.date, end: dt.date, months: Iterable[int]) -> Iterator[tuple[dt.date, dt.date]]:
    """Calendar-month windows between start and end, only for the wanted months."""
    months = set(months)
    d = dt.date(start.year, start.month, 1)
    while d <= end:
        nxt = dt.date(d.year + (d.month == 12), d.month % 12 + 1, 1)
        if d.month in months:
            a, b = max(d, start), min(nxt - dt.timedelta(days=1), end)
            if a <= b:
                yield a, b
        d = nxt


def daily_dates(years: Iterable[int], months: Iterable[int], today: dt.date | None = None) -> list[dt.date]:
    """Every calendar day of the wanted months in the wanted years, never later than `today`."""
    today = today or dt.date.today()
    out = []
    for y in years:
        for m in months:
            d = dt.date(y, m, 1)
            while d.month == m:
                if d <= today:
                    out.append(d)
                d += dt.timedelta(days=1)
    return out


def chirps_url(day: dt.date, base: str | None = None) -> str:
    base = base or config.load_external_cfg()["chirps"]["base"]
    return f"{base}/{day.year}/chirps-v3.0.sat.{day:%Y.%m.%d}.tif"


# ----------------------------------------------------------------------------- web
def http_get(url: str, data: bytes | None = None, timeout: int = 120, tries: int = 4, headers: dict | None = None) -> bytes:
    last = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={**UA, **(headers or {})})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001 - network hiccup: wait and retry
            last = e
            time.sleep(3 * (k + 1))
    raise RuntimeError(f"GET failed after {tries} tries: {url[:100]} ({type(last).__name__}: {str(last)[:100]})")


def http_json(url: str, **kw):
    return json.loads(http_get(url, **kw).decode("utf-8"))


def download_file(url: str, dest: Path, tries: int = 4, timeout: int = 120) -> str:
    """Resumable-by-skip, atomic download. Returns 'ok', 'skip' or 'FAILED: ...'."""
    dest = Path(dest)
    if any(c in dest.name for c in '*?<>|"'):               # a wildcard or illegal character in the name (some catalogue links carry one): cannot exist on Windows
        return f"FAILED: illegal characters in file name {dest.name[:60]}"
    try:
        if dest.exists() and dest.stat().st_size > 0:
            return "skip"
        dest.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return f"FAILED: {type(e).__name__}: {str(e)[:80]}"
    tmp = dest.with_name(dest.name + ".part")
    last = ""
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r, open(tmp, "wb") as f:
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
            os.replace(tmp, dest)
            return "ok"
        except Exception as e:  # noqa: BLE001
            last = f"{type(e).__name__}: {str(e)[:80]}"
            time.sleep(2 * (k + 1))
    try:
        tmp.unlink(missing_ok=True)
    except OSError:
        pass
    return f"FAILED: {last}"


# ----------------------------------------------------------------------------- provenance
def sha256_of(path: Path, chunk: int = 1 << 22) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def write_source(folder: Path, info: dict, files: Iterable[Path] = ()) -> Path:
    """SOURCE.json next to the data: where it came from, when, under which licence (+ SHA-256 of small named files)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rec = {**info, "downloaded_on": dt.date.today().isoformat()}
    sums = {Path(f).name: sha256_of(Path(f)) for f in files if Path(f).exists() and Path(f).stat().st_size < 3_000_000_000}
    if sums:
        rec["sha256"] = sums
    p = folder / "SOURCE.json"
    atomic_write_text(p, json.dumps(rec, indent=2, default=str))
    return p
