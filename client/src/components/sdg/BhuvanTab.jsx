import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { MapContainer, TileLayer, WMSTileLayer, Rectangle, Circle, CircleMarker } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import { DARK_BASEMAP_URL, DARK_BASEMAP_ATTRIBUTION } from "../ImageryOverlayLayer";
import { fetchBhuvanLayers } from "../../lib/sdgApi";
import { Banner } from "./Ui";

const TN = [[8.0, 76.2], [13.7, 80.4]];

// ISRO Bhuvan land-cover layers for Tamil Nadu, shown inside our own map. Each layer is tested by the server first; only layers that answered are offered.
export function BhuvanMap({ point, radiusKm, height = 460 }) {
  const q = useQuery({ queryKey: ["bhuvan-layers"], queryFn: () => fetchBhuvanLayers(), retry: 0, staleTime: 3600e3 });
  const [id, setId] = useState(null);
  const [opacity, setOpacity] = useState(0.75);
  const [errors, setErrors] = useState(0);
  const [legendOk, setLegendOk] = useState(true);
  if (q.isLoading) return <p className="mt-3 text-[13px] text-ink-300">Checking which Bhuvan layers answer...</p>;
  if (q.isError) return <div className="mt-3"><Banner tone="amber">{q.error.message}</Banner></div>;
  const ok = (q.data?.rows ?? []).filter((r) => r.works);
  if (!ok.length) return <div className="mt-3"><Banner tone="amber">No Tamil Nadu Bhuvan layer answered from this computer. {(q.data?.rows ?? []).map((r) => r.why).filter(Boolean)[0] ?? ""} The rest of the app is not affected.</Banner></div>;
  const L = ok.find((r) => r.id === id) ?? ok[0];
  const legend = `${q.data.wms}?service=WMS&version=1.1.1&request=GetLegendGraphic&format=image/png&layer=${encodeURIComponent(L.layer)}`;
  return (
    <div className="mt-1">
      <div className="mb-2 flex flex-wrap items-center gap-3 text-[13px] text-ink-300">
        <select value={L.id} onChange={(e) => { setId(e.target.value); setErrors(0); setLegendOk(true); }} className="rounded-lg border border-ink-700/70 bg-ink-900/60 px-2.5 py-1.5 text-[13px] text-ink-100 max-w-full">
          {ok.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}
        </select>
        <label className="flex items-center gap-1.5">Opacity<input type="range" min="0.2" max="1" step="0.05" value={opacity} onChange={(e) => setOpacity(+e.target.value)} /></label>
      </div>
      <div className="relative rounded-xl overflow-hidden border border-ink-700/70" style={{ height }}>
        <MapContainer bounds={point ? undefined : TN} center={point ? [point.lat, point.lng] : undefined} zoom={point ? 9 : undefined} style={{ height: "100%", width: "100%" }}>
          <TileLayer url={DARK_BASEMAP_URL} attribution={DARK_BASEMAP_ATTRIBUTION} />
          <WMSTileLayer key={L.id} url={q.data.wms} layers={L.layer} version="1.1.1" format="image/png" transparent opacity={opacity} attribution="Layer: ISRO Bhuvan (NRSC)" eventHandlers={{ tileerror: () => setErrors((n) => n + 1) }} />
          <Rectangle bounds={TN} pathOptions={{ color: "#5eead4", weight: 1.5, fill: false, dashArray: "6 6" }} />
          {point && <Circle center={[point.lat, point.lng]} radius={(radiusKm ?? 10) * 1000} pathOptions={{ color: "#facc15", weight: 2, fill: false }} />}
          {point && <CircleMarker center={[point.lat, point.lng]} radius={5} pathOptions={{ color: "#facc15", fillColor: "#facc15", fillOpacity: 1 }} />}
        </MapContainer>
        {legendOk && <div className="absolute bottom-2 left-2 z-[1000] max-w-[45%] max-h-[60%] overflow-auto rounded-md bg-ink-950/90 border border-ink-700/60 p-1.5"><img src={legend} alt="Bhuvan legend" onError={() => setLegendOk(false)} className="max-w-full" /></div>}
      </div>
      <div className="mt-2 space-y-1.5">
        {errors >= 3 && <Banner tone="amber">Bhuvan stopped returning tiles for this view. The service may be slow or down. The rest of the app is not affected.</Banner>}
        <p className="text-[12px] text-ink-400">{q.data.note} Each layer was tested with a map request over the Cauvery delta before being listed; the year in a layer name is Bhuvan's own label. Bhuvan's terms of use were not checked; confirm them before public release.</p>
      </div>
    </div>
  );
}

export default function BhuvanTab() {
  return <div className="mt-5"><BhuvanMap /></div>;
}
