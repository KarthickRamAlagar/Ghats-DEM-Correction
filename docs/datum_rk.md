# datum_rk: datum-corrected regression-kriging (Maths engine)

**Added after the first full evaluation run** (the declared list in `config/pipeline.yaml` was written before any score existed; `datum_rk` was appended on 7 Dec 2026 after reg_kriging scored R2 about 0.25). Report it as a post-hoc technique, scored on the same frozen strip and the same buffered folds as the others.

## What it does
1. `fx_cm` = Copernicus GLO-30 height minus CartoDEM height (`cop_z - raw_z`). This is an independent second measurement of the same ground.
2. That difference also contains a smooth surface from the two DEMs' different vertical datums (the geoid). Position (`fx_x`, `fx_y`, sinusoidal km) enters the SAME linear model, so the tilted plane is removed and what remains of `fx_cm` is the real disagreement between the DEMs.
3. Log height, log slope, log ruggedness, tree share, canopy height and NDVI add terrain and vegetation effects.
4. Training weights `1/(0.3^2 + u^2)` from the ICESat-2 ATL08 height uncertainty `u`: a noisy laser height teaches less. Weights are used for fitting only.
5. Ridge (lambda by inner block CV) then ordinary kriging of the leftovers, scaled by the same data-driven shrink as reg_kriging.

Every term is an exact additive part of the prediction (second DEM, datum surface, terrain, land cover, canopy, optical, kriged residual).

## More independent heights (optional)
`scripts/fetch_dems_extra.py` reads FABDEM V1-0, AW3D30 and NASADEM at every golden point and adds `fab_z`, `aw_z`, `nasa_z` to the golden dataset (`--merge`). When a column exists for at least half the rows, datum_rk adds `fx_fab`, `fx_aw`, `fx_nasa` = that height minus CartoDEM, with the same datum plane. Columns that are absent are simply not used. A map click without one of them gets the training median for it.
Licences: FABDEM is non-commercial (University of Bristol); AW3D30 is JAXA's; NASADEM is NASA's. Cite them.
Datum note found on the way: `raw_z` in the golden dataset is about 91 m LOWER than the orthometric DEMs (NASADEM minus raw_z is 91 m on average, Copernicus 93 m), so `raw_z` is ellipsoidal and the datum tilt is the geoid undulation. A per-point EGM2008 value would replace the plane exactly; the `geoid` column of the golden dataset is empty.

## Why it works (sample study, 10,000 rows)
Copernicus-minus-CartoDEM alone: R2 negative. Position alone: about 0. Together: R2 about 0.6 before kriging. After removing the fitted plane the difference has correlation 0.74 with the CartoDEM error, with slope 0.6 (Copernicus has its own error, which shrinks the slope below 1).

## Results on the 10,000-row sample (not the full data), R2 / RMSE in metres, pooled over folds
| Test design | reg_kriging | datum_rk |
|---|---|---|
| 5 latitude strips (buffer 5 km) | 0.348 / 1.219 | 0.704 / 0.821 |
| 5 longitude strips | 0.377 / 1.191 | 0.728 / 0.787 |
| 50 km blocks (2 seeds) | 0.47 / 1.10 | 0.758 / 0.743 |
| 25 km blocks | 0.549 / 1.014 | 0.783 / 0.703 |
The variables were chosen while looking at the latitude strips, so those numbers are slightly optimistic; the other three designs were run afterwards with nothing changed.

## Limits
- Needs `cop_z` (or `cop_minus_carto`) for every point and for every map click at serving time.
- The datum surface is fitted as a plane. It is a stand-in for the EGM2008 geoid. With the geoid per point, subtract it from `cop_z` first and drop `fx_x`, `fx_y`.
- A plane is only trustworthy inside the fitted region (Tamil Nadu). Outside it the tilt extrapolates.
- `h_te_uncertainty` is used only for weights, never as a predictor (it does not exist where no laser track went).
