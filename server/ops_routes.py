"""Developer-only monitoring, served by this Python server (there is no separate gateway in the Maths build).

URL:  /__monitor/<MONITOR_SECRET>/<health|pipeline|overview|quality|lineage>
Rules (same as the gateway they replace): the secret must be at least 16 characters (leave it empty to switch monitoring off); the call must come from this computer
unless MONITOR_ALLOW_REMOTE=1; anything wrong answers the same 404 as a path that does not exist.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import shutil
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware

import state
from paths import DATA, DATA_FINAL, GOLDEN, ROOT

router = APIRouter(prefix="/__monitor")
LOOPBACK = {"127.0.0.1", "::1", "localhost", "testclient"}
_START = time.time()
_lock = threading.Lock()
_calls: deque = deque(maxlen=20000)      # (time, ms, status)


_BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10)   # seconds, Prometheus histogram edges
_by: dict = {}                                                    # (group, status class) -> [count, sum_s, bucket counts...]


def _group(path: str) -> str:
    """/api/sdg/chain/scenario -> sdg (one label per area keeps the metric small)."""
    parts = [x for x in path.split("/") if x]
    return parts[1] if len(parts) > 1 else "root"


def _count(group: str, status: int, ms: float) -> None:
    row = _by.setdefault((group, f"{status // 100}xx"), [0, 0.0] + [0] * (len(_BUCKETS) + 1))
    row[0] += 1
    row[1] += ms / 1000
    sec = ms / 1000
    for i, edge in enumerate(_BUCKETS):
        if sec <= edge:
            row[2 + i] += 1
    row[2 + len(_BUCKETS)] += 1                                   # +Inf


class RequestStats(BaseHTTPMiddleware):
    """Latency and error counting for /api calls. Monitoring calls themselves are not counted."""
    async def dispatch(self, request: Request, call_next):
        t0 = time.perf_counter()
        status = 500
        try:
            resp = await call_next(request)
            status = resp.status_code
            return resp
        finally:
            if request.url.path.startswith("/api"):
                ms = (time.perf_counter() - t0) * 1000
                with _lock:
                    _calls.append((time.time(), ms, status))
                    _count(_group(request.url.path), status, ms)


def _api(window_s: int = 300) -> dict:
    now = time.time()
    with _lock:
        rows = [c for c in _calls if now - c[0] <= window_s]
    if not rows:
        return {"window_s": window_s, "requests": 0, "p50_ms": None, "p95_ms": None, "p99_ms": None, "error_rate": None}
    ms = sorted(r[1] for r in rows)
    q = lambda p: ms[min(len(ms) - 1, int(p * len(ms)))]
    return {"window_s": window_s, "requests": len(rows), "p50_ms": round(q(0.50), 1), "p95_ms": round(q(0.95), 1), "p99_ms": round(q(0.99), 1),
            "error_rate": sum(1 for r in rows if r[2] >= 500) / len(rows)}


def _guard(secret: str, request: Request):
    want = os.environ.get("MONITOR_SECRET", "")
    ok = len(want) >= 16 and hmac.compare_digest(secret.encode(), want.encode())
    host = request.client.host if request.client else ""
    if not (ok and (os.environ.get("MONITOR_ALLOW_REMOTE") == "1" or host in LOOPBACK)):
        raise HTTPException(status_code=404, detail="Not found")


def _newest(d: Path, depth: int = 3, cap: int = 4000):
    best, seen = None, 0
    def walk(p: Path, lvl: int):
        nonlocal best, seen
        try:
            for e in os.scandir(p):
                seen += 1
                if seen > cap:
                    return
                if e.is_dir(follow_symlinks=False):
                    if lvl < depth and e.name not in {".git", "node_modules", "__pycache__", "quality", "lineage"}:
                        walk(Path(e.path), lvl + 1)
                else:
                    m = e.stat().st_mtime
                    best = m if best is None or m > best else best
        except OSError:
            return
    if d.exists():
        walk(d, 1)
    return None if best is None else datetime.fromtimestamp(best, timezone.utc).isoformat()


def _host() -> dict:
    out = {"platform": os.name, "cpus": os.cpu_count()}
    try:
        import psutil
        vm = psutil.virtual_memory()
        out.update({"cpu_percent": psutil.cpu_percent(interval=0.2), "mem_total_gb": round(vm.total / 1e9, 1), "mem_free_gb": round(vm.available / 1e9, 1)})
    except Exception:
        out.update({"cpu_percent": None, "mem_total_gb": None, "mem_free_gb": None})
    try:
        du = shutil.disk_usage(ROOT)
        out["disk"] = {"path": str(ROOT), "total_gb": round(du.total / 1e9, 1), "free_gb": round(du.free / 1e9, 1)}
    except Exception:
        out["disk"] = None
    return out


# ---------------------------------------------------------------- external tools (all optional, all native installs)
import socket
import urllib.request

_TOOLS = [  # key, label, env var, default, kind, path
    ("postgres", "PostgreSQL + PostGIS", "PG_ADDR", "127.0.0.1:5433", "pg", ""),
    ("redis", "Redis", "REDIS_ADDR", "127.0.0.1:6379", "redis", ""),
    ("nginx", "NGINX front door", "NGINX_URL", "http://127.0.0.1:8081", "http", "/nginx-health"),
    ("prometheus", "Prometheus", "PROMETHEUS_URL", "http://127.0.0.1:9090", "http", "/-/ready"),
    ("grafana", "Grafana", "GRAFANA_URL", "http://127.0.0.1:3000", "http", "/api/health"),
    ("mlflow", "MLflow", "MLFLOW_URL", "http://127.0.0.1:5000", "http", "/health"),
]
_probe_cache: dict = {"t": 0.0, "v": []}


def _hostport(addr: str) -> tuple[str, int]:
    addr = addr.replace("redis://", "").replace("postgresql://", "").split("@")[-1].split("/")[0]
    h, _, p = addr.rpartition(":")
    return (h or addr, int(p)) if p.isdigit() else (addr, 0)


def _probe_one(kind: str, target: str, path: str) -> tuple[bool, str]:
    try:
        if kind == "http":
            with urllib.request.urlopen(target.rstrip("/") + path, timeout=1.5) as r:
                return (200 <= r.status < 400), f"HTTP {r.status}"
        host, port = _hostport(target)
        with socket.create_connection((host, port), timeout=1.5) as c:
            c.settimeout(1.5)
            if kind == "pg":                                   # PostgreSQL SSLRequest: any server answers one byte, S or N
                c.sendall(b"\x00\x00\x00\x08\x04\xd2\x16\x2f")
                return c.recv(1) in (b"S", b"N"), f"port {port} answers"
            if kind == "redis":
                c.sendall(b"PING\r\n")
                r = c.recv(32)
                return (r.startswith(b"+PONG") or r.startswith(b"-NOAUTH")), "PONG" if r.startswith(b"+PONG") else "up (needs password)"
        return True, "open"
    except Exception as ex:  # noqa: BLE001
        return False, f"not reachable ({type(ex).__name__})"


def tool_status() -> list[dict]:
    """Up/down for each external tool. Cached 4 s so the 5 s dashboard poll and Prometheus scrapes together never hammer them."""
    if time.time() - _probe_cache["t"] < 4:
        return _probe_cache["v"]
    out = []
    for key, label, env, default, kind, path in _TOOLS:
        ok, detail = _probe_one(kind, os.environ.get(env) or default, path)
        out.append({"key": key, "name": label, "ok": ok, "detail": detail, "optional": True})
    _probe_cache.update(t=time.time(), v=out)
    return out


def metrics_text() -> str:
    """Prometheus text format: what Prometheus scrapes, what Grafana draws."""
    L = ["# HELP dem_http_requests_total API requests by area and status class.", "# TYPE dem_http_requests_total counter"]
    with _lock:
        rows = {k: list(v) for k, v in _by.items()}
    for (g, sc), v in sorted(rows.items()):
        L.append(f'dem_http_requests_total{{area="{g}",status="{sc}"}} {v[0]}')
    L += ["# HELP dem_http_request_seconds API latency histogram.", "# TYPE dem_http_request_seconds histogram"]
    for (g, sc), v in sorted(rows.items()):
        for i, edge in enumerate(_BUCKETS):
            L.append(f'dem_http_request_seconds_bucket{{area="{g}",status="{sc}",le="{edge}"}} {v[2 + i]}')
        L.append(f'dem_http_request_seconds_bucket{{area="{g}",status="{sc}",le="+Inf"}} {v[2 + len(_BUCKETS)]}')
        L.append(f'dem_http_request_seconds_sum{{area="{g}",status="{sc}"}} {v[1]:.6f}')
        L.append(f'dem_http_request_seconds_count{{area="{g}",status="{sc}"}} {v[0]}')
    a = _api(60)
    L += ["# TYPE dem_api_p95_ms_60s gauge", f"dem_api_p95_ms_60s {a['p95_ms'] if a['p95_ms'] is not None else 'NaN'}",
          "# TYPE dem_api_error_rate_60s gauge", f"dem_api_error_rate_60s {a['error_rate'] if a['error_rate'] is not None else 'NaN'}",
          "# TYPE dem_uptime_seconds gauge", f"dem_uptime_seconds {round(time.time() - _START)}"]
    try:
        import psutil
        pr = psutil.Process()
        L += ["# TYPE dem_process_rss_bytes gauge", f"dem_process_rss_bytes {pr.memory_info().rss}",
              "# TYPE dem_process_cpu_percent gauge", f"dem_process_cpu_percent {pr.cpu_percent(None)}"]
    except Exception:  # noqa: BLE001
        pass
    L.append("# HELP dem_service_up 1 when the service answers, 0 when not.")
    L.append("# TYPE dem_service_up gauge")
    L.append('dem_service_up{service="api"} 1')
    L.append(f'dem_service_up{{service="maths_engine"}} {1 if state.engine() is not None else 0}')
    for t in tool_status():
        L.append(f'dem_service_up{{service="{t["key"]}"}} {1 if t["ok"] else 0}')
    return "\n".join(L) + "\n"


def health() -> dict:
    e = state.engine()
    proc = None
    try:
        import psutil
        proc = round(psutil.Process().memory_info().rss / 1e6)
    except Exception:
        pass
    keys = {k: bool(os.environ.get(k)) for k in ("GROQ_API_KEY", "MISTRAL_API_KEY", "OPENROUTER_API_KEY", "CEREBRAS_API_KEY")}
    checks = [
        {"name": "Fitted Maths model", "ok": e is not None, "detail": (e.art.get("version") if e else "run scripts/train_final_maths.py")},
        {"name": "Golden dataset", "ok": GOLDEN.exists(), "detail": f"{GOLDEN.stat().st_size / 1e6:.0f} MB" if GOLDEN.exists() else "data/final/golden_dataset.parquet missing"},
        {"name": "Evaluation results", "ok": state.maths_results() is not None, "detail": "metrics.csv" if state.maths_results() is not None else "run scripts/run_maths_evaluation.py"},
        {"name": "Maths-versus-ML run", "ok": state.compare_results() is not None, "detail": "present" if state.compare_results() is not None else "not run (optional)"},
        {"name": "SDG tables", "ok": (DATA_FINAL / "sdg" / "tn_sdg.json").exists(), "detail": "data/final/sdg/tn_sdg.json" if (DATA_FINAL / "sdg" / "tn_sdg.json").exists() else "run scripts/build_sdg.py"},
        {"name": "EDA precomputed files", "ok": (ROOT / "eda" / "precomputed" / "histograms.json").exists(), "detail": "eda/precomputed" if (ROOT / "eda" / "precomputed" / "histograms.json").exists() else "run eda/compute_eda_page.py"},
        {"name": "Ask Your Data language model", "ok": any(keys.values()), "detail": ", ".join(k for k, v in keys.items() if v) or "no provider key in .env (optional)"},
    ]
    def n_files(d: Path, pat: str) -> int:
        try:
            return sum(1 for _ in d.glob(pat)) if d.exists() else 0
        except OSError:
            return 0
    ext = DATA / "external"
    svc = [
        {"name": "API server (FastAPI)", "ok": True, "detail": f"up {round((time.time() - _START) / 60)} min, pid {os.getpid()}"},
        {"name": "Maths engine", "ok": e is not None, "detail": (e.art.get("technique") if e else "model file not loaded")},
        {"name": "Corrected DEM tiles", "ok": n_files(DATA_FINAL / "corrected_rasters", "corrected_dem_*.tif") > 0, "detail": f"{n_files(DATA_FINAL / 'corrected_rasters', 'corrected_dem_*.tif')} tiles"},
        {"name": "OpenStreetMap river files", "ok": n_files(ext / "osm", "osm_*.json") > 0, "detail": f"{n_files(ext / 'osm', 'osm_*.json')} files"},
        {"name": "VIDA building files", "ok": n_files(ext / "buildings" / "vida", "buildings_*.parquet") > 0, "detail": f"{n_files(ext / 'buildings' / 'vida', 'buildings_*.parquet')} files"},
        {"name": "WorldPop population", "ok": n_files(ext / "population", "**/*.tif") > 0, "detail": f"{n_files(ext / 'population', '**/*.tif')} raster(s)"},
        {"name": "ESA WorldCover tiles", "ok": n_files(ext / "landcover" / "worldcover", "*Map.tif") > 0, "detail": f"{n_files(ext / 'landcover' / 'worldcover', '*Map.tif')} tiles"},
        {"name": "Copernicus GFM flood scenes", "ok": (ext / "flood_observed" / "gfm" / "items.csv").exists(), "detail": "items.csv present" if (ext / "flood_observed" / "gfm" / "items.csv").exists() else "not downloaded"},
        {"name": "Flood by year table", "ok": (DATA_FINAL / "hazard" / "district_exposure_by_year.csv").exists(), "detail": "district_exposure_by_year.csv" if (DATA_FINAL / "hazard" / "district_exposure_by_year.csv").exists() else "run etl/hazard/h04_flood_by_year.py"},
        {"name": "Monitoring (this page)", "ok": True, "detail": "loopback only" if os.environ.get("MONITOR_ALLOW_REMOTE") != "1" else "remote allowed"},
    ]
    svc += tool_status()
    return {"time": datetime.now(timezone.utc).isoformat(), "host": _host(), "server": {"uptime_s": round(time.time() - _START), "rss_mb": proc, "pid": os.getpid()}, "api": _api(), "checks": checks, "services": svc}


def pipeline() -> dict:
    return {"stages": [
        {"name": "Raw downloads (bronze)", "newest": _newest(DATA / "raw")},
        {"name": "External context data", "newest": _newest(DATA / "external")},
        {"name": "Feature tiles (silver)", "newest": _newest(DATA / "interim")},
        {"name": "Golden dataset and splits (gold)", "newest": _newest(DATA_FINAL, 1)},
        {"name": "Evaluation run", "newest": _newest(state.RUN_MATHS)},
        {"name": "Fitted model", "newest": _newest(state.MODEL_PATH.parent)},
        {"name": "SDG tables", "newest": _newest(DATA_FINAL / "sdg")},
    ], "note": "Times are the newest file change in each folder. A missing time means the folder is empty or absent."}


def overview() -> dict:
    r = state.maths_results()
    out: dict = {"dem": None, "uncertainty": None, "transfer": None, "comparison": None, "sdg": None, "serving": None}
    if r:
        sel = r.get("selected")
        def row(stage, tech):
            return next((x for x in (r["stages"].get(stage, {}).get("rows") or []) if x["technique"] == tech), None)
        fz = r["stages"].get("frozen")
        out["dem"] = {"selected": sel, "frozen_n": fz and fz["n"], "raw": row("frozen", "raw"), "chosen": row("frozen", sel), "cv_raw": row("cv", "raw"), "cv_chosen": row("cv", sel),
                      "candidates": (fz or {}).get("rows", []), "bootstrap": r.get("bootstrap")}
        out["transfer"] = {s: {"raw": row(s, "raw"), "chosen": row(s, sel)} for s in ("hills_to_plains", "plains_to_hills") if s in r["stages"]}
    c = state.compare_results()
    if c:
        out["comparison"] = {"maths": c.get("maths_contender"), "ml": c.get("ml_contender"), "timing": c.get("timing"), "verdict": c.get("verdict")}
    p = DATA_FINAL / "sdg" / "tn_sdg.json"
    if p.exists():
        import json
        s = json.loads(p.read_text(encoding="utf-8"))
        t = s["default_threshold_m"]
        st = next((x for x in s["state"] if x["threshold_m"] == t), None)
        acc = next((x for x in s["accuracy"]["rows"] if x["threshold_m"] == t), None)
        out["sdg"] = {"built_utc": s["generated_utc"], "threshold_m": t, "state": st, "accuracy": acc, "n_districts": len(s["districts"]), "district_kind": s["district_kind"], "population": s["population_available"], "datum": s["datum"]}
    e = state.engine()
    if e:
        a = e.art
        out["serving"] = {"model_version": a["version"], "technique": a["technique"], "created_utc": a["created_utc"], "n_train": a["n_train"], "n_features": len(a["feature_cols"]),
                          "size_mb": round(state.MODEL_PATH.stat().st_size / 1e6, 1), "validated": a["validated"]}
    return out


def _sha16(p: Path) -> str | None:
    try:
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
                if f.tell() > 64 << 20:       # first 64 MB only for very large files
                    break
        return h.hexdigest()[:16]
    except OSError:
        return None


def quality() -> dict:
    checks = []
    if GOLDEN.exists():
        try:
            import pyarrow.parquet as pq
            import numpy as np
            f = pq.ParquetFile(GOLDEN)
            names = f.schema_arrow.names
            need = ["latitude", "longitude", "raw_z", "elevation_ref", "elevation_error_signed", "is_gross_outlier"]
            miss = [c for c in need if c not in names]
            checks.append({"name": "Required columns present", "ok": not miss, "detail": "all present" if not miss else f"missing {miss}"})
            t = pq.read_table(GOLDEN, columns=[c for c in need if c in names]).to_pandas()
            checks.append({"name": "Rows", "ok": len(t) > 0, "detail": f"{len(t):,}"})
            inside = ((t["latitude"] >= 8.0) & (t["latitude"] <= 13.6) & (t["longitude"] >= 76.2) & (t["longitude"] <= 80.4)).mean()
            checks.append({"name": "Points inside the Tamil Nadu box", "ok": inside > 0.999, "detail": f"{inside * 100:.2f}%"})
            if "is_gross_outlier" in t:
                checks.append({"name": "Gross outliers flagged", "ok": t["is_gross_outlier"].mean() < 0.15, "detail": f"{t['is_gross_outlier'].mean() * 100:.2f}% (removed by the runner, kept in the file)"})
            err = t["elevation_ref"] - t["raw_z"]
            checks.append({"name": "Target equals elevation_ref - raw_z", "ok": bool(np.allclose(err, t["elevation_error_signed"], atol=1e-3, equal_nan=True)), "detail": "checked on every row"})
            dup = t.duplicated(["latitude", "longitude", "elevation_ref"]).mean()
            checks.append({"name": "Duplicate points", "ok": dup < 0.01, "detail": f"{dup * 100:.2f}%"})
        except Exception as ex:  # noqa: BLE001
            checks.append({"name": "Golden dataset readable", "ok": False, "detail": str(ex)[:150]})
    else:
        checks.append({"name": "Golden dataset present", "ok": False, "detail": "data/final/golden_dataset.parquet missing"})
    for c in checks:
        c["ok"] = bool(c["ok"])                    # numpy booleans (from pandas comparisons) are not JSON serialisable
    tables = []
    if GOLDEN.exists():
        try:
            import pyarrow.parquet as pq
            f = pq.ParquetFile(GOLDEN)
            md = f.metadata
            nulls = cells = 0
            for rg in range(md.num_row_groups):
                for c in range(md.num_columns):
                    st = md.row_group(rg).column(c).statistics
                    cells += md.row_group(rg).num_rows
                    nulls += (st.null_count if st is not None and st.has_null_count else 0)
            dup = next((c for c in checks if c["name"] == "Duplicate points"), None)
            tables.append({"table": str(GOLDEN.relative_to(ROOT)) if str(GOLDEN).startswith(str(ROOT)) else str(GOLDEN), "rows": md.num_rows, "columns": md.num_columns,
                           "cells_filled": (1 - nulls / cells) if cells else None, "duplicates": dup["detail"] if dup else None})
        except Exception:  # noqa: BLE001
            pass
    return {"checks": checks, "tables": tables, "time": datetime.now(timezone.utc).isoformat()}


def lineage() -> dict:
    files = []
    for p in [GOLDEN, DATA_FINAL / "splits.parquet", state.MODEL_PATH, state.MODEL_PATH.parent / "registry.json", DATA_FINAL / "sdg" / "tn_sdg.json", ROOT / "config" / "pipeline.yaml", ROOT / "config" / "sdg_norms.yaml"]:
        if p.exists():
            files.append({"path": str(p.relative_to(ROOT)) if str(p).startswith(str(ROOT)) else str(p), "size_mb": round(p.stat().st_size / 1e6, 2),
                          "modified": datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat(), "sha256_16": _sha16(p)})
    def mt(p):
        return datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat() if p.exists() else None
    reg = {}
    try:
        import json
        rp = state.MODEL_PATH.parent / "registry.json"
        reg = json.loads(rp.read_text(encoding="utf-8")) if rp.exists() else {}
    except Exception:  # noqa: BLE001
        pass
    pred = state.RUN_MATHS / "predictions.parquet"
    gx = ROOT / "config" / "pipeline.yaml"
    cards = [
        {"k": "Source", "ok": GOLDEN.exists(), "v": "ICESat-2 ATL08 laser heights over Tamil Nadu", "d": "golden table rows are laser footprints joined to CartoDEM"},
        {"k": "Collection date", "ok": GOLDEN.exists(), "v": "2018 to 2023 (label years)", "d": "see the label-year table on the Space tab"},
        {"k": "Raw dataset", "ok": (DATA / "raw").exists(), "v": f"{state.golden_rows():,} golden rows" if state.golden_rows() else None, "d": "data/raw is the bronze layer"},
        {"k": "Processing version", "ok": gx.exists(), "v": (_sha16(gx) if gx.exists() else None), "d": "SHA-256 prefix of config/pipeline.yaml"},
        {"k": "Feature version", "ok": GOLDEN.exists(), "v": (_sha16(GOLDEN) if GOLDEN.exists() else None), "d": "SHA-256 prefix of the golden table"},
        {"k": "Model version", "ok": bool(reg.get("version")), "v": reg.get("version"), "d": f"{reg.get('technique', '')}, built {reg.get('created_utc', '')}"},
        {"k": "Predictions", "ok": pred.exists(), "v": ("predictions.parquet" if pred.exists() else None), "d": f"written {mt(pred)}" if pred.exists() else "run scripts/run_maths_evaluation.py"},
        {"k": "Report", "ok": (state.RUN_MATHS / "metrics.csv").exists(), "v": ("metrics.csv, bootstrap.csv, summary.json" if (state.RUN_MATHS / "metrics.csv").exists() else None), "d": f"written {mt(state.RUN_MATHS / 'metrics.csv')}" if (state.RUN_MATHS / "metrics.csv").exists() else ""},
    ]
    return {"files": files, "cards": cards, "note": "sha256 of the first 64 MB of each file. Compare two runs to see which input changed."}


# ---------------------------------------------------------------- the ten metric layers (same shape as the ML Ops page reads)
def _m(label, value, unit=None, note=None):
    if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
        value = None
    return {"label": label, "value": value, "unit": unit, "note": note}


def _layer(lid, name, metrics, note=None, status=None):
    have = [x for x in metrics if x["value"] is not None]
    st = status or ("No data" if not have else ("Has data" if len(have) == len(metrics) else "Partly"))
    return {"id": lid, "name": name, "status": st, "metrics": metrics, "note": note}


def layers() -> dict:
    """Ten metric layers built live from files that exist. A value that was never computed stays null and the page shows "No data"."""
    import json
    ov = overview()
    qual = quality()
    L = []
    notes = []
    chk = {c["name"]: c for c in qual["checks"]}
    L.append(_layer(1, "Data quality", [
        _m("Rows in the golden table", int((chk.get("Rows", {}).get("detail", "").replace(",", "") or 0)) if chk.get("Rows") else None),
        _m("Required columns present", chk["Required columns present"]["ok"] if "Required columns present" in chk else None),
        _m("Points inside the Tamil Nadu box", chk["Points inside the Tamil Nadu box"]["detail"] if "Points inside the Tamil Nadu box" in chk else None),
        _m("Gross outliers flagged", chk["Gross outliers flagged"]["detail"] if "Gross outliers flagged" in chk else None, None, "Removed by the runner, kept in the file"),
        _m("Target equals elevation_ref - raw_z", chk["Target equals elevation_ref - raw_z"]["ok"] if "Target equals elevation_ref - raw_z" in chk else None),
        _m("Duplicate points", chk["Duplicate points"]["detail"] if "Duplicate points" in chk else None),
    ], note="Computed live from the golden table."))

    dem = ov.get("dem") or {}
    raw, ch = dem.get("raw"), dem.get("chosen")
    sel = dem.get("selected")
    if dem:
        L.append(_layer(2, "DEM correction", [
            _m("Technique chosen", sel, None, "Lowest pooled outer-CV RMSE among non-baseline Maths techniques"),
            _m("RMSE raw DEM, frozen strip", raw and raw["rmse"], "m", "Strip never used for fitting, tuning or choosing"),
            _m("RMSE corrected, frozen strip", ch and ch["rmse"], "m"),
            _m("Reduction in RMSE", ch and ch["red"], "%"),
            _m("NMAD corrected, frozen strip", ch and ch["nmad"], "m"),
            _m("90% error limit (LE90), corrected", ch and ch["le90"], "m"),
            _m("R squared, corrected", ch and ch["r2"]),
            _m("95% error limit (P95)", None, "m", "Not computed"),
        ]))
        tr = ov.get("transfer") or {}
        bs = next((x for x in (dem.get("bootstrap") or {}).get("rows", []) if x["technique"] == sel), None)
        L.append(_layer(3, "Spatial validation", [
            _m("Outer spatial CV, raw RMSE", (dem.get("cv_raw") or {}).get("rmse"), "m", "Blocked folds with a buffer"),
            _m("Outer spatial CV, corrected RMSE", (dem.get("cv_chosen") or {}).get("rmse"), "m"),
            _m("Hills to plains, raw RMSE", ((tr.get("hills_to_plains") or {}).get("raw") or {}).get("rmse"), "m", "Train on hills, test on plains"),
            _m("Hills to plains, corrected RMSE", ((tr.get("hills_to_plains") or {}).get("chosen") or {}).get("rmse"), "m"),
            _m("Plains to hills, raw RMSE", ((tr.get("plains_to_hills") or {}).get("raw") or {}).get("rmse"), "m", "Train on plains, test on hills"),
            _m("Plains to hills, corrected RMSE", ((tr.get("plains_to_hills") or {}).get("chosen") or {}).get("rmse"), "m"),
            _m("Gain vs raw, bootstrap 95% interval (m)", (f"{bs['lo']} to {bs['hi']}" if bs else None), None, "Holm-adjusted p = " + str(bs["p"]) if bs else None),
        ], note="Tamil Nadu only: the Western Ghats hills and the east-coast plains. The strip held out is never used for choosing."))
    else:
        L.append(_layer(2, "DEM correction", [_m("Evaluation results", None)], note="Run scripts/run_maths_evaluation.py"))
        L.append(_layer(3, "Spatial validation", [_m("Evaluation results", None)]))

    sd = None
    try:
        import sdg_routes as S
        t = S._table()
        x = t[t["has_flood_data"]]
        tot = S._totals(x)
        top = x.sort_values("need_max", ascending=False, na_position="last").head(8)
        sd = {"totals": tot, "districts_total": int(len(t)), "districts_with_flood_data": int(len(x)), "economics": S._economics(tot),
              "top_districts": [{k: S._clean(r[k]) for k in ("district", "people_exposed", "cropland_ha_exposed", "need_min", "need_max", "coverage")} for r in top.to_dict(orient="records")],
              "assumptions": {"norms": S._norms(), "economy": S._econ()}}
    except Exception as ex:  # noqa: BLE001
        notes.append(f"SDG tables not read: {type(ex).__name__}: {str(ex)[:100]}")
    tt = (sd or {}).get("totals") or {}
    L.append(_layer(4, "SDG 2 (food and farming)", [
        _m("Cropland in observed floods (ever flooded)", tt.get("cropland_ha_exposed"), "ha", "ESA WorldCover class 40 inside the GFM footprint"),
        _m("Share of cropland in the covered districts", (tt["cropland_ha_exposed"] / tt["district_cropland_ha"]) if tt.get("cropland_ha_exposed") is not None and tt.get("district_cropland_ha") else None, "fraction", "Exposure, not crop loss"),
        _m("Crop or yield prediction metrics", None, None, "No crop or yield prediction exists, so none is shown"),
    ], note="Observed flood exposure x cropland, four mapped flood areas only."))
    s = ov.get("sdg") or {}
    a = s.get("accuracy")
    L.append(_layer(5, "SDG 11 (flood and exposure)", [
        _m("People in observed floods", tt.get("people_exposed")),
        _m(f"Low-lying land at or below {s.get('threshold_m')} m, corrected DEM", (s.get("state") or {}).get("low_km2_cor"), "km2", "Terrain what-if"),
        _m("Same, raw DEM", (s.get("state") or {}).get("low_km2_raw"), "km2"),
        _m("F1 of the low-lying call, raw DEM", ((a or {}).get("raw") or {}).get("f1"), None, "Against the ICESat-2 laser height on the frozen strip"),
        _m("F1 of the low-lying call, corrected DEM", ((a or {}).get("cor") or {}).get("f1")),
        _m("IoU, ROC-AUC, PR-AUC, calibration", None, None, "Not computed"),
    ], note="A terrain what-if, not a forecast. Exposure is not casualties and not damage."))
    L.append(_layer(6, "SDG 12 (land and resources)", [_m("Erosion or land-degradation indicators", None, None, "Not built. Slope and land cover only; no erosion claims")], note="Kept as No data on purpose."))
    L.append(_layer(7, "Explainability", [
        _m("Parts of the chosen model", "physics terms + ridge + kriging" if sel == "reg_kriging" else sel, None, "reg_kriging splits exactly into its parts"),
        _m("Per-point explanation", None, None, "Not built for the Maths engine"),
        _m("Spatial attribution maps", None, None, "Not built"),
    ]))
    L.append(_layer(8, "Uncertainty", [
        _m("Bootstrap interval on the gain vs raw", (f"{bs['lo']} to {bs['hi']} m" if dem and bs else None)),
        _m("Prediction interval coverage", None, None, "Not computed for the Maths engine"),
        _m("Uncertainty map", None, None, "Not built"),
    ], note="Only the bootstrap interval on the gain exists."))
    L.append(_layer(9, "System", [_m("CPU, memory, disk, latency, errors", "live", None, "See the System tab, read from the server every few seconds")], status="Live"))
    sv = ov.get("serving") or {}
    gp = GOLDEN
    L.append(_layer(10, "Maths operations", [
        _m("Model version", sv.get("model_version")),
        _m("Technique serving", sv.get("technique")),
        _m("Model built", sv.get("created_utc")),
        _m("Rows the model was fitted on", sv.get("n_train")),
        _m("Inputs used", sv.get("n_features")),
        _m("Model file size", sv.get("size_mb"), "MB"),
        _m("Rows in the current golden table", state.golden_rows()),
        _m("Dataset version (SHA-256 prefix of golden table)", _sha16(gp) if gp.exists() else None),
        _m("Data or prediction drift", None, None, "Not computed"),
    ]))
    secs = {t["id"]: t.get("seconds_per_fold") for t in ((state.maths_results() or {}).get("techniques") or [])}
    return {"created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "version": 1,
            "labels": {"money": "Estimated recovery need, not a release decision.", "flood": "Observed flood exposure and a terrain what-if. Not a forecast.", "exposure": "Exposure is not casualties and not damage."},
            "layers": L,
            "data": {"dem": dem or None, "sdg": sd, "sdg_terrain": s or None, "seconds_per_fold": secs, "serving": sv or None,
                     "extras": extras(),
                     "limits": ["Tamil Nadu only: 8.0 to 13.6 N, 76.2 to 80.4 E.", "Golden heights are ellipsoid heights; a fitted geoid offset converts them before sea-level thresholds.",
                                "Observed floods exist for four areas only; elsewhere the exposure is No data, not zero."]},
            "notes": notes}


def _cached(fn, ttl):
    """Slow readers (the golden table, file hashes) are computed once per ttl seconds, so a refresh or the ten-layer build does not repeat them."""
    box = {"t": 0.0, "v": None}
    def wrapped():
        now = time.time()
        if box["v"] is None or now - box["t"] > ttl:
            box["v"], box["t"] = fn(), now
        return box["v"]
    wrapped.__name__ = fn.__name__
    return wrapped


quality = _cached(quality, 300)
lineage = _cached(lineage, 300)
overview = _cached(overview, 30)


def _golden_names():
    try:
        import pyarrow.parquet as pq
        return pq.ParquetFile(GOLDEN).schema_arrow.names if GOLDEN.exists() else []
    except Exception:
        return []


def extras() -> dict:
    """The plots of the Ops page that need more than the summary tables: error classes, interval coverage, what the model looks at, flood years, label years.
    Everything is read from files the runs wrote; whatever is missing stays None and the page shows No data."""
    import json
    import numpy as np
    import pandas as pd
    out: dict = {"hist": None, "coverage": None, "terrain": None, "importance": None, "flood_years": None, "label_years": None, "stability": None, "timing": None}
    r = state.maths_results()
    sel = (r or {}).get("selected")
    run = state.RUN_MATHS
    pp = run / "predictions.parquet"
    if sel and pp.exists():
        try:
            pr = pd.read_parquet(pp, columns=["stage", "technique", "truth", "pred", "half_width"])
            g = pr[(pr["stage"] == "frozen") & (pr["technique"] == sel)]
            if len(g):
                edges = [0, 1, 2, 3, 5, 8, 12, np.inf]
                labels = ["< 1 m", "1 to 2", "2 to 3", "3 to 5", "5 to 8", "8 to 12", "> 12 m"]
                a_raw = np.abs(g["truth"].to_numpy(float))
                a_cor = np.abs((g["truth"] - g["pred"]).to_numpy(float))
                share = lambda a: [float(((a >= edges[i]) & (a < edges[i + 1])).mean()) for i in range(len(labels))]
                out["hist"] = {"labels": labels, "raw": share(a_raw), "corrected": share(a_cor), "n": int(len(g)), "technique": sel,
                               "within_2m": {"raw": float((a_raw < 2).mean()), "corrected": float((a_cor < 2).mean())}}
        except Exception as ex:  # noqa: BLE001
            out["hist_error"] = str(ex)[:120]
    ic = run / "interval_coverage.csv"
    if ic.exists():
        try:
            d = pd.read_csv(ic)
            out["coverage"] = {"target": float(d["target"].iloc[0]) if "target" in d and len(d) else 0.9,
                               "rows": [{"stage": x.stage, "technique": x.technique, "coverage": float(x.coverage), "mean_half_width": float(x.mean_half_width), "n": int(x.n)} for x in d.itertuples()]}
        except Exception as ex:  # noqa: BLE001
            out["coverage_error"] = str(ex)[:120]
    tb = run / "terrain_breakdown.csv"
    if tb.exists() and sel:
        try:
            d = pd.read_csv(tb)
            d = d[(d["technique"] == sel)]
            st = "frozen" if (d["stage"] == "frozen").any() else (d["stage"].iloc[0] if len(d) else None)
            d = d[d["stage"] == st] if st else d
            out["terrain"] = [{"by": x["by"], "class": x["class"], "n": int(x["n"]), "rmse": float(x["rmse"]), "rmse_raw": float(x["rmse_raw"])} for x in d.to_dict("records")]
        except Exception as ex:  # noqa: BLE001
            out["terrain_error"] = str(ex)[:120]
    e = state.engine()
    if e is not None:
        gi = e.global_importance() or {}
        f = gi.get("features") or {}
        t = gi.get("terms") or {}
        if f or t:
            out["importance"] = {"features": [{"name": k, "value": float(v)} for k, v in list(f.items())[:14]], "terms": [{"name": k, "value": float(v)} for k, v in t.items()]}
    ps = run / "parameter_stability.csv"
    if ps.exists():
        try:
            d = pd.read_csv(ps)
            num = d.select_dtypes("number").drop(columns=["fold"], errors="ignore")
            out["stability"] = [{"parameter": c, "mean": float(num[c].mean()), "sd": float(num[c].std(ddof=0)), "folds": int(num[c].notna().sum())} for c in num.columns if num[c].notna().any()][:14]
        except Exception:  # noqa: BLE001
            pass
    tm = run / "timing.csv"
    if tm.exists():
        try:
            out["timing"] = pd.read_csv(tm).round(3).to_dict("records")
        except Exception:  # noqa: BLE001
            pass
    fy = DATA_FINAL / "hazard" / "district_exposure_by_year.csv"
    if fy.exists():
        try:
            d = pd.read_csv(fy)
            g = d.groupby(["year", "bound"]).agg(people=("people_exposed", "sum"), crop_km2=("cropland_km2_exposed", "sum")).reset_index()
            years = sorted(int(y) for y in g["year"].unique())
            def ser(b, col):
                m = g[g["bound"] == b].set_index("year")[col]
                return [None if y not in m.index else float(m[y]) for y in years]
            import sdg_routes as S
            def need(b):
                lo, hi = [], []
                for pv, cv in zip(ser(b, "people"), ser(b, "crop_km2")):
                    if pv is None:
                        lo.append(None); hi.append(None); continue
                    m = S._money(pv, None if cv is None else cv * 100.0)["need"]
                    lo.append(m[0]); hi.append(m[1])
                return lo, hi
            lo_l, hi_l = need("lower"); lo_u, hi_u = need("upper")
            out["flood_years"] = {"years": years, "people_lower": ser("lower", "people"), "people_upper": ser("upper", "people"),
                                  "crop_ha_lower": [None if v is None else v * 100.0 for v in ser("lower", "crop_km2")], "crop_ha_upper": [None if v is None else v * 100.0 for v in ser("upper", "crop_km2")],
                                  "need_low_lower": lo_l, "need_high_lower": hi_l, "need_low_upper": lo_u, "need_high_upper": hi_u}
        except Exception as ex:  # noqa: BLE001
            out["flood_years_error"] = str(ex)[:120]
    names = _golden_names()
    if "source_year" in names:
        try:
            import pyarrow.parquet as pq
            yr = pq.read_table(GOLDEN, columns=["source_year"]).to_pandas()["source_year"].value_counts().sort_index()
            im = next((c for c in names if "imagery_year" in c or c in ("s2_year", "composite_year")), None)
            out["label_years"] = {"rows": [{"year": int(y), "rows": int(n), "imagery_year": None} for y, n in yr.items()], "imagery_column": im}
        except Exception:  # noqa: BLE001
            pass
    return out


extras = _cached(extras, 300)

_FN = {"health": health, "pipeline": pipeline, "overview": overview, "quality": quality, "lineage": lineage, "layers": layers}


@router.get("/{secret}/metrics")
def metrics(secret: str, request: Request):
    _guard(secret, request)
    from fastapi.responses import PlainTextResponse
    return PlainTextResponse(metrics_text(), media_type="text/plain; version=0.0.4")


@router.get("/{secret}/{name}")
def get(secret: str, name: str, request: Request):
    _guard(secret, request)
    if name not in _FN:
        raise HTTPException(status_code=404, detail="Not found")
    try:
        return _FN[name]()
    except Exception as ex:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"{name} failed: {type(ex).__name__}: {str(ex)[:300]}")
