"""EDA 0 - write docs/data_dictionary.md and eda/precomputed/feature_dictionary.json from the actual golden dataset columns."""
from _common import load_golden, save

from ghats_dem import config
from ghats_dem.feature_dictionary import describe


def main() -> None:
    df = load_golden()
    rows = [{"column": c, "unit": describe(c)[0], "source": describe(c)[1], "meaning": describe(c)[2],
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
