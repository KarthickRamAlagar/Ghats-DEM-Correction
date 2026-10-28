"""EDA 1 - how many points, where, when; the error distribution; the effect of the ICESat-2 screening."""
import json

from _common import REGIONS, TARGET, load_golden, save, subsets

from ghats_dem import config
from ghats_dem.eda_stats import histogram, target_summary


def main() -> None:
    df = load_golden()
    out = {"rows": int(len(df)), "tiles": int(df["tile_id"].nunique()), "by_region": {}, "by_tile": {}, "by_year": {}, "by_strip": {}}
    for name, s in subsets(df):
        out["by_region"][name] = {"summary": target_summary(s[TARGET]),
                                  "summary_without_flagged_outliers": target_summary(s.loc[~s.get("is_gross_outlier", False), TARGET]),
                                  "histogram_clipped_pm30m": histogram(s[TARGET], 60, (-30, 30))}
    out["by_tile"] = {t: {"n": int(len(g)), "median_error": float(g[TARGET].median())} for t, g in df.groupby("tile_id")}
    out["by_year"] = {str(int(y)): int(n) for y, n in df.groupby("source_year").size().items()}
    if "strip_id" in df:
        out["by_strip"] = {f"{r}|{int(k)}": target_summary(g[TARGET]) for (r, k), g in df.groupby(["region", "strip_id"])}
    rep = config.DATA_META / "icesat2_filter_report.json"
    out["filter_report"] = json.loads(rep.read_text()) if rep.exists() else None
    save("overview.json", out)


if __name__ == "__main__":
    main()
