"""Start EVERY data download for Tamil Nadu at once, in one window. Resumable: run it again and only what is missing is fetched.

    uv run python scripts/fetch_all.py              # start all streams that can run now
    uv run python scripts/fetch_all.py --list       # show what would start, and why anything is left out
    uv run python scripts/fetch_all.py --only icesat2 cartodem
    uv run python scripts/fetch_all.py --skip gfm osm

Streams (each is a normal script with its own log in logs/fetch_all/<stream>.log):
  icesat2    ICESat-2 ATL08 reference heights (search, then download, 6 granules at a time)
  cartodem   CartoDEM by the Bhoonidhi API            (needs BHOONIDHI_USER_ID / BHOONIDHI_PASSWORD in .env)
  small      boundaries, crop table, population, land-cover tiles, landslides, rainfall, health   (only the missing ones)
  buildings  VIDA building footprints
  power      NASA POWER daily weather (1-degree grid)
  canopy     ETH canopy height tiles (about 1 GB)
  gfm        Copernicus GFM observed flood maps (the biggest download)
  osm        OpenStreetMap roads, rivers, schools, hospitals
  glofas     GloFAS river discharge                    (needs CDSAPI_KEY in .env and the licence accepted)
  demlayers  Copernicus DEM and WorldCover cut to the 20 tiles (Planetary Computer)

If a stream stops with an error (a dropped network, a busy server) it is restarted up to 3 times after a pause. Ctrl+C stops everything;
finished files are kept. Watch the numbers with:  uv run python scripts/progress.py --watch 60
By hand, nothing can automate: the MHA relief-norms PDF (see README section 9).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
RETRIES, PAUSE_S = 3, 90
NO_RETRY = {2, 3}      # exit codes that mean 'a human must look' (nothing found / too many items), so retrying would only waste time


def plan(have: dict, counts: dict) -> list[dict]:
    """Which streams to start. `have`: which credentials exist; `counts`: files already on disk. Pure function (unit-tested)."""
    def ext(*nums):
        return [PY, "etl/external/run_external.py", "--only", *map(str, nums)]
    small = []
    if counts.get("boundaries", 0) < 2: small.append(10)
    if counts.get("apy", 0) < 1: small.append(19)
    if counts.get("worldpop", 0) < 1: small.append(11)
    if counts.get("worldcover", 0) < counts.get("worldcover_needed", 6): small.append(13)
    if counts.get("landslides", 0) < 1: small.append(18)      # hill-slope hazard (Nilgiris, Kodaikanal, the western hills); one small file
    if counts.get("chirps", 0) < counts.get("chirps_needed", 19): small.append(15)
    if counts.get("health", 0) < 1: small.append(20)
    streams = [
        {"name": "icesat2", "cmd": [PY, "etl/01_fetch_icesat2.py", "--workers", "6"], "why": None},
        {"name": "cartodem", "cmd": [PY, "etl/03a_fetch_cartodem_api.py"],
         "why": None if have.get("bhoonidhi") else "BHOONIDHI_USER_ID / BHOONIDHI_PASSWORD missing in .env"},
        {"name": "small", "cmd": ext(*small) if small else None, "why": None if small else "already complete"},
        {"name": "buildings", "cmd": ext(12), "why": None},
        {"name": "water", "cmd": ext(22), "why": None},
        {"name": "power", "cmd": ext(23), "why": None},
        {"name": "canopy", "cmd": ext(24), "why": None},
        {"name": "gfm", "cmd": ext(16), "why": None},
        {"name": "osm", "cmd": ext(14), "why": None},
        {"name": "glofas", "cmd": [PY, "etl/external/17_fetch_glofas.py", "--history"],
         "why": None if have.get("cds") else "CDSAPI_KEY missing in .env"},
        {"name": "demlayers", "cmd": [PY, "etl/04_build_aligned_layers.py", "--sources", "copdem", "worldcover", "--workers", "2"], "why": None},
    ]
    return streams


def on_disk() -> tuple[dict, dict]:
    sys.path.insert(0, str(ROOT / "src"))
    from ghats_dem import config
    from ghats_dem.external.common import worldcover_tiles
    from ghats_dem.regions import build_regions, union_polygon

    ext = config.external_dir
    def n(d, pat):
        return len([f for f in d.glob(pat) if f.is_file() and not f.name.endswith(".part")]) if d.exists() else 0
    cfg = config.load_external_cfg()
    counts = {"boundaries": n(ext("boundaries", "geoboundaries"), "*.geojson"), "apy": n(ext("crops", "apy"), "*.csv"),
              "worldpop": n(ext("population", "worldpop"), "*.tif"), "worldcover": n(ext("landcover", "worldcover"), "*.tif"),
              "worldcover_needed": len(worldcover_tiles(union_polygon(build_regions()))),
              "landslides": n(ext("landslides"), "**/*.csv"), "chirps": n(ext("rainfall", "chirps"), "chirps_*.npz"),
              "chirps_needed": len(cfg["chirps"]["years"]), "health": n(ext("health_facilities"), "*.csv")}
    have = {"bhoonidhi": bool(config.BHOONIDHI_USER_ID and config.BHOONIDHI_PASSWORD), "cds": bool(config.CDSAPI_KEY)}
    return have, counts


def tail(path: Path, n: int = 1) -> str:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").strip().splitlines()
        return lines[-1][:110] if lines else "(no output yet)"
    except OSError:
        return "(no log yet)"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--skip", nargs="*", default=[])
    args = ap.parse_args()

    have, counts = on_disk()
    streams = plan(have, counts)
    chosen, left_out = [], []
    for s in streams:
        why = s["why"] or (f"left out by you" if (args.only is not None and s["name"] not in args.only) or s["name"] in args.skip else None)
        (left_out if why else chosen).append((s, why))
    print("Starting:", ", ".join(s["name"] for s, _ in chosen) or "(nothing)")
    for s, why in left_out:
        print(f"  not started: {s['name']:<10} {why}")
    if args.list or not chosen:
        return

    logs = ROOT / "logs" / "fetch_all"
    logs.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONUTF8": "1"}
    state = {s["name"]: {"cmd": s["cmd"], "proc": None, "tries": 0, "code": None, "retry_at": 0.0, "log": logs / f"{s['name']}.log"} for s, _ in chosen}

    def start(name):
        st = state[name]
        st["tries"] += 1
        f = open(st["log"], "a", encoding="utf-8")
        f.write(f"\n===== start {time.strftime('%Y-%m-%d %H:%M:%S')} (try {st['tries']}) =====\n"); f.flush()
        st["proc"] = subprocess.Popen(st["cmd"], cwd=ROOT, env=env, stdout=f, stderr=subprocess.STDOUT)

    for name in state:
        start(name)
    last = 0.0
    try:
        while True:
            time.sleep(5)
            for name, st in state.items():
                p = st["proc"]
                if p is not None and p.poll() is not None:
                    st["code"], st["proc"] = p.returncode, None
                    if st["code"] != 0 and st["code"] not in NO_RETRY and st["tries"] <= RETRIES:
                        st["retry_at"] = time.time() + PAUSE_S
                elif p is None and st["code"] not in (None, 0) and st["code"] not in NO_RETRY and st["tries"] <= RETRIES and time.time() >= st["retry_at"]:
                    start(name)
            if time.time() - last >= 60:
                last = time.time()
                print(f"\n{time.strftime('%H:%M:%S')}")
                for name, st in state.items():
                    status = "running" if st["proc"] else ("finished" if st["code"] == 0 else (f"waiting to retry (try {st['tries']})" if (st["tries"] <= RETRIES and st["code"] not in NO_RETRY) else f"STOPPED, needs you (exit {st['code']})"))
                    print(f"  {name:<10} {status:<26} {tail(st['log'])}")
            if all(st["proc"] is None and (st["code"] == 0 or st["code"] in NO_RETRY or st["tries"] > RETRIES) for st in state.values()):
                break
    except KeyboardInterrupt:
        print("\nstopping: finished files are kept, run the same command again to continue")
        for st in state.values():
            if st["proc"]:
                st["proc"].terminate()
        time.sleep(3)
        for st in state.values():
            if st["proc"] and st["proc"].poll() is None:
                st["proc"].kill()
        raise SystemExit(130)
    bad = [n for n, st in state.items() if st["code"] != 0]
    print("\nAll streams ended.", "FAILED: " + ", ".join(bad) + f"  (read logs/fetch_all/<stream>.log)" if bad else "Everything exited cleanly. Check completeness: uv run python etl/external/21_check_external.py")
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()
