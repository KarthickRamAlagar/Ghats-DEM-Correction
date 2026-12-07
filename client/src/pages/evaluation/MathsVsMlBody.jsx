import { useEffect, useState } from "react";
import { Scale } from "lucide-react";
import { Card, Note, Tabs } from "./ui";
import { loadMathsResults, loadCompare, fx } from "../../lib/mathsApi";

const tone = (r) => (/BETTER|FASTER/.test(r) ? "text-signal-green" : /MATCH/.test(r) ? "text-signal-amber" : "text-signal-red");

function Col({ title, subtitle, accent, children }) {
  return (
    <div className={`rounded-xl border bg-ink-900/55 p-5 ${accent}`}>
      <h3 className="text-[16px] font-semibold text-white">{title}</h3>
      <p className="text-[12.5px] text-ink-400 mb-4">{subtitle}</p>
      {children}
    </div>
  );
}

function Row({ label, v, best }) {
  return (
    <div className="flex items-baseline justify-between border-b border-ink-800/80 py-1.5 text-[13.5px]">
      <span className="text-ink-300">{label}</span>
      <span className={`font-mono ${best ? "text-signal-green" : "text-ink-100"}`}>{v}</span>
    </div>
  );
}

export default function MathsVsMlBody() {
  const [m, setM] = useState(null);
  const [c, setC] = useState(undefined);
  const [stage, setStage] = useState("cv");
  useEffect(() => { loadMathsResults().then(setM).catch(() => setM(null)); loadCompare().then(setC).catch(() => setC(null)); }, []);

  const ml = c?.ml;
  const mathsId = c?.maths_contender || m?.selected;
  const stages = m ? Object.keys(m.stages) : [];
  const mRow = (s) => m?.stages?.[s]?.rows.find((r) => r.technique === mathsId);
  const mlBest = (s) => (ml?.stages?.[s]?.rows || []).slice().sort((a, b) => a.rmse - b.rmse)[0];
  const rawOf = (s) => m?.stages?.[s]?.rows.find((r) => r.technique === "raw")?.rmse;

  return (
    <>
        {!m && <p className="text-sm text-ink-400">Loading...</p>}

        {m && !ml && (
          <Card title="ML comparison not stored yet" className="mb-6">
            <p className="text-[14px] text-ink-300">The ML arm (gradient boosting, gradient boosting with coordinates, random forest, small neural net) has not been run on the full data yet. When it finishes, its results appear here side by side, with the pass criteria below.</p>
            <p className="text-[13px] text-ink-400 mt-2">Run <span className="font-mono">scripts/run_maths_evaluation.py --ml --out data/final/maths_vs_ml</span>, then store the result as <span className="font-mono">maths_vs_ml.json</span>.</p>
          </Card>
        )}

        {m && <div className="mb-4 overflow-x-auto"><Tabs tabs={stages.map((s) => ({ id: s, label: m.stages[s].label }))} value={stage} onChange={setStage} variant="pill" /></div>}
        <div className="grid gap-4 lg:grid-cols-2 mb-6">
          <Col title="Maths engine" subtitle={`Physics + numerical optimisation · contender: ${mathsId || "-"}`} accent="border-signal-teal/50">
            {m && (<>
              <Row label="Raw CartoDEM RMSE" v={`${fx(rawOf(stage))} m`} />
              <Row label={`${mathsId} RMSE`} v={`${fx(mRow(stage)?.rmse)} m`} best={ml && mlBest(stage) && mRow(stage)?.rmse <= mlBest(stage).rmse} />
              <Row label="Error reduction" v={`${fx(mRow(stage)?.red, 1)}%`} />
              <Row label="NMAD" v={`${fx(mRow(stage)?.nmad)} m`} />
              <Row label="LE90" v={`${fx(mRow(stage)?.le90)} m`} />
              <Row label="Fit + predict per fold" v={`${fx(m.techniques.find((t) => t.id === mathsId)?.seconds_per_fold, 1)} s`} best={ml && c.timing && c.timing.maths < c.timing.ml} />
              <p className="text-[12px] text-ink-400 mt-3">Exact term contributions, 90% conformal intervals, no black box.</p>
            </>)}
          </Col>
          <Col title="ML comparison arm" subtitle={ml ? `Best ML model: ${c.ml_contender}` : "Gradient boosting · random forest · neural net"} accent="border-signal-violet/50">
            {ml ? (<>
              <Row label="Raw CartoDEM RMSE" v={`${fx(rawOf(stage))} m`} />
              <Row label={`${mlBest(stage)?.technique} RMSE`} v={`${fx(mlBest(stage)?.rmse)} m`} best={mlBest(stage) && mRow(stage)?.rmse > mlBest(stage).rmse} />
              <Row label="Error reduction" v={`${fx(mlBest(stage)?.red, 1)}%`} />
              <Row label="NMAD" v={`${fx(mlBest(stage)?.nmad)} m`} />
              <Row label="LE90" v={`${fx(mlBest(stage)?.le90)} m`} />
              <Row label="Fit + predict per fold" v={`${fx(c.timing?.ml, 1)} s`} best={c.timing && c.timing.ml < c.timing.maths} />
              <p className="text-[12px] text-ink-400 mt-3">Same inputs and tuning method as the Maths engine. Coordinates only for the gradient-boosting-with-xy variant.</p>
            </>) : <p className="text-[13.5px] text-ink-400">Waiting for the comparison run.</p>}
          </Col>
        </div>

        <Card title="Pass criteria" subtitle="Fixed in advance. Maths 'matches' means within 5% of the best ML RMSE." className="mb-6">
          <div className="overflow-x-auto">
            <table className="w-full text-[13.5px]">
              <thead><tr className="text-left text-ink-400 border-b border-ink-700/60"><th className="py-2 pr-3 font-medium">Criterion</th><th className="py-2 pr-3 font-medium">Maths</th><th className="py-2 pr-3 font-medium">ML</th><th className="py-2 font-medium">Result</th></tr></thead>
              <tbody>
                {(c?.verdict || [
                  { criterion: "C1 accuracy, outer CV" }, { criterion: "C2 accuracy, frozen strip" }, { criterion: "C3 transfer, plains to hills" }, { criterion: "C3 transfer, hills to plains" },
                  { criterion: "C4 speed (fit + predict per fold)" }, { criterion: "C5 interval coverage (frozen, target 90%)" },
                ]).map((r) => (
                  <tr key={r.criterion} className="border-b border-ink-800/80">
                    <td className="py-2 pr-3 text-ink-100">{r.criterion}</td>
                    <td className="py-2 pr-3 font-mono text-ink-200">{r.maths || "-"}</td>
                    <td className="py-2 pr-3 font-mono text-ink-200">{r.ml || "-"}</td>
                    <td className={`py-2 font-medium ${r.result ? tone(r.result) : "text-ink-400"}`}>{r.result || "pending"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-3"><Note tone="amber">Results are reported as they come out. If ML wins a criterion it shows as ML better; nothing here is tuned after the fact.</Note></div>
        </Card>
    </>
  );
}
