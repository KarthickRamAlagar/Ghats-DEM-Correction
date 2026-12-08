# IEEE paper: Datum-aware correction of CartoDEM over Tamil Nadu

## Compile
* **Overleaf:** New Project > Upload Project > choose the zip. Compiler: pdfLaTeX. Main file: `main.tex`.
* **Local TeX Live / MiKTeX:** `pdflatex main.tex` twice (the second run fixes the cross-references).

Uses only `IEEEtran` (conference) and standard packages: cite, amsmath, graphicx, booktabs, array, multirow, xcolor, url, hyperref.

## Before submitting
1. **PRISMA counts.** `figures/fig1_prisma.png` shows red `n = ?` in every box except "included = 16".
   Put the numbers from your own database search in the `PRISMA` dict at the top of `scripts/make_figures.py`, then rerun it.
   Do not invent these numbers; examiners can ask for the search log.
2. **Search details** in Section II-A (databases, keywords): check that they match what you actually searched.
3. **Emails:** the two addresses use different domains (`bl.students.amrita.in` and `bl.students.amrita.edu.in`). Check both.
4. **Affiliation:** add the department name if your guide wants it.

## Rebuild the figures
From the repository root (needs matplotlib):

    python reports/ieee_paper/scripts/make_figures.py

| Figure | Source of the numbers |
|---|---|
| fig1 PRISMA | your search log (fill in) |
| fig2 architecture | pipeline design (`docs/`, `etl/`) |
| fig3 study area | `eda/precomputed/error_map_cells.json`, `config/boundaries/tamil_nadu.geojson` |
| fig4 error distribution | `eda/precomputed/overview.json` |
| fig5 variogram | `eda/precomputed/variogram.json` |
| fig6 DEM accuracy | `eda/precomputed/global_dems.json` |
| fig7, fig9, fig10 | `client/public/data/maths_results.json` |
| fig7, fig8 datum_rk bars | final run as reported on the review slides (`DATUM_RK` in the script) |
