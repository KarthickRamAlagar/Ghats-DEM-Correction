# Time and disk estimates

Measured on a cloud sandbox (4-core-class CPU, fast network). **Your faculty machine will differ: always time one tile first with `--limit 1`.**

| Step | Measured / basis | Per tile | 85 tiles |
|---|---|---|---|
| Stage 01 ICESat-2 | old plains run: ~7.7 s per granule | - | granule count is printed by `--search-only`; hours |
| Stage 04 CartoDEM align | local read + warp | ~20-40 s | ~30-60 min |
| Stage 04 Copernicus DEM | measured 24 s | 24 s | ~35 min |
| Stage 04 WorldCover | measured 64 s | 64 s | ~1.5 h |
| Stage 04 Sentinel-2 | 24 usable scenes x 6 bands, network-bound; peak RAM ~1.5 GB | measured 22 min 42 s | ~32 h with one worker; optional; can be reduced (README) |
| Stage 05 features | measured 80 s for 41 layers incl. writing, peak 4.5 GB RAM | ~80 s | ~2 h |
| Stage 06 merge | seconds per tile | <10 s | ~10 min |
| Stage 07 + EDA | whole dataset | - | ~5 min |

Disk: aligned layers ~0.1 GB/tile without Sentinel-2, ~0.5 GB with it; feature raster ~0.3-1 GB/tile. Use `--delete-features` in stage 06 and run
stage 08 to reclaim space. CartoDEM downloads: roughly 85 x 10-30 MB.
