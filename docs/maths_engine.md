# Maths engine (physics + numerical optimisation, no machine learning)

Target `elevation_error_signed = elevation_ref - raw_z`. Corrected DEM = `raw_z + predicted error`.

| Technique | What it is | Numerical method |
|---|---|---|
| raw, median_shift | no correction / one constant | - |
| idw, nearest, linear, cubic, spline, kriging_ok | interpolate the training errors over space (clipped to the training range) | KD-tree, Delaunay, Clough-Tocher, thin-plate RBF, ordinary kriging |
| nuth_kaab | `dx*gx + dy*gy + dz` (horizontal shift + offset) | bounded Levenberg-Marquardt; polar form `a*cos(b)...` as solver check |
| physics | nuth_kaab `- f*canopy_h`, 0<=f<=1, weights 1/(a+b*tan slope)^2, Huber reweighting | LM with bounds, alternating noise-model fit |
| ridge | L2 on standardised features | Cholesky (SVD / GD / Newton cross-checks), lambda by inner block CV |
| huber | robust L2 | IRLS, delta = 1.345 x 1.4826 x MAD |
| lasso | L1, feature selection | coordinate descent, lambda by inner block CV |
| kernel_ridge | RBF, Nystrom landmarks | eigendecomposition + ridge (Cholesky) |
| physics_ridge | physics, then ridge on what is left | ablation of the full model |
| reg_kriging | physics + ridge + kriged residuals x s | WLS variogram by LM; s from inner CV (lower 95 % bound, so kriging can only be switched off) |

Allowed inputs are the names in `processing/features.py GROUPS` (`wc_class` excluded). ICESat-2 columns (`h_canopy`, `h_te_uncertainty`, `n_te_photons`, `elevation_ref`) are never inputs (unit-tested).
Feature screening (missing, constant, VIF > 20) and imputation use training rows only.

## Protocol (`maths/cv.py`)
* Outer: 5 latitude strips, frozen strip held out of everything, 5 km buffer around each test strip.
* Inner: 4 folds of whole 10 km blocks (+5 km buffer) tune lambda, gamma, s. Never the outer test strip.
* Frozen strip: scored once per technique. Hills <-> plains transfer (hills = raw_z >= 300 m, config `maths.hills_min_elev_m`) replaces the old cross-region test.
* Metrics: RMSE, MAE, median AE, NMAD, bias, empirical LE90/LE95 (and 1.6449 x RMSE), reduction %, R2.
* Paired block bootstrap (10 km blocks) against the best baseline, Holm-corrected; Moran's I before/after; slope and canopy breakdowns;
  conformal 90 % intervals by slope x roughness group with coverage check; parameter stability over folds; solver diagnostics in `model_info.json`.

## Run
    uv run python scripts/run_maths_evaluation.py --synthetic --quick     # 1-minute check, no real data
    uv run python scripts/run_maths_evaluation.py --synthetic             # full dry run, known truth
    uv run python scripts/run_maths_evaluation.py                         # real golden dataset -> data/final/maths/
    uv run python scripts/run_maths_evaluation.py --techniques physics ridge reg_kriging --stages cv frozen

## Reading `reg_kriging`/`physics` output in the app
`MathModel.contributions(df)` returns additive columns (shift_east, shift_north, vertical_offset, canopy_bias, terrain_features, optical_features, ..., spatial_residual_kriging, baseline) that sum exactly to the correction.
