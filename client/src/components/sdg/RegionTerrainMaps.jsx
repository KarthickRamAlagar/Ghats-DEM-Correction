import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { MapContainer, TileLayer, ImageOverlay } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import { DARK_BASEMAP_URL, DARK_BASEMAP_ATTRIBUTION } from "../ImageryOverlayLayer";
import { fetchRegionTerrain, fmtInt, NO_DATA } from "../../lib/sdgApi";
import { Banner, DataTable } from "./Ui";

// Flood maps tab: the same what-if on the raw and on the corrected DEM, side by side, for each mapped flood area.
export default function RegionTerrainMaps() {
  const [rise, setRise] = useState(2);
  const [r2, setR2] = useState(2);
  const q = useQuery({ queryKey: ["sdg-region-terrain", r2], queryFn: () => fetchRegionTerrain({ rise_m: r2 }), retry: 0 });
  const areas = (q.data?.areas ?? []).filter((a) => a.bbox);
  return (
    <div className="mt-5">
      <label className="block text-[13px] text-ink-200">Water rise above sea level: <b className="text-white">{rise} m</b>
        <input type="range" min="0.5" max="10" step="0.5" value={rise} onChange={(e) => setRise(+e.target.value)} onMouseUp={() => setR2(rise)} onTouchEnd={() => setR2(rise)} onKeyUp={() => setR2(rise)} className="block w-64 mt-2" /></label>
      {q.isLoading && <p className="mt-4 text-[13px] text-ink-300">Working out both maps...</p>}
      {q.isError && <div className="mt-4"><Banner tone="amber">{q.error.message}</Banner></div>}
      {areas.map((a) => {
        const b = [[a.bbox[1], a.bbox[0]], [a.bbox[3], a.bbox[2]]];
        return (
          <div key={a.id} className="mt-6">
            <h3 className="text-[15px] font-semibold text-white">{a.label}</h3>
            {a.error ? <p className="text-[13px] text-ink-300">{a.error}</p> : (
              <>
                <div className="mt-2 grid grid-cols-1 lg:grid-cols-2 gap-3">
                  {[["Raw DEM", a.image_raw], ["Corrected DEM", a.image_corrected]].map(([t, img]) => (
                    <div key={t} className="rounded-xl overflow-hidden border border-ink-700/60 isolate">
                      <div className="px-3 py-1.5 text-[13px] text-ink-200 bg-ink-900/70">{t}</div>
                      <div className="h-[280px]"><MapContainer bounds={b} attributionControl={false} style={{ width: "100%", height: "100%", background: "#08090b" }}><TileLayer url={DARK_BASEMAP_URL} attribution={DARK_BASEMAP_ATTRIBUTION} /><ImageOverlay url={img} bounds={b} /></MapContainer></div>
                    </div>
                  ))}
                </div>
                <div className="mt-3"><DataTable caption="Raw vs corrected" rowKey={(r) => r.k} columns={[{ key: "k", label: "Area", align: "left" }, { key: "r", label: "Under water, raw", align: "right" }, { key: "c", label: "Under water, corrected", align: "right" }, { key: "d", label: "Area that changes", align: "right" }, { key: "pr", label: "People, raw", align: "right" }, { key: "pc", label: "People, corrected", align: "right" }]}
                  rows={[{ k: a.label, r: `${fmtInt(a.raw_km2)} km²`, c: `${fmtInt(a.corrected_km2)} km²`, d: `${fmtInt(a.changes_km2)} km²`, pr: a.people_raw == null ? NO_DATA : fmtInt(a.people_raw), pc: a.people_corrected == null ? NO_DATA : fmtInt(a.people_corrected) }]} /></div>
              </>
            )}
          </div>
        );
      })}
      {q.data && <p className="mt-4 text-[12.5px] text-ink-400 max-w-3xl">{q.data.note} Orange = under water on the raw DEM, purple = on the corrected DEM. The satellite flood-frequency maps for these areas are on the Place chain page's dashed boxes.</p>}
    </div>
  );
}
