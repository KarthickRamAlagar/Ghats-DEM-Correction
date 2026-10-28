"""SMOKE TEST 6 - Is the machine healthy? CPU count, RAM, free disk and the speed of reading a big array (about 10 seconds)."""
import os
import shutil
import time

import numpy as np

from ghats_dem import config


def main() -> None:
    print("CPU cores:", os.cpu_count())
    try:
        import psutil
        print(f"RAM: {psutil.virtual_memory().total / 1e9:.1f} GB total, {psutil.virtual_memory().available / 1e9:.1f} GB free")
    except ImportError:
        print("RAM: (install psutil to see)")
    config.DATA_ROOT.mkdir(parents=True, exist_ok=True)
    print(f"Disk free at {config.DATA_ROOT}: {shutil.disk_usage(config.DATA_ROOT).free / 1e9:.0f} GB")
    a = np.random.rand(3616, 3616).astype("float32")
    t = time.time()
    for _ in range(5):
        np.nanmedian(a[:, :512], axis=1)
        (a * 1.0001).sum()
    print(f"one tile-sized array, 5 passes: {time.time() - t:.1f} s")
    print("PASS")


if __name__ == "__main__":
    main()
