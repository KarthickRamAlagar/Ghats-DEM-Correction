import { useQuery } from "@tanstack/react-query";
import { useState, useEffect } from "react";
import { MapContainer, TileLayer, Circle, Marker, Rectangle, ImageOverlay, useMapEvents } from "react-leaflet";
import L from "leaflet";
import { Crosshair } from "lucide-react";
import "leaflet/dist/leaflet.css";
import { DARK_BASEMAP_URL, DARK_BASEMAP_ATTRIBUTION } from "../ImageryOverlayLayer";
import { fetchRegionMaps } from "../../lib/sdgApi";

const pin = L.divIcon({ className: "", html: '<div style="width:14px;height:14px;border-radius:50%;background:#facc15;border:2px solid #fff"></div>', iconSize: [14, 14], iconAnchor: [7, 7] });
function Picker({ onPick }) { useMapEvents({ click: (e) => onPick({ lat: +e.latlng.lat.toFixed(4), lng: +e.latlng.lng.toFixed(4) }) }); return null; }
function Fly({ pt, nonce }) { const m = useMapEvents({}); useEffect(() => { if (nonce) m.flyTo([pt.lat, pt.lng], Math.max(m.getZoom(), 9)); }, [nonce]); return null; } // eslint-disable-line react-hooks/exhaustive-deps

export const LEGEND = [["#3b5bdb", "Flooded in both DEM scenarios"], ["#a855f7", "Flooded only with the corrected DEM"], ["#f59e0b", "Flooded only with the raw DEM"]];

// Place picker: lat/lon boxes + "Go to place", radius buttons, dashed boxes where flood data exists, 3-colour what-if overlay.
export default function PlaceMap({ pt, setPt, radius, setRadius, rise, setRise, overlay, locked, mode = "level", setMode, height = 380, fixedPlace }) {
  const placeLocked = locked || fixedPlace;
  const [draft, setDraft] = useState({ lat: String(pt.lat), lng: String(pt.lng) });
  const [nonce, setNonce] = useState(0);
  useEffect(() => setDraft({ lat: String(pt.lat), lng: String(pt.lng) }), [pt.lat, pt.lng]);
  const areas = useQuery({ queryKey: ["sdg-region-maps"], queryFn: fetchRegionMaps, retry: 0 });
  const go = () => { const la = parseFloat(draft.lat), lo = parseFloat(draft.lng); if (Number.isFinite(la) && Number.isFinite(lo)) { setPt({ lat: la, lng: lo }); setNonce((n) => n + 1); } };
  const inp = "mt-1 w-28 rounded-lg border border-ink-700 bg-ink-900 px-2 py-1.5 text-[13px] text-white disabled:opacity-50";
  return (
    <div>
      <div className="flex flex-wrap items-end gap-x-5 gap-y-3">
        <div className="text-[13px] text-ink-200">Circle around the place
          <div className="mt-1 inline-flex rounded-lg border border-ink-700 p-0.5">{[5, 10, 20].map((r) => <button key={r} type="button" disabled={locked} onClick={() => setRadius(r)} className={`px-3 py-1 rounded-md text-[13px] ${radius === r ? "bg-signal-teal/20 text-white" : "text-ink-300"}`}>{r} km</button>)}</div></div>
        {setMode && (
          <div className="text-[13px] text-ink-200">What-if
            <div className="mt-1 inline-flex rounded-lg border border-ink-700 p-0.5">{[["level", "Water level (above sea)"], ["river", "River rises"]].map(([v, l]) => <button key={v} type="button" disabled={locked} onClick={() => setMode(v)} className={`px-3 py-1 rounded-md text-[13px] ${mode === v ? "bg-signal-teal/20 text-white" : "text-ink-300"}`}>{l}</button>)}</div></div>
        )}
        <label className="text-[13px] text-ink-200">{mode === "river" ? "River rises by" : "Water rise above sea level"}: <b className="text-white">{rise} m</b>
          <input type="range" min="0.5" max="10" step="0.5" value={rise} disabled={locked} onChange={(e) => setRise(+e.target.value)} className="block w-48 mt-2" /></label>
      </div>
      <div className="mt-3 flex flex-wrap items-end gap-3">
        <label className="text-[12.5px] text-ink-300">Latitude (N)<input className={inp} value={draft.lat} disabled={placeLocked} onChange={(e) => setDraft({ ...draft, lat: e.target.value })} onKeyDown={(e) => e.key === "Enter" && go()} /></label>
        <label className="text-[12.5px] text-ink-300">Longitude (E)<input className={inp} value={draft.lng} disabled={placeLocked} onChange={(e) => setDraft({ ...draft, lng: e.target.value })} onKeyDown={(e) => e.key === "Enter" && go()} /></label>
        <button type="button" disabled={placeLocked} onClick={go} className="inline-flex items-center gap-1.5 rounded-lg border border-signal-teal/60 bg-signal-teal/10 px-3 py-1.5 text-[13px] text-white disabled:opacity-50"><Crosshair size={14} />Go to place</button>
        <span className="text-[12.5px] text-ink-400 pb-1.5">Place: {pt.lat.toFixed(4)} N, {pt.lng.toFixed(4)} E (Tamil Nadu)</span>
      </div>
      <div className="mt-3 rounded-xl overflow-hidden border border-ink-700/60 isolate relative" style={{ height }}>
        <MapContainer center={[pt.lat, pt.lng]} zoom={9} minZoom={6} attributionControl style={{ width: "100%", height: "100%", background: "#08090b" }}>
          <TileLayer url={DARK_BASEMAP_URL} attribution={DARK_BASEMAP_ATTRIBUTION} />
          {!placeLocked && <Picker onPick={setPt} />}
          <Fly pt={pt} nonce={nonce} />
          {(areas.data?.areas ?? []).filter((a) => a.bbox).map((a) => <Rectangle key={a.id} bounds={[[a.bbox[1], a.bbox[0]], [a.bbox[3], a.bbox[2]]]} pathOptions={{ color: "#2dd4bf", weight: 1.5, dashArray: "6 6", fill: false }} />)}
          {overlay?.image && overlay?.bbox && <ImageOverlay url={overlay.image} bounds={[[overlay.bbox[1], overlay.bbox[0]], [overlay.bbox[3], overlay.bbox[2]]]} />}
          <Marker position={[pt.lat, pt.lng]} icon={pin} />
          <Circle center={[pt.lat, pt.lng]} radius={radius * 1000} pathOptions={{ color: "#facc15", weight: 2, fillOpacity: 0.04 }} />
        </MapContainer>
        <div className="absolute left-3 bottom-3 z-[500] rounded-lg bg-black/70 px-3 py-2 space-y-1 pointer-events-none">
          {LEGEND.map(([c, t]) => <div key={t} className="flex items-center gap-2 text-[11.5px] text-ink-100"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: c }} />{t}</div>)}
          <div className="text-[11px] text-ink-400">Dashed box: area where observed flood data exists. Click the map to move the place.</div>
        </div>
      </div>
    </div>
  );
}
