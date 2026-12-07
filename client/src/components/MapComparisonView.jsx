import { API_BASE } from "../lib/apiBase";
import { useState, useEffect, useRef, useCallback } from "react";
import { MapContainer, TileLayer, Rectangle, GeoJSON, ImageOverlay, useMapEvents, Marker } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import L from "leaflet";
import { GripVertical } from "lucide-react";
import { TN_BOUNDS, tileBounds } from "../lib/studyRegions";
import { DARK_BASEMAP_URL, DARK_BASEMAP_ATTRIBUTION } from "./ImageryOverlayLayer";

const DEM_API = `${API_BASE}/dem`;
const PREDICT_API = `${API_BASE}/predict`;

const markerIcon = new L.DivIcon({
  className: "",
  html: '<div style="width:14px;height:14px;border-radius:50%;background:#5eead4;border:2px solid white;box-shadow:0 0 8px rgba(94,234,212,0.8);"></div>',
  iconSize: [14, 14],
  iconAnchor: [7, 7],
});

function regionName(lat) {
  if (lat >= 12.5) return "Northern Tamil Nadu (Chennai coast)";
  if (lat >= 10.9) return "Central Tamil Nadu (Cauvery plains)";
  if (lat >= 9.2) return "Southern Tamil Nadu";
  return "Deep south Tamil Nadu";
}

function FitToBounds({ bounds }) {
  const map = useMapEvents({});
  useEffect(() => {
    if (bounds) map.fitBounds(bounds, { padding: [40, 40] });
  }, [bounds, map]);
  return null;
}

function MapSyncAndClick({ onMapClick, partnerMapRef, thisMapRef }) {
  const map = useMapEvents({
    click(e) {
      onMapClick(e.latlng.lat, e.latlng.lng);
    },
    move() {
      if (partnerMapRef.current) {
        partnerMapRef.current.setView(map.getCenter(), map.getZoom(), { animate: false });
      }
    },
  });
  thisMapRef.current = map;
  return null;
}

async function fetchRealPlaceName(lat, lng) {
  try {
    const res = await fetch(
      `https://nominatim.openstreetmap.org/reverse?format=json&lat=${lat}&lon=${lng}&zoom=10`,
      { headers: { "Accept-Language": "en" } }
    );
    const data = await res.json();
    const addr = data.address || {};
    const parts = [addr.county || addr.state_district, addr.state, addr.country].filter(Boolean);
    return parts.length > 0 ? parts.join(", ") : null;
  } catch {
    return null;
  }
}

/** Draggable card - matches the app's own Live Telemetry panel style:
 * a GripVertical icon + label as the drag handle, not a plain bar. */
function DraggableResultCard({ children }) {
  const [pos, setPos] = useState({ x: 24, y: 24 });
  const dragState = useRef(null);

  const onDragStart = (e) => {
    dragState.current = { startX: e.clientX, startY: e.clientY, origX: pos.x, origY: pos.y };
    window.addEventListener("mousemove", onDragMove);
    window.addEventListener("mouseup", onDragEnd);
  };
  const onDragMove = (e) => {
    if (!dragState.current) return;
    const dx = e.clientX - dragState.current.startX;
    const dy = e.clientY - dragState.current.startY;
    setPos({ x: dragState.current.origX + dx, y: dragState.current.origY + dy });
  };
  const onDragEnd = () => {
    dragState.current = null;
    window.removeEventListener("mousemove", onDragMove);
    window.removeEventListener("mouseup", onDragEnd);
  };

  return (
    <div
      className="absolute z-[1000] bg-ink-900/95 backdrop-blur-md border border-ink-700/60 rounded-xl shadow-lg shadow-black/40 w-[360px]"
      style={{ left: pos.x, top: pos.y }}
    >
      <div
        onMouseDown={onDragStart}
        className="flex items-center gap-2 px-3 py-2 border-b border-ink-700/60 cursor-grab select-none"
      >
        <GripVertical size={14} className="text-ink-500" />
        <span className="text-[12px] font-medium text-signal-green">Point Details</span>
      </div>
      <div className="p-4">{children}</div>
    </div>
  );
}

export default function MapComparisonView({ year = 0, region = null, boundary = null, tiles = [], resetKey = 0, onCompared = () => {} }) {
  const tile = region?.tile || null;
  const [shade, setShade] = useState(true);
  const [comparison, setComparison] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [clickedPoint, setClickedPoint] = useState(null);
  const [pointResult, setPointResult] = useState(null);
  const [pointLoading, setPointLoading] = useState(false);
  const [placeName, setPlaceName] = useState(null);

  const leftMapRef = useRef(null);
  const rightMapRef = useRef(null);

  useEffect(() => {
    setClickedPoint(null);
    setPointResult(null);
    onCompared(false);
  }, [resetKey]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    setError(null);
    if (!tile) { setComparison(null); setLoading(false); return; }   // full region and focus areas need no tile image
    setLoading(true);
    fetch(`${DEM_API}/comparison/${year}?tile=${encodeURIComponent(tile)}`)
      .then((res) => {
        if (!res.ok) throw new Error(`Server returned ${res.status}`);
        return res.json();
      })
      .then((data) => {
        setComparison(data);
        setLoading(false);
      })
      .catch((err) => {
        setError(err.message);
        setLoading(false);
      });
  }, [year, tile]);

  const handleMapClick = useCallback(
    (lat, lng) => {
      setClickedPoint({ lat, lng });
      onCompared(true);
      setPointResult(null);
      setPlaceName(null);
      setPointLoading(true);

      fetch(`${PREDICT_API}/area`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ latitude: lat, longitude: lng, year }),
      })
        .then((res) => {
          if (!res.ok) throw new Error(`Server returned ${res.status}`);
          return res.json();
        })
        .then((data) => {
          setPointResult(data);
          setPointLoading(false);
        })
        .catch(() => {
          setPointResult({ error: "Could not fetch data for this point - it may be outside the study area." });
          setPointLoading(false);
        });

      fetchRealPlaceName(lat, lng).then(setPlaceName);
    },
    [year, onCompared]
  );

  if (loading) {
    return (
      <div className="flex items-center justify-center h-full text-ink-400 text-sm">
        Loading DEM comparison...
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex items-center justify-center h-full text-signal-red text-sm text-center px-8">
        Could not load comparison: {error}
      </div>
    );
  }

  const rectBounds = tile && comparison ? [[comparison.bounds.south, comparison.bounds.west], [comparison.bounds.north, comparison.bounds.east]] : (region?.bounds || TN_BOUNDS);
  const isFull = !region || region.id === "ALL";
  const regionLabel = region?.label || "Tamil Nadu";
  // Imagery: one corrected tile for a tile region, otherwise every corrected tile that touches the chosen region (the whole state by default).
  const hit = (b) => !!b && b[1][0] > rectBounds[0][0] && b[0][0] < rectBounds[1][0] && b[1][1] > rectBounds[0][1] && b[0][1] < rectBounds[1][1];
  const mosaic = [];   // outline only: no image fill over the whole state or a focus area
  const tileGrid = [];
  const haveImagery = tile ? !!comparison : mosaic.length > 0;
  const outline = (color) => boundary ? <GeoJSON key={`${resetKey}-${region?.id}-${color}`} data={boundary} style={{ color: "#facc15", weight: 2, dashArray: "6 6", fill: false, interactive: false }} interactive={false} /> : null;

  return (
    <div className="flex h-full w-full relative">
      <div className="flex-1 relative border-r border-ink-700/60">
        <div className="absolute top-3 left-3 z-[1000] bg-ink-900/90 backdrop-blur-md border border-ink-700/60 rounded-lg px-3 py-1.5 text-[12px] font-medium text-white">
          Raw (Uncorrected) CartoDEM - {regionLabel}
        </div>
        <MapContainer bounds={rectBounds}    zoomControl={false} style={{ height: "100%", width: "100%" }}>
          <TileLayer url={DARK_BASEMAP_URL} attribution={DARK_BASEMAP_ATTRIBUTION} />
          {/* Boundary outline only - real basemap stays fully visible underneath */}
          {tile && comparison && shade && <ImageOverlay url={comparison.raw_dem_url} bounds={rectBounds} opacity={0.85} />}
          {shade && mosaic.map((x) => <ImageOverlay key={`r${x.t}`} url={`${DEM_API}/image/raw_dem/${x.t}.png`} bounds={x.b} opacity={0.85} />)}
          {outline("#94a3b8")}
          {tileGrid.map((x) => <Rectangle key={x.t} bounds={x.b} interactive={false} pathOptions={{ color: "#94a3b8", weight: 0.6, opacity: 0.5, fill: false, dashArray: "3 4" }} />)}
          {!isFull && <Rectangle bounds={rectBounds} interactive={false} pathOptions={{ color: "#facc15", weight: 2, dashArray: "6 6", fill: false }} />}
          {clickedPoint && <Marker position={[clickedPoint.lat, clickedPoint.lng]} icon={markerIcon} />}
          <FitToBounds key={`${resetKey}-${region?.id}`} bounds={rectBounds} />
          <MapSyncAndClick onMapClick={handleMapClick} partnerMapRef={rightMapRef} thisMapRef={leftMapRef} />
        </MapContainer>
      </div>

      <div className="flex-1 relative">
        <div className="absolute top-3 left-3 z-[1000] bg-ink-900/90 backdrop-blur-md border border-signal-teal/40 rounded-lg px-3 py-1.5 text-[12px] font-medium text-signal-teal">
          Maths-Corrected DEM - {regionLabel}
        </div>
        <MapContainer bounds={rectBounds}   zoomControl={false} style={{ height: "100%", width: "100%" }}>
          <TileLayer url={DARK_BASEMAP_URL} attribution={DARK_BASEMAP_ATTRIBUTION} />
          {tile && comparison && shade && <ImageOverlay url={comparison.corrected_dem_url} bounds={rectBounds} opacity={0.85} />}
          {shade && mosaic.map((x) => <ImageOverlay key={`c${x.t}`} url={`${DEM_API}/image/corrected_dem/${x.t}.png`} bounds={x.b} opacity={0.85} />)}
          {outline("#5eead4")}
          {tileGrid.map((x) => <Rectangle key={x.t} bounds={x.b} interactive={false} pathOptions={{ color: "#5eead4", weight: 0.6, opacity: 0.5, fill: false, dashArray: "3 4" }} />)}
          {!isFull && <Rectangle bounds={rectBounds} interactive={false} pathOptions={{ color: "#facc15", weight: 2, dashArray: "6 6", fill: false }} />}
          {clickedPoint && <Marker position={[clickedPoint.lat, clickedPoint.lng]} icon={markerIcon} />}
          <FitToBounds key={`${resetKey}-${region?.id}`} bounds={rectBounds} />
          <MapSyncAndClick onMapClick={handleMapClick} partnerMapRef={leftMapRef} thisMapRef={rightMapRef} />
        </MapContainer>
      </div>

      {clickedPoint && (
        <DraggableResultCard>
          {pointLoading ? (
            <p className="text-[13px] text-ink-400">Fetching real values for this point...</p>
          ) : pointResult?.error ? (
            <p className="text-[13px] text-signal-amber">{pointResult.error}</p>
          ) : pointResult ? (
            <div className="space-y-3">
              <div>
                <p className="text-[11px] text-pink-400">Real Location</p>
                <p className="text-sm font-medium text-white">
                  {placeName || "Loading location..."}
                </p>
                <p className="text-[11px] text-orange-500 mt-0.5">{regionName(clickedPoint.lat)}</p>
                <p className="text-[11px] text-orange-500 font-mono mt-0.5">
                  {clickedPoint.lat.toFixed(4)}, {clickedPoint.lng.toFixed(4)}
                </p>
              </div>

              <div className="grid grid-cols-2 gap-3 pt-2 border-t border-ink-700/60">
                <div>
                  <p className="text-[11px] text-yellow-500">Raw Elevation</p>
                  <p className="text-base font-mono font-semibold text-ink-200">
                    {pointResult.raw_elevation?.toFixed(2)} m
                  </p>
                </div>
                <div>
                  <p className="text-[11px] text-yellow-500">Correction Applied</p>
                  <p className="text-base font-mono font-semibold text-signal-teal">
                    {pointResult.predicted_correction >= 0 ? "+" : ""}
                    {pointResult.predicted_correction?.toFixed(2)} m
                  </p>
                </div>
                <div>
                  <p className="text-[11px] text-yellow-500">Corrected Elevation</p>
                  <p className="text-base font-mono font-semibold text-white">
                    {pointResult.corrected_elevation?.toFixed(2)} m
                  </p>
                </div>
                <div>
                  <p className="text-[11px] text-yellow-500">Uncertainty</p>
                  <p
                    className={`text-base font-semibold ${
                      pointResult.risk_level === "Low"
                        ? "text-signal-teal"
                        : pointResult.risk_level === "Medium"
                        ? "text-signal-amber"
                        : "text-signal-red"
                    }`}
                  >
                    {pointResult.risk_level}
                  </p>
                </div>
              </div>

              {!pointResult.is_reliable && (
                <p className="text-[11px] text-signal-amber pt-2 border-t border-ink-700/60">
                  Base models disagree on this point - treat with caution.
                </p>
              )}
            </div>
          ) : null}
        </DraggableResultCard>
      )}

      {haveImagery && (
        <button type="button" onClick={() => setShade((v) => !v)} className="absolute top-3 right-3 z-[1000] bg-ink-900/90 border border-ink-700/60 rounded-lg px-3 py-1.5 text-[12px] text-ink-200 hover:text-white">
          DEM shading: {shade ? "on" : "off"}
        </button>
      )}
      {!clickedPoint && (
        <div className="absolute bottom-4 left-1/2 -translate-x-1/2 z-[1000] bg-ink-900/90 backdrop-blur-md border border-ink-700/60 rounded-lg px-4 py-2 text-[12px] text-ink-400">
          Click anywhere inside Tamil Nadu to compare the raw and corrected height at that point. Pick a region above to zoom in.
        </div>
      )}
    </div>
  );
}