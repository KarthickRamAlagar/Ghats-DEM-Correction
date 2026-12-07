"""Maths vs ML verdict. The criteria are fixed HERE, before any ML score exists, and printed with the result.

Maths contender = the non-baseline Maths technique with the lowest pooled outer-CV RMSE (chosen without looking at the frozen strip or ML).
ML contender    = the ML technique with the lowest pooled outer-CV RMSE.

  C1 accuracy, outer CV        Maths RMSE <= ML RMSE            ("matches" if within +5 %)
  C2 accuracy, frozen strip    same, on the strip scored once
  C3 transfer                  same, on plains->hills and hills->plains
  C4 speed                     Maths fit+predict seconds < ML fit+predict seconds (same machine, same rows)
  C5 intervals                 |coverage - 90 %| smaller for Maths (frozen strip)
The verdict is reported as it comes out. Nothing here is tuned after the fact.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TOL = 0.05


def _rmse(m, stage, t):
    r = m[(m["stage"] == stage) & (m["technique"] == t)]["rmse"]
    return float(r.iloc[0]) if len(r) else np.nan


def verdict(res: dict, infos: list[dict], target: float = 0.90) -> pd.DataFrame:
    mt, ml = res.get("best_maths_technique"), res.get("best_ml_technique")
    if not mt or not ml:
        return pd.DataFrame()
    m = res["metrics"]
    rows = []

    def acc(label, stage):
        a, b = _rmse(m, stage, mt), _rmse(m, stage, ml)
        if np.isnan(a) or np.isnan(b):
            return
        out = "Maths BETTER" if a <= b else ("Maths MATCHES (within 5%)" if a <= b * (1 + TOL) else "ML better")
        rows.append({"criterion": label, "maths": f"{mt} {a:.3f} m", "ml": f"{ml} {b:.3f} m", "result": out})

    acc("C1 accuracy, outer CV", "cv")
    acc("C2 accuracy, frozen strip", "frozen")
    for st in ("plains_to_hills", "hills_to_plains"):
        acc(f"C3 transfer {st}", st)
    tim = res.get("timing")
    if tim is not None and len(tim):
        t = tim.set_index("technique")
        if mt in t.index and ml in t.index:
            a, b = t.loc[mt, "fit_s"] + t.loc[mt, "predict_s"], t.loc[ml, "fit_s"] + t.loc[ml, "predict_s"]
            rows.append({"criterion": "C4 speed (fit+predict per fold)", "maths": f"{mt} {a:.1f} s", "ml": f"{ml} {b:.1f} s", "result": "Maths FASTER" if a < b else "ML faster"})
    cov = res.get("interval_coverage")
    if cov is not None and len(cov):
        c = cov[cov["stage"] == "frozen"].set_index("technique")["coverage"]
        if mt in c.index and ml in c.index:
            a, b = abs(c[mt] - target), abs(c[ml] - target)
            rows.append({"criterion": "C5 interval coverage (frozen, target 90%)", "maths": f"{c[mt]:.3f}", "ml": f"{c[ml]:.3f}", "result": "Maths BETTER" if a <= b else "ML better"})
    return pd.DataFrame(rows)
