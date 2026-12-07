import { useMemo } from "react";
import { MapContainer, TileLayer, GeoJSON } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import { DARK_BASEMAP_URL, DARK_BASEMAP_ATTRIBUTION } from "../ImageryOverlayLayer";

// Colour ramp: dark to bright amber as the value rises. A district with no value is drawn grey, never as zero.
function ramp(t) {
  const h = 200 - 160 * t;           // blue-teal -> amber
  return `hsl(${h}, 70%, ${28 + 30 * t}%)`;
}

export default function DistrictMap({ geojson, rows, metric, selectedId, onSelect, fmt, label }) {
  const byId = useMemo(() => Object.fromEntries((rows || []).map((r) => [r.key, r])), [rows]);
  const max = useMemo(() => Math.max(1e-9, ...(rows || []).map((r) => (Number.isFinite(r[metric]) ? r[metric] : 0))), [rows, metric]);
  const style = (f) => {
    const r = byId[f.properties.key], v = r?.[metric];
    const sel = f.properties.key === selectedId;
    return { color: sel ? "#ffffff" : "#0b0d11", weight: sel ? 2.2 : 0.8, fillColor: Number.isFinite(v) ? ramp(Math.min(1, v / max)) : "#3a3f4a", fillOpacity: 0.85 };
  };
  const onEach = (f, layer) => {
    const r = byId[f.properties.key], v = r?.[metric];
    layer.bindTooltip(`<b>${f.properties.name}</b><br/>${label}: ${Number.isFinite(v) ? fmt(v) : "No data"}`, { sticky: true });
    layer.on("click", () => onSelect(f.properties.key));
  };
  return (
    <div className="relative h-[460px] rounded-xl overflow-hidden border border-ink-700/60 isolate">
      <MapContainer center={[10.9, 78.3]} zoom={7} minZoom={6} zoomControl attributionControl={false} style={{ width: "100%", height: "100%", background: "#08090b" }}>
        <TileLayer url={DARK_BASEMAP_URL} attribution={DARK_BASEMAP_ATTRIBUTION} />
        {geojson && <GeoJSON key={`${metric}-${selectedId}-${rows?.length}-${max}`} data={geojson} style={style} onEachFeature={onEach} />}
      </MapContainer>
      <div className="absolute bottom-3 left-3 z-[500] rounded-lg bg-ink-900/90 border border-ink-700/70 px-3 py-2 text-[11.5px] text-ink-200">
        <div className="flex items-center gap-2"><span>0</span><span className="h-2 w-28 rounded" style={{ background: `linear-gradient(90deg, ${ramp(0)}, ${ramp(0.5)}, ${ramp(1)})` }} /><span>{fmt(max)}</span></div>
        <div className="mt-1 text-ink-400">{label} · grey = no data</div>
      </div>
    </div>
  );
}
