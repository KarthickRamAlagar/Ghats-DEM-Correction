import { useEffect, useMemo, useRef, useState } from "react";
import { MapContainer, TileLayer, Rectangle, GeoJSON, Polyline, CircleMarker, Tooltip, useMap, useMapEvents } from "react-leaflet";
import { Radar, Grid3x3, Square, Home, Maximize, Compass, Map as MapIcon, Dot, Box } from "lucide-react";
import "leaflet/dist/leaflet.css";
import LayerStackPanel from "../components/spatial/LayerStackPanel";
import SpatialInspector from "../components/spatial/SpatialInspector";
import { buildGraticuleGeoJSON, AOI_PRESETS, boundsCenter } from "../lib/spatialMock";
import { fetchElevation } from "../lib/elevation";
import { fetchNearest, fetchTamilNadu } from "../lib/regionApi";
import { DARK_BASEMAP_URL, DARK_BASEMAP_ATTRIBUTION } from "../components/ImageryOverlayLayer";

const BANDS = [["Blue", "#60a5fa"], ["Green", "#4ade80"], ["Red", "#f2545b"], ["NIR", "#d9c48a"]];

function ClickSampler({ onSample }) {
  useMapEvents({ click(e) { onSample(e.latlng.lat, e.latlng.lng); } });
  return null;
}

// Fits the map to the chosen area whenever it changes, and on "Reset view".
function FitTo({ bounds, nonce }) {
  const map = useMap();
  useEffect(() => { map.fitBounds(bounds, { padding: [24, 24] }); }, [bounds, nonce, map]);
  return null;
}

// One colour per count band: the busiest cells are the brightest.
function cellColor(c, max) {
  const t = Math.min(1, Math.log10(1 + c) / Math.log10(1 + max));
  return `hsl(${95 - 55 * t}, 75%, ${30 + 30 * t}%)`;
}

export default function SpatialExplorerPage({ satellites }) {
  const graticule = useMemo(() => buildGraticuleGeoJSON(1), []);
  const [aoiIndex, setAoiIndex] = useState(0);
  const aoi = AOI_PRESETS[aoiIndex];
  const [sample, setSample] = useState(null);
  const [inspectorCollapsed, setInspectorCollapsed] = useState(false);
  const [tn, setTn] = useState(null);
  const [tnError, setTnError] = useState("");
  const [nonce, setNonce] = useState(0);
  const mapContainerRef = useRef(null);

  useEffect(() => { fetchTamilNadu().then(setTn).catch((e) => setTnError(e.message)); }, []);

  const [layers, setLayers] = useState(() => [
    { id: "boundary", name: "Tamil Nadu boundary", subtitle: "Study region (state polygon)", meta: "config/boundaries/tamil_nadu.geojson", icon: MapIcon, color: "#4ade80", visible: true, hasOpacity: false, opacity: 1 },
    { id: "points", name: "ICESat-2 reference points", subtitle: "Where the laser heights are (golden dataset, 0.1° cells)", meta: "Real counts, brighter = more points", icon: Dot, color: "#a3e635", visible: true, hasOpacity: true, opacity: 0.75 },
    { id: "hazard", name: "Flood focus boxes", subtitle: "Where observed-flood frequency is built", meta: "config/external.yaml: gfm.focus_boxes", icon: Box, color: "#60a5fa", visible: true, hasOpacity: true, opacity: 0.15 },
    { id: "satellite-tracks", name: "Live Satellite Tracks", subtitle: "Real SGP4-propagated positions", meta: "Source: CelesTrak TLE · same feed as Dashboard", icon: Radar, color: "#5eead4", visible: false, hasOpacity: true, opacity: 0.9 },
    { id: "aoi", name: aoi.name, subtitle: aoi.label, meta: "Area of interest", icon: Square, color: "#e5b567", visible: false, hasOpacity: true, opacity: 0.1 },
    { id: "graticule", name: "Coordinate Grid", subtitle: "1° lat/lon reference lines", meta: null, icon: Grid3x3, color: "#6b7688", visible: false, hasOpacity: false, opacity: 1 },
  ]);
  const toggleLayer = (id) => setLayers((p) => p.map((l) => (l.id === id ? { ...l, visible: !l.visible } : l)));
  const setOpacity = (id, opacity) => setLayers((p) => p.map((l) => (l.id === id ? { ...l, opacity } : l)));
  const cycleAoi = () => {
    const next = (aoiIndex + 1) % AOI_PRESETS.length;
    setAoiIndex(next);
    setLayers((p) => p.map((l) => (l.id === "aoi" ? { ...l, name: AOI_PRESETS[next].name, subtitle: AOI_PRESETS[next].label, visible: next !== 0 } : l)));
  };
  const layerOn = (id) => layers.find((l) => l.id === id)?.visible;
  const layerOpacity = (id) => layers.find((l) => l.id === id)?.opacity ?? 1;

  const handleSample = (lat, lon) => {
    const t0 = performance.now();
    setSample({ lat, lon, bands: null, nearest: null, elevationM: null, elevationStatus: "loading", processingTimeMs: null });
    setInspectorCollapsed(false);
    const same = (prev) => prev && prev.lat === lat && prev.lon === lon;
    fetchNearest(lat, lon)
      .then((n) => setSample((p) => (same(p) ? { ...p, nearest: n, bands: BANDS.map(([name, color]) => ({ name, color, value: n.bands?.[name] == null ? 0 : Math.round(n.bands[name] * 1000) / 10 })) } : p)))
      .catch((e) => setSample((p) => (same(p) ? { ...p, nearestError: e.message } : p)));
    fetchElevation(lat, lon)
      .then((m) => setSample((p) => (same(p) ? { ...p, elevationM: m, elevationStatus: "ok", processingTimeMs: Math.round(performance.now() - t0) } : p)))
      .catch(() => setSample((p) => (same(p) ? { ...p, elevationStatus: "error", processingTimeMs: Math.round(performance.now() - t0) } : p)));
  };

  const center = boundsCenter(aoi.bounds);
  const cells = tn?.reference_points?.cells || [];
  const maxCount = useMemo(() => cells.reduce((m, c) => Math.max(m, c[2]), 1), [cells]);
  const half = (tn?.reference_points?.step_deg || 0.1) / 2;

  return (
    <div className="flex flex-col h-full w-full min-w-0">
      <div className="flex flex-wrap items-center gap-2 px-5 h-auto min-h-[56px] py-2 border-b border-ink-700/60 shrink-0">
        <div className="flex items-center gap-2 text-[11px] font-mono tracking-[0.15em] text-ink-400 uppercase shrink-0">
          <Compass size={14} className="text-signal-teal" /> GEOINT / Spatial Explorer
        </div>
        <span className="inline-flex items-center gap-1.5 bg-ink-900 border border-ink-700 rounded-lg px-2.5 py-1.5 text-[11px] text-ink-200">
          AOI: {aoi.name} · {aoi.bounds[0][0].toFixed(1)}–{aoi.bounds[1][0].toFixed(1)}°N, {aoi.bounds[0][1].toFixed(1)}–{aoi.bounds[1][1].toFixed(1)}°E
        </span>
        <span className="inline-flex items-center gap-1.5 bg-ink-900 border border-ink-700 rounded-lg px-2.5 py-1.5 text-[11px] text-ink-400 font-mono">EPSG:4326</span>
        {tn?.reference_points && <span className="hidden md:inline-flex items-center gap-1.5 bg-ink-900 border border-ink-700 rounded-lg px-2.5 py-1.5 text-[11px] text-ink-400 font-mono">{tn.reference_points.n_points.toLocaleString()} reference points</span>}
        {tnError && <span className="inline-flex items-center rounded-lg px-2.5 py-1.5 text-[11px] text-amber-200 bg-amber-500/10 border border-amber-500/30">Server layers unavailable: {tnError}</span>}
      </div>

      <div className="flex flex-1 min-h-0">
        <div className="hidden md:block w-72 shrink-0 border-r border-ink-700/60 px-3 py-3">
          <LayerStackPanel layers={layers} onToggle={toggleLayer} onOpacity={setOpacity} onNewAoi={cycleAoi} />
        </div>

        <div ref={mapContainerRef} className="relative flex-1 min-w-0 isolate">
          <MapContainer center={center} zoom={7} minZoom={5} zoomControl={false} attributionControl={false} style={{ width: "100%", height: "100%", background: "#08090b" }}>
            <TileLayer url={DARK_BASEMAP_URL} attribution={DARK_BASEMAP_ATTRIBUTION} />
            <FitTo bounds={aoi.bounds} nonce={nonce} />
            <ClickSampler onSample={handleSample} />

            {layerOn("graticule") && <GeoJSON key="graticule" data={graticule} style={{ color: "#6b7688", weight: 0.6, opacity: 0.5, dashArray: "1 4" }} />}

            {layerOn("points") && cells.map((c, i) => (
              <Rectangle key={`p${i}`} bounds={[[c[0] - half, c[1] - half], [c[0] + half, c[1] + half]]} interactive={false}
                pathOptions={{ stroke: false, fillColor: cellColor(c[2], maxCount), fillOpacity: layerOpacity("points") }} />
            ))}

            {layerOn("hazard") && Object.entries(tn?.focus_boxes || {}).map(([name, b]) => (
              <Rectangle key={name} bounds={[[b[1], b[0]], [b[3], b[2]]]} pathOptions={{ color: "#60a5fa", weight: 1.2, fillColor: "#60a5fa", fillOpacity: layerOpacity("hazard") }}>
                <Tooltip sticky>{name.replace(/_/g, " ")}</Tooltip>
              </Rectangle>
            ))}

            {layerOn("boundary") && tn?.boundary && <GeoJSON key="tn" data={tn.boundary} style={{ color: "#4ade80", weight: 2, fillOpacity: 0 }} interactive={false} />}

            {layerOn("aoi") && (
              <Rectangle bounds={aoi.bounds} pathOptions={{ color: "#e5b567", weight: 2, fillColor: "#e5b567", fillOpacity: layerOpacity("aoi") }}>
                <Tooltip sticky>{aoi.name} — {aoi.label}</Tooltip>
              </Rectangle>
            )}

            {layerOn("satellite-tracks") && (satellites ?? []).map((sat) =>
              sat.track.map((seg, i) => (
                <Polyline key={`${sat.id}-${i}`} positions={seg.map(([lon, lat]) => [lat, lon])} pathOptions={{ color: sat.color, weight: 1, opacity: layerOpacity("satellite-tracks") * 0.55, dashArray: "2 6" }} />
              )))}
            {layerOn("satellite-tracks") && (satellites ?? []).filter((s) => s.position).map((sat) => (
              <CircleMarker key={sat.id} center={[sat.position.lat, sat.position.lon]} radius={4} pathOptions={{ color: sat.color, weight: 1.5, fillColor: "#0c0e12", fillOpacity: 1, opacity: layerOpacity("satellite-tracks") }}>
                <Tooltip direction="top" offset={[0, -4]}>{sat.short} · {sat.position.altKm.toFixed(0)} km</Tooltip>
              </CircleMarker>
            ))}
            {sample && <CircleMarker center={[sample.lat, sample.lon]} radius={5} pathOptions={{ color: "#5eead4", weight: 2, fillColor: "#5eead4", fillOpacity: 0.4 }} />}
          </MapContainer>

          <div className="absolute top-4 right-4 z-[900] flex flex-col gap-1.5">
            <button title="Reset view" onClick={() => setNonce((n) => n + 1)} className="w-8 h-8 flex items-center justify-center bg-ink-900/90 border border-ink-700/70 rounded-lg text-ink-300 hover:text-white shadow-panel"><Home size={14} /></button>
            <button title="Fullscreen" onClick={() => mapContainerRef.current?.requestFullscreen?.()} className="w-8 h-8 flex items-center justify-center bg-ink-900/90 border border-ink-700/70 rounded-lg text-ink-300 hover:text-white shadow-panel"><Maximize size={14} /></button>
          </div>

          <SpatialInspector sample={sample} collapsed={inspectorCollapsed} onToggleCollapse={() => setInspectorCollapsed((c) => !c)} containerRef={mapContainerRef} />
        </div>
      </div>
    </div>
  );
}
