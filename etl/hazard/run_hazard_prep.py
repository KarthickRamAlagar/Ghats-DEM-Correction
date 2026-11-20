"""Run the hazard and SDG preparation scripts in order. A failed step does not stop the others.

    uv run python etl/hazard/run_hazard_prep.py --list
    uv run python etl/hazard/run_hazard_prep.py --only h03 h02 -- --skip buildings   # arguments after -- go to the one chosen script
Order: h03 (small, fast), h02 (district tables), h01 (flood frequency, the long one) and then h02 again so the flood columns are filled.
"""
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
STEPS = {"h03": "h03_rain_lake_tables.py", "h02": "h02_district_exposure.py", "h01": "h01_flood_frequency.py"}


def main() -> None:
    argv = sys.argv[1:]
    extra = argv[argv.index("--") + 1:] if "--" in argv else []
    argv = argv[: argv.index("--")] if "--" in argv else argv
    if "--list" in argv:
        print("\n".join(f"{k} {v}" for k, v in STEPS.items()) + "\nh00 h00_inspect_inputs.py (look at the raw files)")
        return
    only = argv[argv.index("--only") + 1:] if "--only" in argv else None
    chosen = [k for k in STEPS if not only or k in only]
    if only is None:
        chosen = ["h03", "h02", "h01", "h02"]
    failed = []
    for k in chosen:
        t0 = time.time()
        print(f"\n===== {k}: {STEPS[k]} =====", flush=True)
        r = subprocess.run([sys.executable, str(HERE / STEPS[k]), *(extra if len(chosen) == 1 else [])])
        print(f"===== {k} finished in {time.time() - t0:.0f} s (exit {r.returncode}) =====")
        if r.returncode:
            failed.append(k)
    print("\nfailed steps:", failed or "none")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
