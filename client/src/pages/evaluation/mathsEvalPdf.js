// Maths evaluation report (PDF). Same report template as the technical report (lib/reportFlow.js): same border, headings, tables and footer.
// Every number comes from the stored results (server /api/maths/results and /api/maths/compare, or the copies in /data). Nothing is typed in here.
import { newReportDoc, Flow, COL } from "../../lib/reportFlow";
import { reportVersionLine } from "../../lib/reportVersion";
import { loadMathsResults, loadCompare } from "../../lib/mathsApi";

const f3 = (v) => (v == null || Number.isNaN(v) ? "-" : Number(v).toFixed(3));
const f1 = (v) => (v == null || Number.isNaN(v) ? "-" : Number(v).toFixed(1));
const STAGE_NOTE = {
  cv: "Outer cross-validation: each latitude strip is predicted by models fitted on the other strips, with a 5 km buffer.",
  frozen: "Frozen strip: scored once, never used to choose or tune anything.",
  hills_to_plains: "Fitted on hills (CartoDEM height 300 m or more), scored on plains.",
  plains_to_hills: "Fitted on plains, scored on hills.",
};

export async function generateMathsEvalPdf() {
  const m = await loadMathsResults();
  const c = await loadCompare();
  const doc = newReportDoc();
  const f = new Flow(doc, { label: "Model Evaluation Report" });
  f.disclaimer = "This report presents results stored by the Maths evaluation. Please cross-verify them, as results can contain errors.";
  f.title("Model evaluation report", `How far to trust the Maths elevation correction over ${m.region}`);
  f.indexAll = true;
  const indexPage = f.reserveContents("Contents", "What is in this report and where to find it.", { same: true });

  const cv = m.stages.cv?.rows || [], fr = m.stages.frozen?.rows || [];
  const raw = cv.find((r) => r.technique === "raw"), sel = cv.find((r) => r.technique === m.selected), selFr = fr.find((r) => r.technique === m.selected);
  f.section("Summary");
  f.para(`${m.source} The correction predicts the signed error elevation_ref - raw_z and the corrected DEM is raw_z plus that prediction. The Maths engine uses physics terms, closed-form and iterative optimisation and kriging; no machine learning is inside it.`);
  f.kpi([
    { label: "Raw CartoDEM RMSE", value: `${f3(raw?.rmse)} m`, sub: "outer CV", color: COL.blue },
    { label: `Selected: ${m.selected}`, value: `${f3(sel?.rmse)} m`, sub: `${f1(sel?.red)}% lower`, color: COL.green },
    { label: "Same model, frozen strip", value: `${f3(selFr?.rmse)} m`, sub: `${f1(selFr?.red)}% lower` },
    { label: "Rows scored (CV)", value: (m.stages.cv?.n || 0).toLocaleString(), sub: "after outlier removal" },
  ]);
  f.para(`Selection rule: ${m.selection_rule}`, { size: 8, color: COL.grey });

  Object.entries(m.stages).forEach(([k, st]) => {
    f.section(st.label, { index: true, level: 2, minSpace: 70 });
    f.para(`${STAGE_NOTE[k] || ""} Scored rows: ${(st.n || 0).toLocaleString()}. Errors in metres.`, { size: 8, color: COL.grey });
    f.table([
      { label: "Technique", key: "technique", left: true, w: 3 }, { label: "RMSE", key: "rmse", fmt: f3 }, { label: "Gain %", key: "red", fmt: f1 },
      { label: "NMAD", key: "nmad", fmt: f3 }, { label: "LE90", key: "le90", fmt: f3 }, { label: "R2", key: "r2", fmt: f3 },
    ], st.rows, { highlight: (r) => (r.technique === m.selected ? "win" : null) });
  });

  f.section("Is the gain real?");
  f.para(`Paired block bootstrap on the outer-CV errors, reference ${m.bootstrap.reference}; p-values corrected for many comparisons (Holm). A negative change means lower error than the reference.`, { size: 8, color: COL.grey });
  f.table([
    { label: "Technique", key: "technique", left: true, w: 3 }, { label: "RMSE", key: "rmse", fmt: f3 }, { label: "Change", key: "delta", fmt: f3 },
    { label: "CI low", key: "lo", fmt: f3 }, { label: "CI high", key: "hi", fmt: f3 }, { label: "p (Holm)", key: "p", fmt: f3 }, { label: "Clearly better", key: "sig", fmt: (v) => (v ? "Yes" : "No") },
  ], m.bootstrap.rows);

  f.section("The techniques");
  f.table([{ label: "Technique", key: "id", left: true, w: 2 }, { label: "Group", key: "group", left: true, w: 1.5 }, { label: "What it does", key: "description", left: true, w: 6 }, { label: "s / fold", key: "seconds_per_fold", fmt: f1 }], m.techniques);

  f.section("Maths versus ML");
  if (!c) {
    f.para("The comparison run has not been stored yet. Run scripts/run_maths_evaluation.py --ml --out data/final/maths_vs_ml and export the result.", { color: COL.grey });
  } else {
    f.para(`Criteria were fixed before any ML score existed. Maths contender: ${c.maths_contender}. ML contender: ${c.ml_contender}. Both use the same rows, strips, buffer and inner block CV for tuning.`, { size: 8, color: COL.grey });
    f.table([{ label: "Criterion", key: "criterion", left: true, w: 4 }, { label: "Maths", key: "maths", left: true, w: 2.4 }, { label: "ML", key: "ml", left: true, w: 2.4 }, { label: "Result", key: "result", left: true, w: 2 }],
      c.verdict || [], { highlight: (r) => (/Maths (BETTER|FASTER)/.test(r.result || "") ? "win" : null) });
    Object.entries(c.ml.stages || {}).forEach(([k, st]) => {
      f.h2(m.stages[k]?.label || k);
      f.table([{ label: "ML technique", key: "technique", left: true, w: 3 }, { label: "RMSE", key: "rmse", fmt: f3 }, { label: "Gain %", key: "red", fmt: f1 }, { label: "NMAD", key: "nmad", fmt: f3 }, { label: "LE90", key: "le90", fmt: f3 }, { label: "R2", key: "r2", fmt: f3 }], st.rows);
    });
  }

  f.section("Limits of this study");
  [
    "Gross outliers (flagged in the golden layer) are removed before scoring; RMSE is after their removal.",
    "Up to 40,000 rows are used to fit each model and up to 60,000 rows are scored per fold.",
    "Hills and plains are split by CartoDEM height; a model that sees coordinates can use nearby points of the other class, so transfer scores of such models are optimistic.",
    "The reference is ICESat-2 ATL08 terrain height, itself measured with error. Intervals are split-conformal and nominal 90%; the frozen-strip coverage is reported in the comparison, not assumed.",
    "Heights in the golden layer may carry a datum (geoid) offset; this has not been resolved and may affect every model.",
  ].forEach((t) => f.bullet(t, COL.blue));

  f.fillIndex(indexPage);
  f.versionLine = await reportVersionLine();
  f.finish();
  doc.save("maths-dem-correction-evaluation-report.pdf");
}
