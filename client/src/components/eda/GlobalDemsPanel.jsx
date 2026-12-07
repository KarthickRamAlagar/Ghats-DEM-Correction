// How close is each height map to the ICESat-2 reference? Data: GET /api/eda/global-dems (built by eda/compute_global_dems.py).
// Every map is scored on the same points; the median error is removed first, so the bar shows the scatter a correction can work with.
const COLORS = { raw_z: "#f2545b", cop_z: "#60a5fa", aw_z: "#fbbf24", nasa_z: "#a78bfa", fab_z: "#5eead4" };

function Bars({ maps, field, unit = "m" }) {
  const max = Math.max(...maps.map((m) => m[field] ?? 0), 0.001);
  return (
    <div className="space-y-1.5">
      {maps.map((m) => (
        <div key={m.key} className="flex items-center gap-3 text-[13px]">
          <span className="w-44 shrink-0 text-ink-300 truncate">{m.label}</span>
          <div className="flex-1 h-4 bg-ink-800/60 rounded overflow-hidden">
            <div className="h-full rounded" style={{ width: `${(m[field] / max) * 100}%`, backgroundColor: COLORS[m.key] ?? "#94a3b8", opacity: 0.75 }} />
          </div>
          <span className="w-16 shrink-0 font-mono text-right text-ink-200">{m[field].toFixed(3)} {unit}</span>
        </div>
      ))}
    </div>
  );
}

function BandTable({ title, bands, maps }) {
  const keys = maps.map((m) => m.key);
  const usable = bands.filter((b) => b.maps && Object.keys(b.maps).length);
  if (!usable.length) return null;
  return (
    <div className="mt-4">
      <h4 className="text-[13px] font-semibold text-ink-200 mb-1.5">{title}</h4>
      <div className="overflow-x-auto">
        <table className="w-full text-[12.5px]">
          <thead>
            <tr className="text-ink-400 text-left">
              <th className="py-1 pr-3 font-normal">Where</th>
              <th className="py-1 pr-3 font-normal text-right">Points</th>
              {maps.map((m) => <th key={m.key} className="py-1 pr-3 font-normal text-right">{m.label.split(" (")[0]}</th>)}
            </tr>
          </thead>
          <tbody>
            {usable.map((b) => {
              const vals = keys.map((k) => b.maps[k]?.rmse_plane).filter((v) => v != null);
              const best = Math.min(...vals);
              return (
                <tr key={b.band} className="border-t border-ink-700/40">
                  <td className="py-1 pr-3 text-ink-300">{b.band}</td>
                  <td className="py-1 pr-3 text-right font-mono text-ink-400">{b.n.toLocaleString()}</td>
                  {keys.map((k) => {
                    const v = b.maps[k]?.rmse_plane;
                    return (
                      <td key={k} className={`py-1 pr-3 text-right font-mono ${v === best ? "text-signal-teal font-semibold" : "text-ink-200"}`}>
                        {v == null ? "No data" : v.toFixed(2)}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default function GlobalDemsPanel({ query }) {
  const d = query.data;
  return (
    <div className="bg-ink-900/40 backdrop-blur-md border border-ink-700/50 rounded-xl shadow-lg shadow-black/20 p-4">
      <h3 className="text-base font-semibold text-white mb-1">Height map accuracy - which map is closest to the ground?</h3>
      <p className="text-[13px] text-ink-400 mb-3">
        Each height map is compared with the ICESat-2 laser reference on the same points (flagged outlier points removed, as in Evaluation).
        The laser and CartoDEM share one height datum; Copernicus, AW3D30 and NASADEM are measured from the geoid and sit about 90 m higher, and that gap
        tilts across the state. The offset and a flat tilt are removed first, so the bars show only the scatter that remains. Shorter is better.
      </p>
      {query.isLoading ? (
        <p className="text-[13px] text-ink-500">Loading...</p>
      ) : query.isError || !d ? (
        <p className="text-[13px] text-ink-500">No data. Build it with: uv run python eda/compute_global_dems.py</p>
      ) : (
        <>
          <div className="text-[12px] text-ink-500 mb-2">Spread after removing offset and tilt (RMSE), on {d.n_common.toLocaleString()} points that every map covers</div>
          <Bars maps={d.maps} field="rmse_plane" />
          <div className="text-[12px] text-ink-500 mt-4 mb-2">Robust spread (NMAD), less affected by outlier points</div>
          <Bars maps={d.maps} field="nmad_plane" />
          <div className="overflow-x-auto mt-4">
            <table className="w-full text-[12.5px]">
              <thead>
                <tr className="text-ink-400 text-left">
                  <th className="py-1 pr-3 font-normal">Height map</th>
                  <th className="py-1 pr-3 font-normal text-right">Coverage</th>
                  <th className="py-1 pr-3 font-normal text-right">Offset</th>
                  <th className="py-1 pr-3 font-normal text-right">Tilt across state</th>
                  <th className="py-1 pr-3 font-normal text-right">RMSE, offset only</th>
                  <th className="py-1 pr-3 font-normal text-right">RMSE, offset + tilt removed</th>
                  <th className="py-1 pr-3 font-normal text-right">NMAD</th>
                  <th className="py-1 pr-3 font-normal text-right">LE90</th>
                </tr>
              </thead>
              <tbody>
                {d.maps.map((m) => (
                  <tr key={m.key} className="border-t border-ink-700/40">
                    <td className="py-1 pr-3 text-ink-200">{m.label}{m.key === d.best_map ? <span className="ml-2 text-[11px] text-signal-teal">closest</span> : null}</td>
                    <td className="py-1 pr-3 text-right font-mono text-ink-400">{m.coverage_pct.toFixed(1)}%</td>
                    <td className="py-1 pr-3 text-right font-mono text-ink-300">{m.bias_median.toFixed(2)} m</td>
                    <td className="py-1 pr-3 text-right font-mono text-ink-300">{m.tilt_m.toFixed(2)} m</td>
                    <td className="py-1 pr-3 text-right font-mono text-ink-400">{m.rmse_offset.toFixed(3)} m</td>
                    <td className="py-1 pr-3 text-right font-mono text-ink-200">{m.rmse_plane.toFixed(3)} m</td>
                    <td className="py-1 pr-3 text-right font-mono text-ink-200">{m.nmad_plane.toFixed(3)} m</td>
                    <td className="py-1 pr-3 text-right font-mono text-ink-200">{m.le90_plane.toFixed(3)} m</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <BandTable title="By tree cover (RMSE, offset + tilt removed, m)" bands={d.by_tree_cover ?? []} maps={d.maps} />
          <BandTable title="By slope (RMSE, offset + tilt removed, m)" bands={d.by_slope ?? []} maps={d.maps} />
          <p className="text-[12px] text-ink-500 mt-3">
            Reading it: where the maps disagree, the ground height is less certain, and that is where the correction has the most to do.
            FABDEM removes trees and buildings, so compare it with the others in the forest rows. LE90 is the error that 90% of points stay under. A big tilt means that map needs the datum term the correction fits; it is not an error of the map itself.
          </p>
        </>
      )}
    </div>
  );
}
