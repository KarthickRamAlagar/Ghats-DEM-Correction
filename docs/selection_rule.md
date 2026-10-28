# Rules written down BEFORE any model is scored

1. **Point screening** (config/pipeline.yaml, applied in stage 02): elevation -100..3000 m, `terrain_flg == 0`, `h_te_uncertainty <= 20 m`,
   `n_te_photons >= 50`, strong beams only. Raw points are never deleted, so a threshold can be changed and stage 02 re-run.
   Gross outliers (|error - median| > 5 robust sigma) are **flagged**, not removed; results are reported with and without them.
2. **Splits** (stage 07 -> `data/final/split_manifest.parquet`):
   * each region is cut into 5 latitude strips; cross-validation tests one strip at a time (leave-one-strip-out);
   * a 10 km block id exists for block bootstraps;
   * a 5 km buffer around the test strip is removed from training;
   * **frozen strip** = the strip whose median slope is closest to the region's overall median slope (ties -> lower strip number).
     It is never used for fitting, tuning, method choice or feature choice, and it is scored once at the end.
   * **cross-region test**: fit on one range, test on the other (Roberts et al. 2017 on why random CV overstates skill with spatial data).
3. **Buffer check**: `eda/compute_variogram.py` fits an exponential variogram to the error; if the practical range (3a) is longer than the buffer,
   the report must say CV scores may be optimistic.
4. **Primary metric**: empirical LE90 (90th percentile of |error|), plus RMSE, MAE and NMAD. Improvement is reported against the raw CartoDEM
   AND against Copernicus GLO-30, with a bootstrap interval by 10 km blocks.
5. **Datum**: `datum.mode` stays `as_is` unless stage 07 reports tile medians beyond 10 m; then switch to `subtract_geoid`, re-run 06-07.
