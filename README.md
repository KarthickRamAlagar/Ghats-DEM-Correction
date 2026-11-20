# DEM correction by mathematical methods, Tamil Nadu (Math for Data Science term project)

Correct **CartoDEM** against **ICESat-2 ATL08** over **Tamil Nadu** with physics and numerical optimisation only (no machine-learning models).
Same idea as the plains project (fetch, align, merge, audit, correct, report); different region and different techniques.

This zip contains **Phase 1: the complete data code base** (folder structure, ETL, scripts, `src` package, EDA, tests).
Phase 2 folders (`numerics/ physics/ server/ client/ gateway/ ops/ evidence/ reports/`) are placeholders until the golden dataset exists.

> **Where it was tested.** Unit tests (70) and a synthetic end-to-end run (stages 02 to 07 and all EDA scripts, one real-size tile) pass.
> The Copernicus DEM, WorldCover and Sentinel-2 fetchers were run against the live Planetary Computer on one real tile (N11E076).
> **Not yet run against live services: NASA Earthdata/ICESat-2 (no credentials in the build sandbox), Bhuvan (manual download), Copernicus Data Space (optional Sentinel-1).**
> That is why Step 7 (smoke tests) exists. Do not start the multi-hour downloads before it passes.

---

## Study region: Tamil Nadu only

The study region is **one region, the state of Tamil Nadu** (boundary: geoBoundaries ADM1, bundled in `config/boundaries/tamil_nadu.geojson`). Fetching both Ghats was too large for the time left.
Measured with the real boundary: **20 one-degree tiles instead of 85**, 240 building pieces instead of 861, 66 OSM pieces instead of 255, 4 flood focus boxes in Tamil Nadu instead of 5 across India.

Decisions: the region key is `tamil_nadu` (use `--region all`); **Sentinel-1 and Sentinel-2 are ON** (`sentinel1.enabled`, `sentinel2.enabled` in `config/pipeline.yaml`; Sentinel-2 takes hours for 20 tiles, about 25 min per tile per worker); validation uses 5 latitude strips with a frozen strip; a hills-versus-plains test replaces any cross-region test in Phase 2.

**Starting again, in order:**
1. Old ICESat-2 point files (cut to the Ghats corridors) must not count as "done": `etl/01` now detects this by itself and moves them to `points_by_granule_OLD_REGION_<time>` (kept, delete when sure). Nothing to do by hand; the old saved search is ignored automatically because the tiles differ.
2. Keep these, they already cover Tamil Nadu: boundaries, APY, health facilities, CHIRPS rainfall (a wider window, cropped later), WorldCover tiles already downloaded.
3. `uv run python scripts/preflight.py` shows `tamil_nadu 20 tiles`; then `uv run python etl/01_fetch_icesat2.py --search-only` (about 10 to 15 min, the saved search is reused afterwards) and `uv run python etl/01_fetch_icesat2.py --workers 6`.
4. `uv run python etl/03_index_cartodem.py --checklist` gives the 20 CartoDEM tiles to download by hand.
5. The remaining external datasets: `uv run python etl/external/run_external.py --skip 10 15 17 19 20`.

---

## What this code base fetches (all of it)

**A. For the DEM-correction engine (sections 5 to 8)**

| Dataset | Source | How |
|---|---|---|
| CartoDEM (the DEM being corrected) | Bhuvan / Bhoonidhi | by hand (no API) |
| ICESat-2 ATL08 terrain heights (the reference) | NASA Earthdata | `etl/01` |
| Copernicus DEM GLO-30 (second DEM) | Planetary Computer | `etl/04` |
| Sentinel-2 L2A dry-season composite | Planetary Computer | `etl/04` |
| ESA WorldCover as per-cell fractions | Planetary Computer | `etl/04` |
| Canopy height | GLAD / ETH GeoTIFFs | by hand |
| Sentinel-1 radar (off by default) | Copernicus Data Space | `etl/04` |

**B. External datasets for the hazard and exposure engines (section 9)**

| Dataset | Used by | Source | Script |
|---|---|---|---|
| State and district boundaries (ADM1, ADM2) | all engines | geoBoundaries | `etl/external/10` |
| Population 2020, 100 m | exposure | WorldPop | `11` |
| Building footprints | exposure | VIDA (Google + Microsoft) | `12` |
| Land cover, raw 10 m tiles | exposure, crops | ESA WorldCover | `13` |
| Roads, rivers, bridges, schools, hospitals, shelters | exposure, access | OpenStreetMap | `14` |
| Daily rainfall 2007 to 2025 (June to December) | landslide and flood triggers | CHIRPS v3.0 | `15` |
| Observed flood maps (4 Tamil Nadu focus boxes) | flood engine validation | Copernicus GFM | `16` |
| River discharge history and forecast | flood engine | GloFAS (needs `CDSAPI_KEY`) | `17` |
| Landslide inventory | landslide engine validation | NASA GLC / COOLR | `18` |
| District crop area, production, yield | crop-loss exposure | India Data Portal APY | `19` |
| Health facilities | exposure, access | data.gov.in NIN (needs `DATA_GOV_IN_KEY`) | `20` |
| Relief cost norms (PDF) | recovery-need engine | MHA SDRF/NDRF | by hand |

Once A and B are on disk, everything else is running the engines one at a time on that data.

---

## 0. Before you start

| Need | Why |
|---|---|
| Windows with **Git for Windows** (gives Git Bash) | all commands below are for Git Bash |
| **100 GB free disk** for Tamil Nadu (with Sentinel-2 and all four flood boxes; 40 GB is enough without them) | rasters per tile and the GFM flood maps; see section 10 |
| **16 GB RAM** (8 GB works with `--workers 1`) | one tile needs about 4.5 GB; Sentinel-2 about 1.5 GB |
| Internet that can reach NASA Earthdata, Microsoft Planetary Computer, PyPI | `uv run python scripts/preflight.py` tests this |
| Your usual accounts: NASA Earthdata, Bhuvan (and Copernicus Data Space only if you want Sentinel-1) | the same credentials as the plains project |
| Keep the computer **awake** (power settings: never sleep) | downloads run for many hours, but every stage is resumable |

Every command is typed in **Git Bash**, from the project folder, with `uv run python ...` (never plain `python`).

---

## 1. Install (one time, about 10 minutes)

```bash
# 1a. unzip (Windows 10+ has tar that reads zip; or right-click the zip > Extract All)
tar -xf GHATS_DEM_MATH.zip
cd GHATS_DEM_MATH

# 1b. install uv (the package manager). ~1 min. Close and reopen Git Bash afterwards.
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
uv --version            # should print a version

# 1c. install Python 3.12 and every library exactly as locked in uv.lock. ~3-6 min
uv sync
```
If the faculty network blocks the installer: `pip install uv` works too. If `uv sync` cannot download, ask IT to allow `pypi.org` and `files.pythonhosted.org`.

## 2. Credentials (2 minutes)

```bash
cp .env.example .env
notepad .env            # fill in the same values as the plains project, save, close
```
Fill `EARTHDATA_USERNAME/PASSWORD` (needed). `BHUVAN_*` is only for your own reference when downloading CartoDEM. `CDSE_*` only if you enable Sentinel-1.
**Never copy the old project's `.env` files onto the faculty machine, and never email or commit your `.env`** (`.gitignore` already excludes it).
To keep the big data on another drive, set `GHATS_DATA_ROOT=D:/ghats_data` in `.env`.

## 3. Preflight and tests (about 3 minutes)

```bash
uv run python scripts/preflight.py        # ~30 s. Every line OK/WARN/FAIL. Fix FAILs first.
uv run pytest tests/unit                  # ~30-60 s. All must pass.
uv run pytest tests/integration -m slow   # optional, 2-5 min, needs ~3 GB temp disk: synthetic run of the whole chain
```

## 4. Smoke tests of the live services (about 6 minutes)

```bash
uv run python scripts/smoke_tests/test_power.py              # ~10 s   CPU, RAM, disk, speed
uv run python scripts/smoke_tests/test_earthdata.py          # ~20 s   Earthdata login + ATL08 search
uv run python scripts/smoke_tests/test_planetary_computer.py # ~1 min  Copernicus DEM, Sentinel-2, WorldCover
uv run python scripts/smoke_tests/test_bhuvan.py             # ~5 s    only checks the login variables and site reachability
uv run python scripts/smoke_tests/test_atl08_fields.py       # ~2 min  downloads ONE granule (~100 MB) and prints its field names
```
**Read the output of `test_atl08_fields.py`.** It prints every field path inside a real granule and two checks I could not do offline:
* is `terrain_flg` really 0/1 (the filter keeps 0)? If the values look different, change `terrain_flg_good` in `config/pipeline.yaml`.
* `h_te_best_fit - dem_h` and the `geoid` value show which vertical datum the heights use. A median near 0 means no datum problem.
If a field is reported `None`, the extractor leaves that column empty and the matching filter is switched off automatically (it is listed, never silent).

Optional, only for Sentinel-1: `uv run python scripts/smoke_tests/test_cdse.py`.

## 5. The tile list and CartoDEM (by API, about 10 to 20 minutes; the portal clicking below is the fallback)

**Fastest route (new, 20 Nov 2026): the Bhoonidhi open-data API.** Register once, free, at https://bhoonidhi.nrsc.gov.in/bhoonidhi/login.html (a Bhuvan login is a different account),
put `BHOONIDHI_USER_ID=` and `BHOONIDHI_PASSWORD=` in `.env`, then:
```bash
uv run python etl/03a_fetch_cartodem_api.py --list      # search only: how many items, how big one is. Read the log lines.
uv run python etl/03a_fetch_cartodem_api.py --limit 2   # download 2, to see the file type
uv run python etl/03a_fetch_cartodem_api.py             # all of them, resumable; the published limit is 2 downloads per minute
uv run python etl/03_index_cartodem.py                  # coverage of the 20 tiles
```
The collection is `CartoSat-1_PAN_CartoDEM_30m`. The API was read from its published documentation; **it has not been run with a real login yet**, so run `--list` first and send me the log if anything looks odd.
If a download is a zip it is unpacked for you; anything that is not a GeoTIFF is kept in `data/raw/cartodem/downloads/` and reported.

**Everything at once:** `uv run python scripts/fetch_all.py` starts ICESat-2, CartoDEM (if the login is in `.env`), the small external datasets, buildings, flood maps, OpenStreetMap, GloFAS (if the key is in `.env`) and the Copernicus DEM / WorldCover layers in parallel,
restarts a stream that fails, and prints one status line per stream every minute. `--list` shows what would start. Run it again any time: only what is missing is fetched.

### Fallback: by hand in the portal (1-3 hours of clicking)

CartoDEM has no download API, so you download it by hand (as before).

```bash
uv run python etl/03_index_cartodem.py --checklist
```
This writes `data/meta/cartodem_download_checklist.csv`: the **20 one-degree tiles** Tamil Nadu needs (tile id, centre latitude/longitude, region).
Open Bhuvan or Bhoonidhi in a browser, search each centre point and download the CartoDEM GeoTIFF that covers it. The portal's tile size and layout may differ from
1 degree; the code does not care, it reads every file's own extent. Save all files, any names, in:

```
data/raw/cartodem/tiles/
```
Then check coverage (about 1 minute):
```bash
uv run python etl/03_index_cartodem.py
```
It prints fully covered / partly covered / **missing** tiles and writes `data/meta/cartodem_coverage.json`. Missing tiles are skipped later, never guessed.
You can start Step 6 (ICESat-2) and Step 7 (the sources that need no CartoDEM) in other Git Bash windows while you download.

## 6. ICESat-2 ATL08 (the long download; resumable)

```bash
uv run python etl/01_fetch_icesat2.py --search-only    # ~5-15 min: prints how many granules exist for the 20 tiles
uv run python etl/01_fetch_icesat2.py --limit 20       # ~3 min: time 20 granules. Multiply by (total / 20)
uv run python etl/01_fetch_icesat2.py                  # the full run. Stop with Ctrl+C any time; run the same line again to continue
```
Each granule is downloaded, reduced to the points inside Tamil Nadu, saved as a small file, and the big file deleted (disk stays small).
**Time basis:** the plains project took about 7.7 s per granule. With 20 tiles instead of 85 expect roughly a quarter of the earlier 3,558 granules (my estimate); with `--workers 6` that is a few hours;
the real number is what `--search-only` prints. Failed granules are listed at the end; rerun to retry them.

When it finishes (about 1 minute):
```bash
uv run python etl/02_consolidate_icesat2.py
```
It joins the granules, applies the filters from `config/pipeline.yaml` and prints how many points each filter removed. Change a threshold, run it again; nothing is re-downloaded.

## 7. Aligned layers (per tile; the slow sources are optional)

Everything is put on one shared 1-arc-second grid. **Time one tile first**, then run the lot. Fast sources first, Sentinel-2 last.

```bash
# time a single tile for each source (use a tile you already have CartoDEM for, e.g. N11E076)
uv run python etl/04_build_aligned_layers.py --tile N11E076 --sources cartodem copdem worldcover
# every tile, the quick sources:
uv run python etl/04_build_aligned_layers.py --sources cartodem copdem worldcover
```
Measured here on one tile: Copernicus DEM about 25 s, WorldCover about 65 s, CartoDEM local (about 20-40 s), so allow roughly **2 to 3 hours for all 20 tiles** (about 40 minutes; depends on the network).

```bash
# canopy height (optional): first put GeoTIFFs in data/external/canopy_height/ (see config/pipeline.yaml), then
uv run python etl/04_build_aligned_layers.py --sources canopy        # ~1-2 min per tile if present

# Sentinel-2 dry-season composite: SLOW. Measured 23 minutes for one tile (24 usable scenes x 6 bands read over the network).
uv run python etl/04_build_aligned_layers.py --tile N11E076 --sources sentinel2     # time one
uv run python etl/04_build_aligned_layers.py --sources sentinel2 --workers 2        # all 20 tiles: ~8 h with one worker; --workers 2 or 3 helps if the network is the limit; resumable
```
The mathematical models (Nuth-Kaab shift, canopy bias, slope noise) use terrain, canopy and land cover; Sentinel-2 bands are extra regressors.
**If time is short, skip Sentinel-2:** it is optional, everything downstream works without it (the features are simply absent). To shorten it instead, lower
`max_scenes_per_mgrs` (6 to 3 roughly halves the time) or the `years` list in `config/pipeline.yaml`.
Radar (Sentinel-1) is off by default (`sentinel1.enabled: false`; the plains project found it added nothing).

Add `--force` to redo a tile, `--tile N11E076` to do one tile. Failed tiles are listed at the end; rerun to retry.

## 8. Features, merge, golden dataset, EDA

```bash
uv run python etl/05_build_features.py       # slope, aspect, curvature, TRI, TPI, indices ...  measured 80 s/tile with 41 layers (20 tiles: ~30 min), peak RAM ~4.5 GB
uv run python etl/06_merge_tiles.py          # sample features at every ICESat-2 point and compute the target   ~10 s/tile
uv run python etl/07_assemble_golden.py      # golden dataset + splits + audit + datum check                     ~2-5 min
uv run python eda/run_all.py                 # all EDA JSON files in eda/precomputed/ and docs/data_dictionary.md  ~1-3 min
```
Low on disk? Use `uv run python etl/06_merge_tiles.py --delete-features`, then `uv run python etl/08_cleanup_aligned.py` (add `--dry-run` first to see what it frees).
All stages in one go (after Steps 5, 6, 7 are done): `uv run python scripts/run_pipeline.py --from 02 --to 07`.

### What to read before modelling anything
```bash
cat data/meta/golden_audit.json | head -80      # rows, target statistics, error by ATL08 uncertainty tier, frozen strips
cat data/meta/icesat2_filter_report.json | head -40
head data/meta/datum_check.csv
cat eda/precomputed/variogram.json | head -60   # exponential fit: is the 5 km CV buffer shorter than the practical range?
```
* **Datum:** if stage 07 prints `DATUM SUSPECT` (tile median error above 10 m), set `datum.mode: subtract_geoid` in `config/pipeline.yaml`, rerun stages 06 and 07.
* **Variogram:** if `buffer_ok` is false the report must say that CV scores may be optimistic (see `docs/selection_rule.md`).
* The target is `elevation_error_signed = elevation_ref - raw_z`. Corrected DEM = `raw_z` + predicted error.

## 9. External datasets for the hazard and exposure engines

These do not depend on the DEM stages, so you can run them in a second Git Bash window at any time. Settings (boxes, years, months, URLs) are in `config/external.yaml`.

```bash
# 9a. extra credentials in .env (both free, both optional-but-needed for their dataset):
#     CDSAPI_KEY      Copernicus EWDS profile page, the key only. Accept the GloFAS licence once on its dataset page.
#     DATA_GOV_IN_KEY data.gov.in > My Account > API key
notepad .env

# 9b. see what each script would fetch (no downloads; scripts 17, 18, 19, 20 have no dry run and are skipped)
uv run python etl/external/run_external.py --dry-run

# 9c. fetch everything, small and quick first, heavy last. A failure never stops the others; finished files are kept.
uv run python etl/external/run_external.py

# or one at a time (each also has --dry-run):
uv run python etl/external/10_fetch_boundaries.py       # states and districts
uv run python etl/external/19_fetch_apy.py              # crop table
uv run python etl/external/15_fetch_chirps.py           # rainfall, one file per year
uv run python etl/external/13_fetch_worldcover_tiles.py # land-cover tiles
uv run python etl/external/11_fetch_worldpop.py         # population
uv run python etl/external/18_fetch_landslides.py       # landslide inventory
uv run python etl/external/12_fetch_buildings_vida.py   # buildings: 240 pieces, finished pieces are skipped
uv run python etl/external/16_fetch_gfm.py              # flood maps, big; use --box kerala_lowlands to do one box
uv run python etl/external/14_fetch_osm.py              # OpenStreetMap: 66 pieces, slow on purpose (free public server)
uv run python etl/external/17_fetch_glofas.py --check   # tests the key and licence first
uv run python etl/external/17_fetch_glofas.py --history # one file per year, waits in the Copernicus queue
uv run python etl/external/20_fetch_health_nin.py       # needs DATA_GOV_IN_KEY

# 9d. what is on disk and what is still missing (also lists the by-hand items)
uv run python etl/external/21_check_external.py
```

**By hand (cannot be automated):** canopy height GeoTIFFs into `data/external/canopy_height/` (GLAD page in section 13) and the MHA SDRF/NDRF norms PDF into `data/external/costs_norms/`.
If the landslide script cannot reach NASA, it says so: save the catalogue CSV where it tells you and run it again.

**What was checked live from the build machine** (so you know what is proven and what is not):
* proven with real downloads: boundaries (36 states, 736 districts), APY (455,359 rows, the same count as the plains project), CHIRPS v3.0 (one full year read, values plausible), WorldPop (opens, 35075 x 34497), WorldCover tiles (open, classes read), the NASA landslide catalogue CSV (about 11,059 rows), the VIDA building query (119,433 footprints near Nagercoil), the GFM catalogue search (2,265 items for the Cauvery delta box alone).
* **not verified from here, written from the plains project's working scripts:** OpenStreetMap through Overpass (the servers were unreachable from the build machine), GloFAS (no Copernicus key), NIN health (no data.gov.in key), the NASA COOLR services (addresses did not answer; the CSV route worked instead).
* **Rainfall is CHIRPS v3.0, not v2.0:** v2.0 is no longer on the server. The two differ slightly, so do not mix them in one analysis.
* The rainfall years start in 2007 on purpose: the landslide catalogue ends in 2016, so rain triggers can only be tested on those years.
* The four GFM focus boxes (Chennai coast, Cuddalore-Ponnaiyar, Cauvery delta, Tirunelveli-Thoothukudi) are my choice of the places in Tamil Nadu with well-known floods. Edit them in `config/external.yaml`.

## 10. Time and disk (planning table)

Measured in a cloud sandbox; **time one tile on your machine and multiply by 20.** Details in `docs/estimates.md`.

| Step | Time | Disk |
|---|---|---|
| 1 Install, 2 credentials, 3 preflight/tests, 4 smoke tests | about 20 min | 1-2 GB |
| 5 CartoDEM manual download | 1-3 h of your time | 1-3 GB |
| 6 ICESat-2 (granule count x ~7.7 s) | roughly 9-19 h, unattended | 1-3 GB of small files |
| 7 aligned layers: CartoDEM + Copernicus DEM + WorldCover | ~2-3 h | ~10-15 GB |
| 7 Sentinel-2 (optional) | ~32 h with one worker (23 min per tile measured), unattended | ~20 GB more |
| 9 external datasets: boundaries, APY, CHIRPS, WorldCover, WorldPop, landslides | measured: about 0.8 GB together | 0.8 GB |
| 9 external: buildings (VIDA) and OSM | slow, hours; free public servers | a few GB |
| 9 external: GFM flood maps (4 boxes) | still the biggest download; my estimate is 15 to 30 GB for the four boxes (the boxes are smaller than before); use `--box` to take fewer | 15-30 GB (estimate) |
| 8 features / merge / golden / EDA | ~2.5-3.5 h | features ~0.5-1 GB per tile, up to ~60 GB (delete with `--delete-features`) |

## 11. If something goes wrong

| Symptom | Fix |
|---|---|
| `Earthdata authentication failed` | check `.env`; log in once at urs.earthdata.nasa.gov; the first run may ask interactively and then remembers |
| A site is "not reachable" in preflight | the faculty network blocks it: ask IT to allow it (or try another network) |
| `FAILED: ...` for some tiles at the end of a stage | rerun the same command: finished tiles are skipped, failed ones retried |
| Stopped halfway (power cut, Ctrl+C) | rerun the same command; ICESat-2 skips finished granules, other stages skip finished tiles |
| `no CartoDEM file touches this tile` | that tile's DEM is missing: add it to `data/raw/cartodem/tiles/` and rerun stage 04 for it with `--tile` |
| Disk full | run steps 06 `--delete-features` and 08; everything deleted can be rebuilt by the previous stage |
| Out of memory | use `--workers 1`; close other programs |
| `DATUM SUSPECT` | see section 8 |
| Logs | `logs/*.log` has one file per stage |

## 12. Folder map

```
config/        regions.yaml (crest lines, buffers, tile grid)   pipeline.yaml (every threshold and switch)   external.yaml (external datasets)
src/ghats_dem/ the library: config, grid, geo, regions, splits, fetchers/, processing/, external/, eda_stats, cli, io_utils
etl/           numbered stages 01-08 (each is one command, resumable)
etl/external/  fetchers 10-21 for the hazard and exposure data + run_external.py
scripts/       preflight.py, run_pipeline.py, smoke_tests/
eda/           compute_*.py, run_all.py  ->  eda/precomputed/*.json
tests/         unit/ (fast) and integration/ (synthetic end-to-end)
docs/          region_definition.md, selection_rule.md, estimates.md, data_dictionary.md (generated)
data/          raw/ interim/ final/ external/ meta/   (git-ignored; can live on another drive)
numerics/ physics/ server/ client/ gateway/ ops/ evidence/ reports/   Phase 2 (placeholders)
```

## 13. Honest limits and open decisions
* **Region lines are approximate**: drawn from hill names and published descriptions, not an official boundary. Plot them once and adjust `config/regions.yaml` (see `docs/region_definition.md`).
* **Canopy height** has no automatic source. Decision: use the GLAD/Potapov 2021 GEDI+Landsat canopy-height map (30 m, matches the project grid;
  download page: https://glad.umd.edu/dataset/gedi) and put its GeoTIFF tiles for Tamil Nadu in `data/external/canopy_height/`. Fallback: ETH Lang 2023 (10 m).
  Any GeoTIFF in any projection works (the code reads each file's own extent). I did not verify the portal's file layout, so check the download page when you get there.
  If the folder stays empty the canopy feature is simply left out; the ATL08 `h_canopy` of each point is always kept for the analysis.
* The ICESat-2 field names and the vertical datum are confirmed by the smoke test in Step 4, not assumed.
* `terrain_flg == 0` is carried over from the plains pipeline and should be checked in the ATL08 data dictionary (the smoke test prints its values).
* Phase 2 (not built): Nuth-Kaab fit (Gauss-Newton/LM), canopy-bias fit, robust/ridge/lasso/kriging comparisons, conformal intervals, cross-validation runs, then server/client/SDG layers.
* **Decisions made:** study region changed to Tamil Nadu only on 1 Nov 2026 (see the box at the top); Sentinel-2 off for the first pass; Sentinel-1 off; canopy source as above.
