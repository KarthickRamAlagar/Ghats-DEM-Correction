"""Sends the Maths evaluation results to MLflow so they show in its experiment table.

    uv run python scripts/log_to_mlflow.py            # server at MLFLOW_URL, default http://127.0.0.1:5000
One MLflow run per row of data/final/maths/metrics.csv (stage + technique); numbers become metrics, text becomes parameters.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
try:
    import mlflow
    import pandas as pd
except ImportError:
    sys.exit("Install first:  uv pip install mlflow pandas")

M = ROOT / "data" / "final" / "maths"
f = M / "metrics.csv"
if not f.exists():
    sys.exit("data/final/maths/metrics.csv not found. Run scripts/run_maths_evaluation.py first.")

mlflow.set_tracking_uri(os.environ.get("MLFLOW_URL", "http://127.0.0.1:5000"))
mlflow.set_experiment("dem-maths-evaluation")
df = pd.read_csv(f)
text_cols = [c for c in df.columns if df[c].dtype == object]
num_cols = [c for c in df.columns if c not in text_cols]
n = 0
for _, r in df.iterrows():
    name = "/".join(str(r[c]) for c in ("stage", "technique") if c in df.columns) or f"row{n}"
    with mlflow.start_run(run_name=name):
        mlflow.log_params({c: str(r[c]) for c in text_cols})
        for c in num_cols:
            try:
                v = float(r[c])
                if v == v:
                    mlflow.log_metric(c, v)
            except (TypeError, ValueError):
                pass
        n += 1
info = M / "model_info.json"
if info.exists():
    with mlflow.start_run(run_name="final-model"):
        d = json.loads(info.read_text(encoding="utf-8"))
        mlflow.log_params({k: str(v)[:250] for k, v in d.items() if not isinstance(v, (dict, list))})
        mlflow.log_artifact(str(info))
print(f"Logged {n} runs to {os.environ.get('MLFLOW_URL', 'http://127.0.0.1:5000')} (experiment dem-maths-evaluation)")
