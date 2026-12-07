"""Start the Maths build with ONE command: Python API (8000) and the React client (5173); optionally the extra services and mock traffic.
Run from the repo root:   uv run python scripts/start_all.py
Options:  --only api,client      start only some          --skip client     leave one out
          --no-reload            run the API without auto-reload (lighter on RAM)
          --ops                  also start the extra services listed in ops/ops_config.json (Postgres, Redis, MLflow, Prometheus, Grafana, NGINX, ...)
          --mock [MINUTES]       when the API answers, send pretend traffic (default 10 min) so the dashboards have numbers
Same thing by hand, one Git Bash window each, all from the repo root:
  window 1 (API):      uv run uvicorn main:app --app-dir server --port 8000 --reload
  window 2 (client):   cd client && npm run dev
  window 3 (services): uv run python scripts/ops_services.py start all
  window 4 (traffic):  python scripts/mock_api_usage.py --minutes 10 --rate 4
  any time (proof):    uv run python scripts/ops_services.py check
Press Ctrl+C once: everything started here is stopped. Output lines are tagged [api] [client] [mock].
There is no gateway in the Maths build: the API publishes its own monitoring numbers, NGINX (with --ops) is the front door.
Never prints the monitor secret. Changes no data."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
WIN = os.name == "nt"


def ops_cfg() -> dict:
    f = ROOT / "ops" / "ops_config.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except Exception:  # noqa: BLE001
        return {}


def port_busy(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.4)
        return s.connect_ex(("127.0.0.1", port)) == 0


def up(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2) as r:
            return r.status < 500
    except Exception:  # noqa: BLE001
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description="Start API and client together")
    ap.add_argument("--only", default="", help="comma list: api,client")
    ap.add_argument("--skip", default="", help="comma list to leave out")
    ap.add_argument("--no-reload", action="store_true")
    ap.add_argument("--ops", action="store_true", help="also start the extra services from ops/ops_config.json")
    ap.add_argument("--mock", nargs="?", const=10.0, type=float, default=None, help="send pretend traffic for N minutes (default 10)")
    a = ap.parse_args()
    cfg = ops_cfg()
    ports = {"api": 8000, **cfg.get("ports", {})}
    npm = shutil.which("npm.cmd" if WIN else "npm") or shutil.which("npm")
    parts = {
        "api": {"cwd": ROOT, "port": ports["api"], "check": f"http://127.0.0.1:{ports['api']}/api/sdg/meta", "need": ROOT / "server" / "main.py",
                "cmd": [sys.executable, "-m", "uvicorn", "main:app", "--app-dir", "server", "--port", str(ports["api"])] + ([] if a.no_reload else ["--reload"])},
        "client": {"cwd": ROOT / "client", "port": 5173, "check": "http://localhost:5173/", "need": ROOT / "client" / "node_modules",
                   "cmd": [npm, "run", "dev"], "hint": "cd client && npm install"},
    }
    want = [p for p in (a.only.split(",") if a.only else list(parts)) if p in parts and p not in a.skip.split(",")]
    for name in want:
        p = parts[name]
        if not p["need"].exists():
            print(f"STOP: {p['need'].relative_to(ROOT)} not found." + (f" Run: {p['hint']}" if p.get("hint") else " Run this from the repo root."))
            return 1
        if name == "client" and not npm:
            print("STOP: npm was not found. Install Node.js first.")
            return 1
        if port_busy(p["port"]):
            print(f"STOP: port {p['port']} is already in use ({name}). Close the other terminal that runs it, then try again.")
            return 1

    if a.ops:
        if not (ROOT / "ops" / "ops_config.json").exists():
            print("STOP: ops/ops_config.json not found. Copy ops/ops_config.example.json to ops/ops_config.json and fix the folders.")
            return 1
        print("Starting the extra services (ops/ops_config.json) ...\n", flush=True)
        subprocess.run([sys.executable, str(ROOT / "scripts" / "ops_services.py"), "start", "all"], cwd=str(ROOT))
        print(flush=True)

    # the API's System tab asks each tool on the ports from ops_config.json
    env = dict(os.environ)
    p_ = {"postgres": 5433, "redis": 6379, "nginx": 8081, "prometheus": 9090, "grafana": 3000, "mlflow": 5000, **cfg.get("ports", {})}
    env.update(PG_ADDR=f"127.0.0.1:{p_['postgres']}", REDIS_ADDR=f"127.0.0.1:{p_['redis']}", NGINX_URL=f"http://127.0.0.1:{p_['nginx']}",
               PROMETHEUS_URL=f"http://127.0.0.1:{p_['prometheus']}", GRAFANA_URL=f"http://127.0.0.1:{p_['grafana']}", MLFLOW_URL=f"http://127.0.0.1:{p_['mlflow']}",
               PYTHONUNBUFFERED="1")

    procs: dict[str, subprocess.Popen] = {}

    def pump(name, pipe):
        for line in iter(pipe.readline, ""):
            print(f"[{name}] {line.rstrip()}", flush=True)

    def stop_all():
        for pr in procs.values():
            if pr.poll() is None:
                try:
                    if WIN:
                        subprocess.run(["taskkill", "/PID", str(pr.pid), "/T", "/F"], capture_output=True)
                    else:
                        os.killpg(pr.pid, signal.SIGTERM)
                except Exception:  # noqa: BLE001
                    pass
        end = time.time() + 6
        while time.time() < end and any(pr.poll() is None for pr in procs.values()):
            time.sleep(0.2)
        for pr in procs.values():
            if pr.poll() is None:
                try:
                    pr.kill()
                except Exception:  # noqa: BLE001
                    pass

    def launch(name, cmd, cwd):
        kw = dict(cwd=str(cwd), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", bufsize=1)
        if WIN:
            kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            kw["start_new_session"] = True
        procs[name] = subprocess.Popen(cmd, **kw)
        threading.Thread(target=pump, args=(name, procs[name].stdout), daemon=True).start()

    print("Starting:", ", ".join(want), "  (Ctrl+C stops everything)\n", flush=True)
    for name in want:
        launch(name, parts[name]["cmd"], parts[name]["cwd"])
        if name == "api":
            time.sleep(0.5)

    def report():
        t0 = time.time()
        shown: set = set()
        while time.time() - t0 < 90 and len(shown) < len(want):
            for name in want:
                if name not in shown and up(parts[name]["check"]):
                    shown.add(name)
                    print(f"\n  OK  {name:<8} is answering at {parts[name]['check']}\n", flush=True)
            time.sleep(1)
        if len(shown) == len(want):
            print("  Everything is up.  App: http://localhost:5173   (developer dashboard: http://localhost:5173/#ops)\n", flush=True)
            if a.mock is not None and "api" in want:
                print(f"  Sending pretend traffic for {a.mock:g} min (scripts/mock_api_usage.py) ...\n", flush=True)
                launch("mock", [sys.executable, "-u", str(ROOT / "scripts" / "mock_api_usage.py"), "--minutes", str(a.mock), "--base", f"http://127.0.0.1:{ports['api']}/api"], ROOT)
        else:
            print("  Not answering yet: " + ", ".join(n for n in want if n not in shown) + ". Read the lines above for the reason.\n", flush=True)
    threading.Thread(target=report, daemon=True).start()

    try:
        while True:
            for name, pr in list(procs.items()):
                if pr.poll() is not None:
                    if name == "mock":                      # the mock run ending is normal, the rest keeps running
                        procs.pop(name)
                        continue
                    print(f"\n[{name}] stopped with code {pr.returncode}. Stopping the others.", flush=True)
                    stop_all()
                    return pr.returncode or 1
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nStopping all...", flush=True)
        stop_all()
        print("Stopped.  (Windows services Postgres and Redis keep running; MLflow, Prometheus, Grafana, NGINX started with --ops: uv run python scripts/ops_services.py stop all)")
        return 0


if __name__ == "__main__":
    sys.exit(main())
