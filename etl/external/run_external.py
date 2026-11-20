"""Run external-data fetch scripts in order.

    uv run python etl/external/run_external.py --list
    uv run python etl/external/run_external.py --dry-run                 # counts only, no downloads (17, 18, 19, 20 are skipped)
    uv run python etl/external/run_external.py --skip 14 16 17           # everything except OSM, GFM and GloFAS
    uv run python etl/external/run_external.py --only 15 -- --years 2023 # arguments after -- go to the one chosen script
Order: small and quick first. A failed script does not stop the others (it is listed at the end); re-run to retry.
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
SCRIPTS = {"10": "10_fetch_boundaries.py", "19": "19_fetch_apy.py", "15": "15_fetch_chirps.py", "13": "13_fetch_worldcover_tiles.py",
           "11": "11_fetch_worldpop.py", "18": "18_fetch_landslides.py", "12": "12_fetch_buildings_vida.py", "16": "16_fetch_gfm.py",
           "17": "17_fetch_glofas.py", "20": "20_fetch_health_nin.py", "14": "14_fetch_osm.py", "22": "22_fetch_water_scarcity.py",
           "23": "23_fetch_nasa_power.py", "24": "24_fetch_canopy_eth.py"}
NO_DRYRUN = {"17", "18", "19", "20", "22"}              # these have no --dry-run (credentials needed, or small): they are skipped in a dry run, never run for real


def main() -> None:
    argv = sys.argv[1:]
    extra = argv[argv.index("--") + 1:] if "--" in argv else []
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", nargs="+")
    ap.add_argument("--skip", nargs="+", default=[])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args(argv[: argv.index("--")] if "--" in argv else argv)
    if a.list:
        for k, v in SCRIPTS.items():
            print(k, v)
        print("21 21_check_external.py (inventory; run last)")
        return
    chosen = [k for k in SCRIPTS if (not a.only or k in a.only) and k not in a.skip]
    failed = []
    for k in chosen:
        if a.dry_run and k in NO_DRYRUN:
            continue
        cmd = [sys.executable, str(HERE / SCRIPTS[k])] + (["--dry-run"] if a.dry_run else []) + (extra if a.only else [])
        t0 = time.time()
        print(f"\n===== {k}: {SCRIPTS[k]} =====", flush=True)
        r = subprocess.run(cmd, cwd=HERE.parents[1])
        print(f"===== {k} finished in {time.time() - t0:.0f} s (exit {r.returncode}) =====", flush=True)
        if r.returncode:
            failed.append(k)
    subprocess.run([sys.executable, str(HERE / "21_check_external.py")], cwd=HERE.parents[1])
    if failed:
        raise SystemExit(f"failed: {failed}. Fix the cause (see messages) and re-run the same command; finished work is kept.")


if __name__ == "__main__":
    main()
