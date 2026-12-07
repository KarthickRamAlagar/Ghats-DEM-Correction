import { fmtInt, fmtMoney, fmtPct, fmtRange, NO_DATA } from "../../lib/sdgApi";

// columns chosen per SDG tab; every value is real or "No data" (outside the flood data area it is not zero)
const COLS = {
  sdg2: [
    ["Cropland flooded (ha)", (r) => fmtInt(r.cropland_ha_exposed)],
    ["Share of district cropland", (r) => fmtPct(r.pct_cropland)],
    ["District cropland (ha)", (r) => fmtInt(r.district_cropland_ha)],
  ],
  sdg11: [
    ["People exposed", (r) => fmtInt(r.people_exposed)],
    ["Share of district people", (r) => fmtPct(r.pct_pop)],
    ["Hospitals / clinics (OSM)", (r) => (r.osm_hospital == null && r.osm_clinic == null ? NO_DATA : `${fmtInt(r.osm_hospital)} / ${fmtInt(r.osm_clinic)}`)],
  ],
  funding: [
    ["People exposed", (r) => fmtInt(r.people_exposed)],
    ["Cropland flooded (ha)", (r) => fmtInt(r.cropland_ha_exposed)],
    ["Need", (r) => fmtRange(r.need_min, r.need_max, fmtMoney)],
  ],
};

export default function DistrictTable({ rows, kind, onPick, selected }) {
  const cols = COLS[kind];
  if (!rows?.length) return <div className="text-[13px] text-ink-400">{NO_DATA}</div>;
  return (
    <div className="overflow-x-auto rounded-xl border border-ink-700/60">
      <table className="w-full text-[13px]">
        <thead className="bg-ink-850/80 text-ink-200">
          <tr>
            <th className="text-left text-[13px] font-medium px-4 py-3">District</th>
            <th className="text-right text-[13px] font-medium px-4 py-3">Flood data covers</th>
            {cols.map(([h]) => <th key={h} className="text-right text-[13px] font-medium px-4 py-3 whitespace-nowrap">{h}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.district} onClick={onPick ? () => onPick(r) : undefined}
              className={`border-t border-ink-700/50 text-ink-100 hover:bg-ink-850/50 ${onPick ? "cursor-pointer" : ""} ${selected === r.district ? "bg-signal-teal/10" : ""}`}>
              <td className="px-4 py-2.5">{r.district}</td>
              <td className="px-4 py-2.5 text-right text-ink-300">{Math.round((r.coverage ?? 0) * 100)}%</td>
              {cols.map(([h, f]) => <td key={h} className="px-4 py-2.5 text-right tabular-nums">{f(r)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
