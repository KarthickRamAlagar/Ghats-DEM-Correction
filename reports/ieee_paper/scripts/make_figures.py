"""Build every figure of the IEEE paper from the project's own result files.

Run from the repository root:
    python reports/ieee_paper/scripts/make_figures.py

Sources
  client/public/data/maths_results.json      16-technique evaluation (CV, frozen strip, transfer, bootstrap)
  eda/precomputed/*.json                     target distribution, variogram, map accuracy, error map
  config/boundaries/tamil_nadu.geojson       state outline
  DATUM_RK below                             datum_rk scores from the final evaluation run (as on the review slides)

PRISMA counts: fill PRISMA below with the numbers from your own search log, then re-run.
Any value left as None is drawn as a red "n = ?" so an unfilled box cannot slip into the submission.
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle
from matplotlib.collections import PatchCollection
from matplotlib.colors import TwoSlopeNorm

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parents[1] / "figures"
OUT.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- style
BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
GREY, INK, INK2, GRID = "#b3b3b3", "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({
    "font.family": "serif", "font.serif": ["DejaVu Serif"], "font.size": 8,
    "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": GRID,
    "grid.linewidth": 0.6, "axes.axisbelow": True, "savefig.dpi": 300, "savefig.bbox": "tight",
    "legend.frameon": False,
})
COL1 = 3.5   # IEEE single column width, inches
COL2 = 7.16  # IEEE double column width

# datum_rk, final full-data run (review slides 46-48, 52)
DATUM_RK = {
    "cop": {"cv_rmse": 1.000, "cv_r2": 0.643, "cv_nmad": 0.721, "cv_le90": 1.514,
            "fr_rmse": 0.848, "fr_r2": 0.600, "fr_nmad": 0.615, "fr_le90": 1.213},
    "all": {"cv_rmse": 0.980, "cv_r2": 0.657, "cv_nmad": 0.711, "cv_le90": 1.495,
            "fr_rmse": 0.804, "fr_r2": 0.640, "fr_nmad": 0.601, "fr_le90": 1.194},
}

# PRISMA 2020 counts - REPLACE None with the numbers from your search log
PRISMA = {
    "db": None,          # records from databases (IEEE Xplore, Scopus, Web of Science)
    "other": None,       # records from other sources (Google Scholar, citation chasing)
    "dupes": None,       # duplicates removed
    "screened": None,    # records screened on title/abstract
    "excl_screen": None, # excluded at screening
    "fulltext": None,    # full texts assessed
    "excl_full": None,   # full texts excluded (with reasons)
    "included": 16,      # studies in the review table (Table I of the paper)
}


def load(p):
    return json.loads((ROOT / p).read_text(encoding="utf-8"))


RES = load("client/public/data/maths_results.json")
NICE = {"raw": "Raw CartoDEM", "median_shift": "Median shift", "idw": "IDW", "nearest": "Nearest",
        "linear": "Linear interp.", "cubic": "Cubic interp.", "spline": "Thin-plate spline",
        "kriging_ok": "Ordinary kriging", "nuth_kaab": "Nuth-Kääb", "physics": "Physics (LM)",
        "ridge": "Ridge", "huber": "Huber (IRLS)", "lasso": "Lasso", "kernel_ridge": "Kernel ridge",
        "physics_ridge": "Physics + ridge", "reg_kriging": "Regression-kriging"}


def save(fig, name):
    fig.savefig(OUT / f"{name}.png")
    plt.close(fig)
    print("wrote", OUT / f"{name}.png")


# ---------------------------------------------------------------- boxes helper
def box(ax, x, y, w, h, text, fc="#ffffff", ec=INK2, fs=6.4, weight="normal", color=INK):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.008,rounding_size=0.012",
                                fc=fc, ec=ec, lw=0.8))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, weight=weight,
            color=color, wrap=True, linespacing=1.25)


def arrow(ax, x0, y0, x1, y1):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                arrowprops=dict(arrowstyle="-|>", color=INK2, lw=0.8, shrinkA=0, shrinkB=0))


def n(v):
    return "n = ?" if v is None else f"n = {v:,}"


# ---------------------------------------------------------------- Fig 1 PRISMA
def fig_prisma():
    fig, ax = plt.subplots(figsize=(COL1, 4.3))
    ax.set_xlim(0, 1.02); ax.set_ylim(0, 1); ax.axis("off")
    ax.grid(False)
    red = lambda v: "#c00000" if v is None else INK
    stages = [("Identification", 0.80, 0.97), ("Screening", 0.235, 0.77), ("Included", 0.045, 0.205)]
    for lab, y0, y1 in stages:
        ax.add_patch(Rectangle((0.0, y0), 0.07, y1 - y0, fc="#dbe9f9", ec="none"))
        ax.text(0.035, (y0 + y1) / 2, lab, rotation=90, ha="center",
                va="center", fontsize=6.5, weight="bold", color=INK)
    L, W, R, WR, H = 0.095, 0.43, 0.575, 0.435, 0.13
    box(ax, L, 0.82, W, H, "Database records\n(IEEE Xplore, Scopus,\nWeb of Science); " + n(PRISMA["db"]), color=red(PRISMA["db"]))
    box(ax, R, 0.82, WR, H, "Other sources\n(Scholar, citations)\n" + n(PRISMA["other"]), color=red(PRISMA["other"]))
    box(ax, L, 0.63, W, H, "Records after duplicates\nremoved\n" + n(PRISMA["screened"]), color=red(PRISMA["screened"]))
    box(ax, R, 0.63, WR, H, "Duplicates removed\n" + n(PRISMA["dupes"]), color=red(PRISMA["dupes"]))
    box(ax, L, 0.44, W, H, "Titles and abstracts\nscreened\n" + n(PRISMA["screened"]), color=red(PRISMA["screened"]))
    box(ax, R, 0.44, WR, H, "Excluded: off-topic,\nno vertical accuracy\n" + n(PRISMA["excl_screen"]), color=red(PRISMA["excl_screen"]))
    box(ax, L, 0.25, W, H, "Full texts assessed\nfor eligibility\n" + n(PRISMA["fulltext"]), color=red(PRISMA["fulltext"]))
    box(ax, R, 0.25, WR, H, "Excluded: no independent\nreference or no error\nstatistics; " + n(PRISMA["excl_full"]), color=red(PRISMA["excl_full"]))
    box(ax, L, 0.06, W, H, "Studies included in\nthe review (Table I)\n" + n(PRISMA["included"]), fc="#dbe9f9", weight="bold")
    for y in (0.82, 0.63, 0.44, 0.25):
        arrow(ax, L + W / 2, y, L + W / 2, y - 0.06)
    for y in (0.63, 0.44, 0.25):
        arrow(ax, L + W, y + H / 2, R, y + H / 2)
    ax.plot([R + WR / 2, R + WR / 2, L + W], [0.82, 0.785, 0.785], color=INK2, lw=0.8)
    save(fig, "fig1_prisma")


# ---------------------------------------------------------------- Fig 2 architecture
def fig_architecture():
    fig, ax = plt.subplots(figsize=(COL2, 3.4))
    ax.set_xlim(-0.01, 1.01); ax.set_ylim(0, 1.04); ax.axis("off"); ax.grid(False)
    W, H, GAP = 0.165, 0.17, 0.0425
    xs = [i * (W + GAP) for i in range(5)]
    heads = ["Data\nsources", "ETL: bronze \u2192\nsilver \u2192 gold", "Feature\nmatrix X",
             "Mathematical\nengine", "Outputs"]
    cols = [
        ["ICESat-2 ATL08\n(reference height)", "CartoDEM 30 m\n(map to correct)",
         "Copernicus GLO-30,\nAW3D30, NASADEM", "WorldCover, canopy\nheight, Sentinel-2"],
        ["Bronze: raw files,\nSOURCE.json with\nURL, date, SHA-256", "Silver: 1-arc-second\ngrid, bilinear sample\nat every ATL08 point",
         "Gold: Parquet table,\n856,856 points,\noutliers flagged", None],
        ["DEM differences\nZ\u2096 \u2212 Z_raw", "Position x, y\n(datum plane)", "Terrain: log h,\nslope, ruggedness",
         "Vegetation: tree\nshare, canopy, NDVI"],
        ["Weighted ridge,\nw = 1/(0.3\u00b2 + u\u00b2),\n\u03bb by inner block CV", "Ordinary kriging of\nresiduals, shrunk\nby factor s",
         "Validation: strips,\n5 km buffer, frozen\nstrip, block bootstrap", None],
        ["Corrected DEM\nZ_raw + \u0394\u1e90 with\n90 % conformal band", "Additive breakdown\nof each correction",
         "HAND flood what-if\nand exposure\n(planning prototype)", None],
    ]
    shade = {(1, 2), (3, 0), (3, 1)}
    for c, (x, head, items) in enumerate(zip(xs, heads, cols)):
        ax.text(x + W / 2, 0.985, head, ha="center", va="center", fontsize=6.8, weight="bold", color=BLUE)
        k = [t for t in items if t]
        top = 0.92
        step = (top - 0.04) / 4
        for i, t in enumerate(k):
            y = top - (i + 1) * step + (step - H) / 2 - 0.5 * step * (4 - len(k))
            box(ax, x, y, W, H, t, fs=6.3, fc="#dbe9f9" if (c, i) in shade else "#ffffff")
            if c in (1, 3) and i < len(k) - 1:
                arrow(ax, x + W / 2, y, x + W / 2, y - (step - H))
        if c < 4:
            arrow(ax, x + W + 0.004, 0.47, x + W + GAP - 0.004, 0.47)
    save(fig, "fig2_architecture")


# ---------------------------------------------------------------- Fig 3 study area + strips
def fig_study_area():
    gj = load("config/boundaries/tamil_nadu.geojson")
    cells = load("eda/precomputed/error_map_cells.json")
    fig, ax = plt.subplots(figsize=(COL1, 3.6))
    ax.grid(False)
    d = cells["cell_deg"]
    patches, vals = [], []
    for c in cells["cells"]:
        if c["n"] < 5:
            continue
        patches.append(Rectangle((c["lon"] - d / 2, c["lat"] - d / 2), d, d))
        vals.append(max(-8.0, min(4.0, c["median"])))
    pc = PatchCollection(patches, cmap="RdBu", norm=TwoSlopeNorm(vmin=-8, vcenter=0, vmax=4), linewidth=0)
    pc.set_array(vals)
    ax.add_collection(pc)
    for poly in gj["features"][0]["geometry"]["coordinates"]:
        ring = poly[0]
        ax.plot([p[0] for p in ring], [p[1] for p in ring], color=INK, lw=0.5)
    lat0, lat1 = 8.03 - 0.05, 13.62 + 0.05
    step = (lat1 - lat0) / 5
    for k in range(6):
        ax.axhline(lat0 + k * step, color=INK2, lw=0.5, ls="--")
    for k in range(5):
        y = lat0 + (k + 0.5) * step
        lab = f"Strip {k}" + (" (frozen)" if k == 2 else "")
        ax.text(80.55, y, lab, fontsize=6.5, va="center", color=BLUE if k == 2 else INK2,
                weight="bold" if k == 2 else "normal")
    ax.add_patch(Rectangle((76.1, lat0 + 2 * step), 4.4, step, fc=BLUE, alpha=0.06, ec="none"))
    ax.set_xlim(76.1, 80.5); ax.set_ylim(7.9, 13.8); ax.set_aspect("equal")
    ax.set_xlabel("Longitude (°E)"); ax.set_ylabel("Latitude (°N)")
    cb = fig.colorbar(pc, ax=ax, fraction=0.04, pad=0.14, orientation="horizontal")
    cb.set_label("Median CartoDEM error ΔZ per 0.05° cell (m)", fontsize=7)
    cb.ax.tick_params(labelsize=6.5)
    save(fig, "fig3_study_area")


# ---------------------------------------------------------------- Fig 4 target distribution
def fig_distribution():
    ov = load("eda/precomputed/overview.json")["by_region"]["tamil_nadu"]
    h = ov["histogram_clipped_pm30m"]
    e, c = h["edges"], h["counts"]
    fig, ax = plt.subplots(figsize=(COL1, 2.0))
    ax.bar([(e[i] + e[i + 1]) / 2 for i in range(len(c))], c, width=0.85, color=BLUE)
    ax.set_yscale("log")
    ax.set_xlabel("ΔZ = Z_ref − Z_raw (m), clipped to ±30 m")
    ax.set_ylabel("Points (log scale)")
    ax.text(-29.5, c[0] * 1.3, "left tail\n(≤ −30 m)", fontsize=6, color=INK2)
    save(fig, "fig4_error_distribution")


# ---------------------------------------------------------------- Fig 5 variogram
def fig_variogram():
    v = load("eda/precomputed/variogram.json")["points"]
    fig, ax = plt.subplots(figsize=(COL1, 1.9))
    ax.plot([p["distance_km"] for p in v], [p["semivariance"] for p in v], color=BLUE, lw=2,
            marker="o", ms=4, mec="white", mew=0.8)
    ax.axvline(5, color=ORANGE, lw=1, ls="--")
    ax.text(8, 4600, "5 km CV buffer", color=INK, fontsize=6.5)
    ax.set_xlabel("Lag distance (km)"); ax.set_ylabel("Semivariance (m²)")
    save(fig, "fig5_variogram")


# ---------------------------------------------------------------- Fig 6 map accuracy by slope
def fig_dem_accuracy():
    g = load("eda/precomputed/global_dems.json")
    keys = [("raw_z", "CartoDEM", BLUE), ("cop_z", "Copernicus", ORANGE), ("aw_z", "AW3D30", AQUA), ("nasa_z", "NASADEM", YELLOW)]
    bands = g["by_slope"]
    labels = ["Flat\n(<5°)", "Rolling\n(5–15°)", "Steep\n(≥15°)"]
    fig, ax = plt.subplots(figsize=(COL1, 2.1))
    w = 0.19
    for j, (k, lab, col) in enumerate(keys):
        xs = [i + (j - 1.5) * (w + 0.01) for i in range(len(bands))]
        ys = [b["maps"][k]["rmse_plane"] for b in bands]
        ax.bar(xs, ys, width=w, color=col, label=lab)
    ax.set_xticks(range(len(bands)), [f"{l}\nn={b['n']:,}" for l, b in zip(labels, bands)])
    ax.set_ylabel("RMSE after offset + tilt (m)")
    ax.legend(ncol=4, fontsize=6.3, loc="upper left", bbox_to_anchor=(0, 1.15), handlelength=1)
    save(fig, "fig6_dem_accuracy")


# ---------------------------------------------------------------- Fig 7 technique race
def fig_race():
    cv = {r["technique"]: r for r in RES["stages"]["cv"]["rows"]}
    fr = {r["technique"]: r for r in RES["stages"]["frozen"]["rows"]}
    order = sorted(cv, key=lambda t: cv[t]["rmse"], reverse=True)
    names = [NICE[t] for t in order] + ["datum_rk (Cop.)", "datum_rk (Cop.+AW+NASA)"]
    cvv = [cv[t]["rmse"] for t in order] + [DATUM_RK["cop"]["cv_rmse"], DATUM_RK["all"]["cv_rmse"]]
    frv = [fr[t]["rmse"] for t in order] + [DATUM_RK["cop"]["fr_rmse"], DATUM_RK["all"]["fr_rmse"]]
    cols = [GREY] * len(order) + [BLUE, BLUE]
    fig, axs = plt.subplots(1, 2, figsize=(COL2, 3.2), sharey=True)
    for ax, vals, title in ((axs[0], cvv, "Outer spatial CV (240,000 points)"),
                            (axs[1], frv, "Frozen strip, scored once (60,000 points)")):
        y = range(len(names))
        ax.barh(y, vals, color=cols, height=0.7)
        for i, v in enumerate(vals):
            ax.text(min(v, 5.0) + 0.05, i, f"{v:.3f}", va="center", fontsize=6, color=INK)
        ax.set_xlim(0, 5.9); ax.set_title(title, fontsize=8, color=INK)
        ax.set_xlabel("RMSE (m)"); ax.grid(axis="y", visible=False)
    axs[0].set_yticks(range(len(names)), names, fontsize=6.8)
    save(fig, "fig7_technique_race")


# ---------------------------------------------------------------- Fig 8 ablation
def fig_ablation():
    cv = {r["technique"]: r for r in RES["stages"]["cv"]["rows"]}
    fr = {r["technique"]: r for r in RES["stages"]["frozen"]["rows"]}
    steps = ["Raw", "Median\nshift", "Regr.-\nkriging", "+ Cop.\n+ plane", "+ AW3D30\n+ NASADEM"]
    c = [cv["raw"]["rmse"], cv["median_shift"]["rmse"], cv["reg_kriging"]["rmse"], DATUM_RK["cop"]["cv_rmse"], DATUM_RK["all"]["cv_rmse"]]
    f = [fr["raw"]["rmse"], fr["median_shift"]["rmse"], fr["reg_kriging"]["rmse"], DATUM_RK["cop"]["fr_rmse"], DATUM_RK["all"]["fr_rmse"]]
    fig, ax = plt.subplots(figsize=(COL1, 2.2))
    x = range(len(steps))
    ax.plot(x, c, color=BLUE, lw=2, marker="o", ms=5, mec="white", mew=1, label="Spatial CV")
    ax.plot(x, f, color=ORANGE, lw=2, marker="s", ms=5, mec="white", mew=1, label="Frozen strip")
    for i in x:
        ax.text(i, c[i] + 0.09, f"{c[i]:.2f}", ha="center", fontsize=6, color=INK)
        ax.text(i, f[i] - 0.2, f"{f[i]:.2f}", ha="center", fontsize=6, color=INK)
    ax.set_xticks(list(x), steps, fontsize=6.3); ax.set_ylabel("RMSE (m)"); ax.set_ylim(0.4, 2.6)
    ax.legend(fontsize=6.5, loc="upper right")
    save(fig, "fig8_ablation")


# ---------------------------------------------------------------- Fig 9 transfer
def fig_transfer():
    h2p = {r["technique"]: r for r in RES["stages"]["hills_to_plains"]["rows"]}
    p2h = {r["technique"]: r for r in RES["stages"]["plains_to_hills"]["rows"]}
    ts = ["raw", "median_shift", "nuth_kaab", "physics", "ridge", "lasso", "kernel_ridge", "reg_kriging"]
    fig, ax = plt.subplots(figsize=(COL1, 2.3))
    w = 0.38
    ax.bar([i - w / 2 - 0.01 for i in range(len(ts))], [h2p[t]["rmse"] for t in ts], w, color=BLUE, label="Hills → plains")
    ax.bar([i + w / 2 + 0.01 for i in range(len(ts))], [p2h[t]["rmse"] for t in ts], w, color=ORANGE, label="Plains → hills")
    short = {"raw": "Raw", "median_shift": "Shift", "nuth_kaab": "N-K", "physics": "Phys.", "ridge": "Ridge",
             "lasso": "Lasso", "kernel_ridge": "K-ridge", "reg_kriging": "RK"}
    ax.set_xticks(range(len(ts)), [short[t] for t in ts], fontsize=6.5)
    ax.set_ylabel("RMSE (m)")
    ax.legend(fontsize=6.5, ncol=2, loc="upper left", bbox_to_anchor=(0, 1.13))
    save(fig, "fig9_transfer")


# ---------------------------------------------------------------- Fig 10 bootstrap
def fig_bootstrap():
    rows = [r for r in RES["bootstrap"]["rows"] if r["technique"] not in ("kriging_ok", "cubic", "spline")]
    rows.sort(key=lambda r: r["delta"])
    fig, ax = plt.subplots(figsize=(COL1, 2.4))
    for i, r in enumerate(rows):
        col = BLUE if r["hi"] < 0 else (ORANGE if r["lo"] > 0 else INK2)
        ax.plot([r["lo"], r["hi"]], [i, i], color=col, lw=2, solid_capstyle="round")
        ax.plot(r["delta"], i, "o", color=col, ms=4.5, mec="white", mew=0.8)
    ax.axvline(0, color=INK2, lw=0.8)
    ax.set_yticks(range(len(rows)), [NICE[r["technique"]] for r in rows], fontsize=6.5)
    ax.set_xlabel("ΔRMSE vs ordinary kriging (m), 95 % block-bootstrap CI")
    ax.grid(axis="y", visible=False)
    ax.text(-0.36, len(rows) - 0.6, "better", color=BLUE, fontsize=6.5)
    ax.text(0.35, len(rows) - 0.6, "worse", color=ORANGE, fontsize=6.5)
    save(fig, "fig10_bootstrap")


if __name__ == "__main__":
    for f in (fig_prisma, fig_architecture, fig_study_area, fig_distribution, fig_variogram,
              fig_dem_accuracy, fig_race, fig_ablation, fig_transfer, fig_bootstrap):
        f()
