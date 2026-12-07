"""Run every EDA script in order.   uv run python eda/run_all.py   (about 1-3 minutes on the full dataset)"""
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
for s in ["feature_dictionary.py", "compute_overview.py", "compute_error_drivers.py", "compute_correlations.py",
          "compute_variogram.py", "compute_maps_and_missingness.py", "compute_eda_page.py", "compute_global_dems.py"]:
    t = time.time()
    r = subprocess.run([sys.executable, str(HERE / s)], cwd=HERE.parent)
    print(f"{s}: {'ok' if r.returncode == 0 else 'FAILED'} ({time.time() - t:.0f} s)", flush=True)
    if r.returncode:
        raise SystemExit(1)
