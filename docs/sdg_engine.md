# SDG layer, Tamil Nadu (Maths only)

What it answers: if land at or below H m above sea level is called low-lying, how much is there, how much cropland and how many people are on it, and what would a recovery need? It is a terrain what-if, not a forecast.

## Run order (Git Bash, from the project root)
    uv run python scripts/train_final_maths.py        # final model (needs the evaluation run first)
    uv run python scripts/build_sdg.py                # SDG tables, 5 to 15 min (--max-rows 100000 for quicker)
    uv run python eda/compute_eda_page.py             # EDA page tables
    uv run python scripts/apply_correction_tile.py --all --stride 4   # corrected DEM rasters for the map
    uv run python scripts/build_app_data.py           # or: all of the above, skipping what exists
    uv run python scripts/check_datum.py              # optional: fitted geoid offset against EGM2008

## Method
1. Datum. Golden heights are ellipsoid heights (about 93 m below sea level in Tamil Nadu). H_msl = h + N(lat, lon), N a Huber-fitted quadratic surface from Copernicus minus raw height.
2. Each ICESat-2 point stands for the land around it. Water (WorldCover 80) is left out. Region low-lying area = share of land points at or below H times land area.
3. Raw, corrected and laser-reference versions are compared. 95% ranges come from a block bootstrap over 0.09 degree blocks.
4. Classification accuracy (precision, recall, F1, area bias) is scored on frozen-strip land points only.
5. Cropland ha = mean crop fraction at the low points x low km2 x 100. People from WorldPop when present.
6. Recovery need = crop ha x (3,000 to 20,000 per ha, G.O. (Ms) No. 09 of 04.01.2022) + households x 6,000 when people are available. See config/sdg_norms.yaml for status and source of every figure.

## Optional inputs
- data/external/boundaries/**/*ADM2*.geojson (geoBoundaries India): districts. Without it the tables use 0.5 degree zones.
- data/external/population/**/*.tif (WorldPop): people and household relief. Without it the need is crop only.

## Not done
House-damage rates (marked missing), hazard forecast engines (rain, river, landslide), the Describe-it assistant, and use of the h01 to h03 hazard rasters beyond a summary.
