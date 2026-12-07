"""SDG engine: datum fit, accuracy, district roll-up and the point route, on small synthetic data."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ghats_dem.sdg import datum, engine  # noqa: E402


def test_datum_recovers_smooth_offset():
    rng = np.random.default_rng(1)
    lat, lon = rng.uniform(8, 13.5, 4000), rng.uniform(76.3, 80.3, 4000)
    true = 93 - 1.5 * (lat - 10.5) + 0.3 * (lon - 78)
    raw = rng.uniform(0, 200, 4000)
    cop = raw + true + rng.normal(0, 1, 4000)
    cop[:200] += rng.normal(0, 40, 200)  # outliers
    fit = datum.fit_offset(lat, lon, cop, raw)
    est = datum.offset(lat, lon, fit)
    assert np.abs(est - true).mean() < 0.3
    assert abs(fit["mean_offset_m"] - true.mean()) < 0.3


def test_accuracy_perfect_and_biased():
    ref = np.array([0., 1, 2, 3, 6, 8, 10, 12])
    h = {"ref": ref, "raw": ref + 3, "cor": ref.copy()}
    fro = np.ones(len(ref), bool)
    rows = engine.accuracy(h, fro, [5.0])["rows"]
    assert rows[0]["cor"]["f1"] == 1.0 and rows[0]["cor"]["bias"] == 0
    assert rows[0]["raw"]["bias"] < 0 and rows[0]["raw"]["fn"] > 0
