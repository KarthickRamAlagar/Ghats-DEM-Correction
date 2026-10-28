"""Small shared helpers: safe writes, hashes, source records, logging, timing, retry."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, TypeVar

T = TypeVar("T")


def ensure_dir(path: Path | str) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def atomic_write_text(path: Path | str, text: str) -> Path:
    """Write via a temp file then rename, so an interrupted run never leaves a half-written file."""
    path = Path(path)
    ensure_dir(path.parent)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    return path


def write_json(path: Path | str, obj, indent: int = 2) -> Path:
    return atomic_write_text(path, json.dumps(obj, indent=indent, default=_json_default))


def _json_default(o):
    try:
        import numpy as np

        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if o != o else float(o)
        if isinstance(o, np.ndarray):
            return o.tolist()
    except Exception:  # pragma: no cover
        pass
    if isinstance(o, Path):
        return str(o)
    raise TypeError(f"not JSON serialisable: {type(o)}")


def sha256_file(path: Path | str, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def write_source_record(folder: Path | str, source: str, params: dict, files: Iterable[Path | str] = ()) -> Path:
    """Lineage: SOURCE.json next to downloaded data (what, from where, when, with which settings, file hashes)."""
    folder = ensure_dir(folder)
    rec = {
        "source": source,
        "written_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "params": params,
        "files": [{"name": Path(f).name, "bytes": Path(f).stat().st_size, "sha256": sha256_file(f)} for f in files if Path(f).exists()],
    }
    return write_json(Path(folder) / "SOURCE.json", rec)


def get_logger(name: str, logfile: Path | str | None = None) -> logging.Logger:
    log = logging.getLogger(name)
    if log.handlers:
        return log
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s", "%H:%M:%S")
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    log.addHandler(sh)
    if logfile:
        ensure_dir(Path(logfile).parent)
        fh = logging.FileHandler(logfile, encoding="utf-8")
        fh.setFormatter(fmt)
        log.addHandler(fh)
    return log


def human_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def human_time(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m:02d}m"
    if m:
        return f"{m}m {s:02d}s"
    return f"{s}s"


def disk_free_gb(path: Path | str) -> float:
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free / 1e9


class Progress:
    """Counts finished items and prints elapsed time and a projected total (use it to time ONE item, then trust the estimate)."""

    def __init__(self, total: int, label: str, logger: logging.Logger | None = None):
        self.total, self.label, self.done = total, label, 0
        self.t0 = time.time()
        self.log = logger or get_logger("progress")

    def step(self, note: str = "") -> None:
        self.done += 1
        el = time.time() - self.t0
        eta = el / self.done * (self.total - self.done)
        self.log.info(f"[{self.label}] {self.done}/{self.total} {note} | elapsed {human_time(el)} | projected remaining {human_time(eta)}")


def retry(fn: Callable[[], T], attempts: int = 3, wait_s: float = 5.0, backoff: float = 3.0, what: str = "operation", logger: logging.Logger | None = None) -> T:
    """Call fn(); on any exception wait and retry (network problems are normal over multi-hour runs)."""
    log = logger or get_logger("retry")
    for i in range(1, attempts + 1):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            if i == attempts:
                log.error(f"{what}: giving up after {attempts} attempts ({type(e).__name__}: {e})")
                raise
            w = wait_s * (backoff ** (i - 1))
            log.warning(f"{what}: attempt {i}/{attempts} failed ({type(e).__name__}: {e}); retrying in {w:.0f}s")
            time.sleep(w)
    raise RuntimeError("unreachable")  # pragma: no cover
