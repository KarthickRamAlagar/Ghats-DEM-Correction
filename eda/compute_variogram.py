"""EDA 4 - spatial autocorrelation of the DEM error. The fitted practical range tells whether the 5 km CV buffer is enough."""
import numpy as np

from _common import TARGET, load_golden, save, subsets

from ghats_dem import config
from ghats_dem.eda_stats import empirical_variogram, fit_exponential_variogram
from ghats_dem.geo import sinusoidal_km


def main() -> None:
    cfg = config.load_pipeline_cfg()
    df = load_golden(drop_outliers=True)
    out = {}
    for name, s in subsets(df):
        x, y = sinusoidal_km(s["longitude"].to_numpy(), s["latitude"].to_numpy())
        vg = empirical_variogram(x, y, s[TARGET].to_numpy(), n_bins=30, max_lag_km=150, subsample=cfg["eda"]["variogram_subsample"], seed=cfg["splits"]["seed"])
        fit = fit_exponential_variogram(vg["lags_km"], vg["gamma"], vg["counts"])
        fit["buffer_ok"] = bool(fit.get("ok") and cfg["splits"]["buffer_km"] >= fit["practical_range_km"])
        fit["note"] = ("buffer_km is at least the practical range: test points are independent of training points" if fit["buffer_ok"] else
                       "buffer_km is SHORTER than the practical range: CV scores may be optimistic; compare against the frozen strip and cross-region test")
        out[name] = {"empirical": vg, "exponential_fit": fit}
    save("variogram.json", out)


if __name__ == "__main__":
    main()
