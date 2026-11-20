# Time and disk estimates

Per-tile times are measured on a cloud sandbox; the tile count is now 20 (Tamil Nadu), so the last column is per-tile time x 20. Measured on a cloud sandbox (4-core-class CPU, fast network). **Your faculty machine will differ: always time one tile first with `--limit 1`.**

| Step | Measured / basis | Per tile | 20 tiles |
|---|---|---|---|
| Stage 01 ICESat-2 | old plains run: ~7.7 s per granule | - | granule count is printed by `--search-only`; hours |
| Stage 04 CartoDEM align | local read + warp | ~20-40 s | ~10-15 min |
| Stage 04 Copernicus DEM | measured 24 s | 24 s | ~8 min |
| Stage 04 WorldCover | measured 64 s | 64 s | ~21 min |
| Stage 04 Sentinel-2 | 24 usable scenes x 6 bands, network-bound; peak RAM ~1.5 GB | measured 22 min 42 s | ~7.6 h with one worker; OFF by default for Tamil Nadu |
| Stage 05 features | measured 80 s for 41 layers incl. writing, peak 4.5 GB RAM | ~80 s | ~27 min |
| Stage 06 merge | seconds per tile | <10 s | ~3 min |
| Stage 07 + EDA | whole dataset | - | ~5 min |

Disk: aligned layers ~0.1 GB/tile without Sentinel-2, ~0.5 GB with it; feature raster ~0.3-1 GB/tile. Use `--delete-features` in stage 06 and run
stage 08 to reclaim space. CartoDEM downloads: roughly 20 x 10-50 MB.
