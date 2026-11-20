# Convenience shortcuts. Git Bash on Windows usually has NO `make` - every target is just a `uv run ...` line,
# so you can copy the command instead (the README lists them all).
PY = uv run python

setup:            ## install everything (about 3-5 min the first time)
	uv sync

preflight:        ## check python, packages, disk, credentials, internet
	$(PY) scripts/preflight.py

test:             ## fast unit tests (seconds)
	uv run pytest tests/unit

test-all:         ## unit tests + synthetic end-to-end run (about 2 min)
	uv run pytest tests/unit && uv run pytest tests/integration -m slow

smoke-test:       ## live checks of every data service (about 5 min, needs .env credentials)
	$(PY) scripts/smoke_tests/test_power.py
	$(PY) scripts/smoke_tests/test_earthdata.py
	$(PY) scripts/smoke_tests/test_planetary_computer.py
	$(PY) scripts/smoke_tests/test_bhuvan.py

atl08-fields:     ## download one granule and print its field names / datum evidence
	$(PY) scripts/smoke_tests/test_atl08_fields.py

checklist:        ## list of CartoDEM tiles to download by hand
	$(PY) etl/03_index_cartodem.py --checklist

fetch-icesat2:    ## hours; resumable
	$(PY) etl/01_fetch_icesat2.py

etl:              ## stages 02-07 (after fetching and CartoDEM are in place)
	$(PY) scripts/run_pipeline.py --from 02 --to 07

external-dry:     ## count what every external fetcher would download (no downloads)
	$(PY) etl/external/run_external.py --dry-run

external:         ## all external datasets (hours; heavy ones: 12 buildings, 14 osm, 16 gfm; use --skip to leave some out)
	$(PY) etl/external/run_external.py

fetch-all:        ## start every download in parallel (resumable); see scripts/fetch_all.py
	$(PY) scripts/fetch_all.py

progress:         ## download progress, speed and time left (watch: uv run python scripts/progress.py --watch 60)
	$(PY) scripts/progress.py

external-check:   ## inventory of data/external, lists what is missing
	$(PY) etl/external/21_check_external.py

eda:
	$(PY) eda/run_all.py

.PHONY: fetch-all progress external-dry external external-check setup preflight test test-all smoke-test atl08-fields checklist fetch-icesat2 etl eda
