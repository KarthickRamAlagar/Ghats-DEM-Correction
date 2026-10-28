"""EDA 3 - correlations with the target, collinearity (VIF) and PCA (SVD). Decides which features go into ridge/lasso and what to drop."""
from _common import TARGET, feature_columns, load_golden, save, subsets

from ghats_dem.eda_stats import correlations, pca_svd, vif
from ghats_dem.feature_dictionary import describe


def main() -> None:
    df = load_golden(drop_outliers=True)
    feats = feature_columns(df)
    out = {"features": feats, "groups": {f: describe(f)[1] for f in feats}}
    for name, s in subsets(df):
        sub = s.sample(min(len(s), 200_000), random_state=42)
        out[name] = {"target_correlation": correlations(sub, feats, TARGET), "vif": vif(sub, feats), "pca": pca_svd(sub, feats)}
    save("correlations.json", out)


if __name__ == "__main__":
    main()
