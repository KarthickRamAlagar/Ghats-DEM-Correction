"""EDA 0 - write docs/data_dictionary.md and eda/precomputed/feature_dictionary.json from the actual golden dataset columns."""
from _common import load_golden, save

from ghats_dem import config
from ghats_dem.extra_dem_features import RAW as EXTRA_DEMS
from ghats_dem.feature_dictionary import describe


def info(c: str):
    """(unit, source, meaning) for a column; the three extra height maps fall back to their own description if the main dictionary does not know them."""
    try:
        u, s, m = describe(c)
    except Exception:
        u, s, m = "", "", ""
    if c in EXTRA_DEMS and not m:
        return "m", "Planetary Computer / University of Bristol", EXTRA_DEMS[c][1]
    return u, s, m


def main() -> None:
    df = load_golden()
    rows = [{"column": c, "unit": info(c)[0], "source": info(c)[1], "meaning": info(c)[2],
             "missing_fraction": round(float(df[c].isna().mean()), 4)} for c in df.columns]
    save("feature_dictionary.json", rows)
    md = ["# Data dictionary (generated from the golden dataset)\n", "| column | unit | source | meaning | missing |", "|---|---|---|---|---|"]
    md += [f"| `{r['column']}` | {r['unit']} | {r['source']} | {r['meaning']} | {r['missing_fraction']:.1%} |" for r in rows]
    out = config.PROJECT_ROOT / "docs" / "data_dictionary.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("wrote", out)


if __name__ == "__main__":
    main()
