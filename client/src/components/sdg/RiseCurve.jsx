import { fmtInt } from "../../lib/sdgApi";

// Line chart of exposure against the water rise: corrected DEM (teal), raw DEM (amber), the chosen rise as a dotted line.
export default function RiseCurve({ curve, rise, field = "km2", title, unit }) {
  if (!curve?.corrected) return <p className="text-[13px] text-ink-300">{curve?.note ?? "No data"}</p>;
  const W = 520, H = 260, L = 72, R = 12, T = 12, B = 36;
  const xs = curve.rises, c = curve.corrected[field], r = curve.raw[field];
  if (c.every((v) => v == null)) return <p className="text-[13px] text-ink-300">No data</p>;
  const max = Math.max(1e-9, ...c.map((v) => v ?? 0), ...r.map((v) => v ?? 0));
  const X = (v) => L + ((v - xs[0]) / (xs[xs.length - 1] - xs[0])) * (W - L - R);
  const Y = (v) => T + (1 - v / max) * (H - T - B);
  const path = (a) => a.map((v, i) => `${i ? "L" : "M"}${X(xs[i]).toFixed(1)},${Y(v ?? 0).toFixed(1)}`).join(" ");
  const ticks = [0, 0.5, 1].map((k) => k * max);
  return (
    <div className="rounded-xl border border-ink-700/60 bg-ink-900/50 p-4">
      <div className="text-[13px] font-medium text-white mb-2">{title}</div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={title}>
        {ticks.map((t) => <g key={t}><line x1={L} x2={W - R} y1={Y(t)} y2={Y(t)} stroke="#334155" strokeWidth="1" /><text x={L - 6} y={Y(t) + 4} textAnchor="end" fontSize="11" fill="#94a3b8">{fmtInt(t)}</text></g>)}
        {[0, 2, 4, 6, 8, 10].map((v) => <text key={v} x={X(Math.max(v, xs[0]))} y={H - 14} textAnchor="middle" fontSize="11" fill="#94a3b8">{v} m</text>)}
        <line x1={X(rise)} x2={X(rise)} y1={T} y2={H - B} stroke="#e2e8f0" strokeDasharray="3 4" />
        <path d={path(r)} fill="none" stroke="#f59e0b" strokeWidth="2" />
        <path d={path(c)} fill="none" stroke="#2dd4bf" strokeWidth="2" />
        <text x={12} y={H / 2} fontSize="11" fill="#94a3b8" transform={`rotate(-90 12 ${H / 2})`} textAnchor="middle">{unit}</text>
      </svg>
    </div>
  );
}
