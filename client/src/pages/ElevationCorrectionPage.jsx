import { API_BASE as API_BASE_ROOT } from "../lib/apiBase";
import { useState, useEffect } from "react";
import MapComparisonView from "../components/MapComparisonView";
import ErrorPointsDashboard from "../components/ErrorPointsDashboard";
import { fetchTamilNadu } from "../lib/regionApi";
import { buildRegions } from "../lib/studyRegions";

const API_BASE = `${API_BASE_ROOT}/dem`;

// The Maths build corrects one feature stack per 1-degree tile, not one raster per year. The map view needs a corrected tile
// (scripts/apply_correction_tile.py); the dashboard view reads the out-of-fold predictions of the evaluation run and works without one.
export default function ElevationCorrectionPage() {
  const [tiles, setTiles] = useState([]);
  const [regionId, setRegionId] = useState("ALL");
  const [tn, setTn] = useState(null);
  const [compared, setCompared] = useState(false);   // a point comparison has been made on the map
  const [resetKey, setResetKey] = useState(0);
  const [viewMode, setViewMode] = useState("map");
  const [loading, setLoading] = useState(true);
  const [dashboardData, setDashboardData] = useState(undefined);

  useEffect(() => {
    fetch(`${API_BASE}/available-tiles`)
      .then((r) => r.json())
      .then((d) => {
        setTiles(d.tiles || []);
        setLoading(false);
      })
      .catch(() => setLoading(false));
    fetchTamilNadu().then(setTn).catch(() => setTn(null));
  }, []);

  const regions = buildRegions({ bbox: tn?.bbox, focusBoxes: tn?.focus_boxes, tiles });
  const region = regions.find((r) => r.id === regionId) || regions[0];
  const groups = [...new Set(regions.map((r) => r.group))];
  const goFull = () => { setDashboardData(undefined); setRegionId("ALL"); setCompared(false); setResetKey((k) => k + 1); };
  const pick = (id) => { setDashboardData(undefined); setRegionId(id); setCompared(false); setResetKey((k) => k + 1); };

  const tabCls = (on) => `px-3 py-1 rounded-md text-[12px] font-medium transition-colors ${on ? "bg-ink-700 text-white" : "text-ink-400"}`;
  return (
    <div className="flex flex-col h-full w-full min-w-0">
      <div className="px-6 pt-6 pb-4 shrink-0">
        <p className="text-[11px] font-mono tracking-[0.15em] uppercase text-ink-400">GEOINT / Elevation Error Correction</p>
        <div className="flex flex-wrap items-center justify-between gap-3 mt-1">
          <div>
            <h1 className="font-display text-xl font-semibold text-white">View Elevation Error Correction · Tamil Nadu</h1>
            <p className="mt-1 text-sm text-ink-400">Compare the original CartoDEM against the Maths-corrected elevation, validated against real ICESat-2 ground truth.</p>
          </div>
          <div className="flex items-center gap-2">
            <div className="flex items-center bg-ink-800 border border-ink-700 rounded-lg p-0.5 mr-2">
              <button onClick={() => setViewMode("map")} className={tabCls(viewMode === "map")}>Map View</button>
              <button onClick={() => setViewMode("dashboard")} className={tabCls(viewMode === "dashboard")}>Dashboard View</button>
            </div>
            <button type="button" onClick={goFull} disabled={region.id === "ALL" && !compared} title="Back to the whole Tamil Nadu study region and clear the point comparison"
              className={`px-3 py-1.5 rounded-lg border text-[12px] font-medium transition-colors ${region.id === "ALL" && !compared ? "border-ink-700 text-ink-500 opacity-50" : "border-signal-teal/50 bg-signal-teal/10 text-signal-teal hover:bg-signal-teal/20"}`}>
              Full study region
            </button>
            <span className="text-[12px] text-ink-400 ml-1">Region:</span>
            <select value={region.id} onChange={(e) => pick(e.target.value)} aria-label="Study region" className="bg-ink-800 border border-ink-700 rounded-lg px-3 py-1.5 text-[13px] text-white max-w-[260px]">
              {groups.map((g) => (
                <optgroup key={g} label={g}>
                  {regions.filter((r) => r.group === g).map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
                </optgroup>
              ))}
            </select>
          </div>
        </div>
      </div>
      <div className="flex-1 min-h-0">
        {loading ? (
          <div className="flex items-center justify-center h-full text-ink-400 text-sm">Checking corrected tiles...</div>
        ) : viewMode === "map" ? (
          <MapComparisonView year={0} region={region} boundary={tn?.boundary} tiles={tiles} resetKey={resetKey} onCompared={setCompared} />
        ) : (
          <div className="h-full flex flex-col min-h-0">
            {tiles.length === 0 && (
              <p className="mx-6 mb-3 rounded-lg border border-amber-500/30 bg-amber-500/10 px-4 py-2.5 text-[13px] text-amber-200">
                No corrected map tile yet. The map view appears after <span className="font-mono">uv run python scripts/apply_correction_tile.py --tile N10E078 --stride 3</span>. The dashboard below needs only the evaluation run.
              </p>
            )}
            <div className="flex-1 min-h-0">
              <ErrorPointsDashboard key={region.id} year={0} cachedData={dashboardData} onDataLoaded={setDashboardData} region={region} />
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
