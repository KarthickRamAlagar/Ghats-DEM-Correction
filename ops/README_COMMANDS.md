# Maths build: run everything (Windows, Git Bash, no Docker)

Always from the project root:  `cd /e/Fahad/Ghats-DEM-Correction`

## The commands you will use

### Separate windows (one Git Bash window each, all from the project root)
```bash
# window 1: API (server)
cd /e/Fahad/Ghats-DEM-Correction
uv run uvicorn main:app --app-dir server --port 8000 --reload

# window 2: client (web page)
cd /e/Fahad/Ghats-DEM-Correction/client
npm run dev

# window 3: extra services (Postgres, Redis, MLflow, Prometheus, Grafana, NGINX)
cd /e/Fahad/Ghats-DEM-Correction
uv run python scripts/ops_services.py start all

# window 4: pretend traffic so Grafana and the Ops page have numbers
cd /e/Fahad/Ghats-DEM-Correction
python scripts/mock_api_usage.py --minutes 10 --rate 4

# any time: proof that everything answers
uv run python scripts/ops_services.py check
```
Before window 3, make `ops/ops_config.json` from the example and set the key in `.env` (one-time setup below).
The Ops System tab looks for Postgres on 5433 and NGINX on 8081 by default (your installed ports). If yours differ, set `PG_ADDR=127.0.0.1:<port>` and `NGINX_URL=http://127.0.0.1:<port>` in `.env`.

### One window instead

```bash
# API + web page only
uv run python scripts/start_all.py

# API + web page + all extra services (Postgres, Redis, MLflow, Prometheus, Grafana, NGINX) + pretend traffic for 10 minutes
uv run python scripts/start_all.py --ops --mock

# same, traffic for 30 minutes, API without auto-reload (lighter on RAM)
uv run python scripts/start_all.py --ops --mock 30 --no-reload

# extra services on their own
uv run python scripts/ops_services.py render          # write the configs (after changing MONITOR_SECRET)
uv run python scripts/ops_services.py start all       # or: start postgres redis
uv run python scripts/ops_services.py status
uv run python scripts/ops_services.py check           # proof file in ops/_rendered/proof_<time>.txt
uv run python scripts/ops_services.py stop all

# pretend traffic on its own (needs the API running)
python scripts/mock_api_usage.py --once
python scripts/mock_api_usage.py --minutes 10 --rate 4

# send the Maths evaluation results to MLflow (MLflow must be running)
uv run python scripts/log_to_mlflow.py
```
Ctrl+C once in the `start_all.py` window stops the API, the web page and the traffic.
`ops_services.py stop all` stops what it started (Postgres and Redis are Windows services: leave them on, or stop from an administrator terminal).
There is no gateway in the Maths build. The API publishes its own monitoring numbers and NGINX is the front door.

## Where to look
- App: http://localhost:5173    Ops page (System tab = one row per tool): http://localhost:5173/#ops
- NGINX front door: http://127.0.0.1:8081    Prometheus: http://127.0.0.1:9090/targets (job `dem-maths-api` must be UP)
- Grafana: http://127.0.0.1:3000 (first login admin / admin), folder "DEM Maths", dashboard "DEM Maths: API and services"
- MLflow: http://127.0.0.1:5000, experiment `dem-maths-evaluation`

## One-time setup

1. Unzip the update, then make your own config (the real one is not committed):
```bash
cp ops/ops_config.example.json ops/ops_config.json
printf '\nops/ops_config.json\nops/_rendered/\nops/run/\nlogs/\n' >> .gitignore
```
2. Open `ops/ops_config.json` and make each folder match where the tool is installed (the example uses the same `C:\ops\...` folders as the ML build). The `service` names are the Windows service names (check with `sc query | grep -i -E "postgres|memurai"`). Ports: change them there too; the API's System tab follows this file when started through `start_all.py`.
3. `.env` in the project root:
```
MONITOR_SECRET=KarthiKeyanFDE21$$$
MONITOR_ALLOW_REMOTE=1
```
(16+ characters; the second must be the number 1.)
4. Install the tools (PowerShell, once). If a winget id is not found, run `winget search <name>` or unzip the tool's Windows download into the `C:\ops\<tool>` folder the config names:
```powershell
winget install -e --id PostgreSQL.PostgreSQL.16
winget install -e --id Memurai.MemuraiDeveloper
```
Prometheus, Grafana, NGINX and windows_exporter: download the Windows zip from each site and unzip into `C:\ops\prometheus`, `C:\ops\grafana`, `C:\ops\nginx`, `C:\ops\windows_exporter` (edit the version folders in `ops_config.json` to match).
```bash
uv pip install mlflow pandas psutil
```
5. Firewall (PowerShell as administrator), keeps the tools reachable from this computer only:
```powershell
New-NetFirewallRule -DisplayName "DEM Maths block inbound" -Direction Inbound -Action Block -Protocol TCP -LocalPort @(3000,5000,5433,6379,8000,8081,9090) -RemoteAddress Any
```

## If something shows "Not running"
| Tool | Look at | Usual cause |
|---|---|---|
| any started by the script | `ops/run/<name>.log` | wrong folder in `ops_config.json` |
| Prometheus target DOWN | http://127.0.0.1:9090/targets | API not on 8000, or key changed: run `render` and restart Prometheus |
| Grafana no dashboard | restart it with `ops_services.py stop grafana` then `start grafana` | configs not rendered |
| Grafana panels empty | run with `--mock` for a minute | no requests yet |
| Postgres / Redis | `sc query <service name>` | service name differs: fix `ops_config.json`, run Git Bash as administrator |
