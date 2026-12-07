"""The Maths engine: DEM-error correction with linear algebra, optimisation and spatial statistics only (no machine-learning models).

Modules (each is a pure function of NumPy arrays, so each is unit-tested against a known answer):
  linalg       standardiser, Cholesky/SVD solves, condition numbers
  lm           Levenberg-Marquardt (bounded) with convergence history and parameter standard errors
  ridge        closed-form ridge (Cholesky or SVD), ridge path from one SVD, solver cross-check (gradient descent, Newton)
  huber        Huber regression by IRLS
  lasso        coordinate descent with warm-started path
  kernel       kernel ridge with Nystrom landmarks
  kriging      empirical variogram, WLS variogram fit, ordinary kriging with a local neighbourhood
  conformal    split-conformal intervals by terrain x roughness group
  physics      Nuth-Kaab horizontal shift, canopy bias, slope-dependent noise
  baselines    raw, median shift, IDW, nearest, linear, cubic, spline, kriging of the error field
  model        MathModel: fit / predict / contributions / intervals for every technique
  selection    feature screening, VIF, rank report, inner block folds
  metrics      RMSE, NMAD, LE90, Moran I, interval coverage
  cv           nested block CV, frozen strip, hills-vs-plains transfer, report tables (diagnostics)
  bootstrap    paired block bootstrap + Holm
  synthetic    synthetic golden dataset with known truth (tests, dry runs)
"""
