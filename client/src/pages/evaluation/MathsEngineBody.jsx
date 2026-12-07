import { useEffect, useMemo, useState } from "react";
import { BarChart3 } from "lucide-react";
import { Card, Stat, Note, Tabs } from "./ui";
import { loadMathsResults, GROUPS, fx } from "../../lib/mathsApi";

const STAGES = ["cv", "frozen", "hills_to_plains", "plains_to_hills"];

function Bars({ rows, raw, selected }) {
  const max = Math.max(...rows.map((r) => r.rmse), raw || 0);
  const shown = rows.filter((r) => r.rmse <= max);
  return (
    <div className="space-y-1.5">
      {shown.map((r) => {
        const better = r.rmse < raw;
        return (
          <div key={r.technique} className="flex items-center gap-3 text-[13px]">
            <span className={`w-32 shrink-0 font-mono ${r.technique === selected ? "text-signal-teal" : "text-ink-200"}`}>{r.technique}</span>
            <div className="flex-1 h-4 bg-ink-800/80 rounded-sm relative overflow-hidden">
              <div className={`h-full ${r.technique === "raw" ? "bg-ink-500" : better ? "bg-signal-teal/70" : "bg-signal-red/60"}`} style={{ width: `${Math.min(100, (r.rmse / max) * 100)}%` }} />
              {raw ? <div className="absolute top-0 bottom-0 w-px bg-white/60" style={{ left: `${(raw / max) * 100}%` }} title="raw CartoDEM" /> : null}
            </div>
            <span className="w-14 text-right font-mono text-ink-100">{fx(r.rmse)}</span>
            <span className={`w-16 text-right font-mono ${r.red >= 0 ? "text-signal-green" : "text-signal-red"}`}>{r.red >= 0 ? "+" : ""}{fx(r.red, 1)}%</span>
          </div>
        );
      })}
      <p className="text-[12px] text-ink-400 pt-1">RMSE in metres, lower is better. The white line marks the raw CartoDEM. Percent = reduction against raw.</p>
    </div>
  );
}

export default function MathsEngineBody() {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [stage, setStage] = useState("cv");
  useEffect(() => { loadMathsResults().then(setD).catch((e) => setErr(String(e.message || e))); }, []);

  const info = useMemo(() => Object.fromEntries((d?.techniques || []).map((t) => [t.id, t])), [d]);
  const stages = STAGES.filter((s) => d?.stages?.[s]?.rows?.length);       // a run with --stages cv frozen has no transfer tests: show what exists instead of crashing
  const st = d?.stages?.[stage] ?? d?.stages?.[stages[0]];
  const rows = st?.rows || [];
  const raw = rows.find((r) => r.technique === "raw")?.rmse;
  const best = (s) => (d?.stages?.[s]?.rows || []).filter((r) => r.technique !== "raw").sort((a, b) => a.rmse - b.rmse)[0];
  const bestInterp = (s) => (d?.stages?.[s]?.rows || []).filter((r) => info[r.technique]?.group === "interp").sort((a, b) => a.rmse - b.rmse)[0];
  const bestResid = (s) => (d?.stages?.[s]?.rows || []).filter((r) => info[r.technique]?.group === "residual").sort((a, b) => a.rmse - b.rmse)[0];

  const pairs = stages.map((s) => ({ a: bestResid(s), b: bestInterp(s) })).filter((x) => x.a && x.b);
  const ahead = pairs.filter((x) => x.a.rmse < x.b.rmse).length;
  const missing = STAGES.filter((s) => !stages.includes(s));

  return (
    <>
        {err && <Card><p className="text-[14px] text-signal-red">Could not load the results: {err}</p></Card>}
        {!d && !err && <p className="text-sm text-ink-400">Loading...</p>}

        {d && (
          <>
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-6">
              {stages.map((s) => {
                const b = best(s), raw0 = d.stages[s].rows.find((r) => r.technique === "raw")?.rmse;
                if (!b) return null;
                return <Stat key={s} label={d.stages[s].label} value={`${fx(b.rmse, 2)} m`} sub={`best: ${b.technique} · raw ${fx(raw0, 2)} m · ${fx(b.red, 0)}% lower`} tone="text-signal-teal" />;
              })}
            </div>

            <Card title="Residual correction versus spatial interpolation" subtitle="The best technique of each family, in every test. A residual method fits what terrain, vegetation and radar explain, then handles what is left." className="mb-6">
              <div className="overflow-x-auto">
                <table className="w-full text-[13.5px]">
                  <thead><tr className="text-left text-ink-400 border-b border-ink-700/60"><th className="py-2 pr-3 font-medium">Test</th><th className="py-2 pr-3 font-medium">Best residual / optimisation</th><th className="py-2 pr-3 font-medium">Best spatial interpolation</th><th className="py-2 font-medium text-right">Gap</th></tr></thead>
                  <tbody>
                    {stages.map((s) => {
                      const a = bestResid(s), b = bestInterp(s);
                      if (!a || !b) return null;                                  // needs one technique of each family in this test
                      const g = b.rmse - a.rmse;
                      return (
                        <tr key={s} className="border-b border-ink-800/80">
                          <td className="py-2 pr-3 text-ink-100">{d.stages[s].label}</td>
                          <td className="py-2 pr-3 font-mono"><span className="text-signal-teal">{a.technique}</span> {fx(a.rmse)} m</td>
                          <td className="py-2 pr-3 font-mono"><span className="text-signal-sky">{b.technique}</span> {fx(b.rmse)} m</td>
                          <td className={`py-2 text-right font-mono ${g > 0 ? "text-signal-green" : "text-signal-red"}`}>{g > 0 ? "-" : "+"}{fx(Math.abs(g))} m</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <div className="mt-3"><Note tone="teal">{pairs.length === 0 ? "This run has no spatial-interpolation technique to compare with. " : ahead === pairs.length ? `In all ${pairs.length} test${pairs.length > 1 ? "s" : ""} shown the best residual method is ahead of the best spatial interpolation. ` : `The best residual method is ahead of the best spatial interpolation in ${ahead} of ${pairs.length} tests. `}The winning technique can differ from test to test. The chosen model is <b>{d.selected}</b>: {d.selection_rule}{missing.length ? ` Not in this run: ${missing.join(", ")} (run scripts/run_maths_evaluation.py without --stages to add them).` : ""}</Note></div>
            </Card>

            <Card title="All techniques" subtitle="Switch between the tests. Every score is on rows the technique was not fitted on, with a 5 km buffer around the test area." className="mb-6">
              <div className="mb-4"><Tabs tabs={stages.map((s) => ({ id: s, label: d.stages[s].label }))} value={st === d.stages[stage] ? stage : stages[0]} onChange={setStage} variant="pill" /></div>
              <Bars rows={rows} raw={raw} selected={d.selected} />
              <div className="overflow-x-auto mt-5">
                <table className="w-full text-[13px]">
                  <thead><tr className="text-left text-ink-400 border-b border-ink-700/60"><th className="py-2 pr-3 font-medium">Technique</th><th className="py-2 pr-3 font-medium">Family</th><th className="py-2 pr-3 text-right font-medium">RMSE</th><th className="py-2 pr-3 text-right font-medium">NMAD</th><th className="py-2 pr-3 text-right font-medium">LE90</th><th className="py-2 text-right font-medium">R²</th></tr></thead>
                  <tbody>
                    {rows.map((r) => {
                      const g = GROUPS[info[r.technique]?.group] || GROUPS.baseline;
                      return (
                        <tr key={r.technique} className="border-b border-ink-800/80" title={info[r.technique]?.description}>
                          <td className={`py-1.5 pr-3 font-mono ${r.technique === d.selected ? "text-signal-teal" : "text-ink-100"}`}>{r.technique}{r.technique === d.selected ? " ★" : ""}</td>
                          <td className="py-1.5 pr-3"><span className={`text-[11px] border rounded-full px-2 py-0.5 ${g.cls}`}>{g.label}</span></td>
                          <td className="py-1.5 pr-3 text-right font-mono">{fx(r.rmse)}</td>
                          <td className="py-1.5 pr-3 text-right font-mono">{fx(r.nmad)}</td>
                          <td className="py-1.5 pr-3 text-right font-mono">{fx(r.le90)}</td>
                          <td className="py-1.5 text-right font-mono">{fx(r.r2)}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <p className="text-[12px] text-ink-400 mt-2">{st?.n?.toLocaleString()} rows scored in this test. Hover a technique for its description.</p>
            </Card>

            <Card title="Is the gain real? Paired block bootstrap" subtitle={`Outer cross-validation, compared with the best spatial interpolation (${d.bootstrap.reference}). Negative = lower error. Holm-adjusted p-values.`} className="mb-6">
              <div className="overflow-x-auto">
                <table className="w-full text-[13px]">
                  <thead><tr className="text-left text-ink-400 border-b border-ink-700/60"><th className="py-2 pr-3 font-medium">Technique</th><th className="py-2 pr-3 text-right font-medium">RMSE</th><th className="py-2 pr-3 text-right font-medium">Change (m)</th><th className="py-2 pr-3 text-right font-medium">95% interval</th><th className="py-2 text-right font-medium">p (Holm)</th></tr></thead>
                  <tbody>
                    {d.bootstrap.rows.map((r) => (
                      <tr key={r.technique} className="border-b border-ink-800/80">
                        <td className={`py-1.5 pr-3 font-mono ${r.sig ? "text-signal-teal" : "text-ink-100"}`}>{r.technique}{r.sig ? "  significantly better" : ""}</td>
                        <td className="py-1.5 pr-3 text-right font-mono">{fx(r.rmse)}</td>
                        <td className="py-1.5 pr-3 text-right font-mono">{r.delta > 0 ? "+" : ""}{fx(r.delta)}</td>
                        <td className="py-1.5 pr-3 text-right font-mono text-ink-300">[{fx(r.lo)}, {fx(r.hi)}]</td>
                        <td className="py-1.5 text-right font-mono">{fx(r.p)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>

            <Card title="How the test was built" subtitle="No random split: nearby points share their errors, so a random split would flatter every method.">
              <div className="grid gap-3 sm:grid-cols-5 mb-4">
                {d.split.strips.map((s) => (
                  <div key={s.id} className={`rounded-lg border px-3 py-2.5 ${s.role.startsWith("frozen") ? "border-signal-amber/60 bg-signal-amber/10" : "border-ink-700/60 bg-ink-900/40"}`}>
                    <p className="text-[12px] text-ink-400">Strip {s.id}</p>
                    <p className="font-mono text-[15px] text-white">{s.rows.toLocaleString()}</p>
                    <p className="text-[12px] text-ink-300">{s.role}</p>
                  </div>
                ))}
              </div>
              <Note tone="amber">Five latitude strips. Strip 2 is frozen and scored once. The other four take turns as the test strip, with the rest as training minus a 5 km buffer. Tuning uses inner 10 km block folds on training rows only. The residual-versus-ML comparison is in the next tab.</Note>
            </Card>
          </>
        )}
    </>
  );
}
