// SDG API client: talks to server/sdg_routes.py (read-only), Tamil Nadu. A missing table answers with the command that builds it.
import { API_BASE } from "./apiBase";
const BASE_URL = `${API_BASE}/sdg`;

async function getJson(path, params = {}) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== null && v !== undefined).map(([k, v]) => [k, String(v)])).toString();
  const res = await fetch(`${BASE_URL}${path}${qs ? `?${qs}` : ""}`);
  if (!res.ok) {
    let detail = "";
    try { detail = (await res.json()).detail || ""; } catch (e) { /* no body */ }
    const err = new Error(detail || `SDG API error (${res.status}): ${path}`);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

export const fetchSdgMeta = () => getJson("/meta");
export const fetchSdgSummary = (p) => getJson("/summary", p);
export const fetchSdgYearly = (p) => getJson("/yearly", p);
export const fetchSdgDistricts = (p) => getJson("/districts", p);
export const fetchSdgDistrict = (name) => getJson(`/district/${encodeURIComponent(name)}`);
export const fetchSdgGeojson = () => getJson("/geojson");
export const fetchSdgMap = (p) => getJson("/map", p);
export const fetchScenario = (p) => getJson("/chain/scenario", p);
export const fetchPointCheck = (p) => getJson("/chain/point", p);
export const fetchRegionMaps = () => getJson("/chain/region");
export const fetchCropContext = (p) => getJson("/context/crops", p);
export const fetchEconomy = () => getJson("/context/economy");

// ---- number formatting: a missing value is always shown as "No data", never as 0 ----
export const NO_DATA = "No data";
export const fmtInt = (v) => (v == null || Number.isNaN(v) ? NO_DATA : Math.round(v).toLocaleString("en-IN"));
export function fmtCompact(v) {
  if (v == null || Number.isNaN(v)) return NO_DATA;
  if (v >= 1e7) return `${(v / 1e7).toFixed(2)} crore`;
  if (v >= 1e5) return `${(v / 1e5).toFixed(2)} lakh`;
  return Math.round(v).toLocaleString("en-IN");
}
// money: INR, crore (1 crore = 10^7); small amounts in lakh
export function fmtMoney(v) {
  if (v == null || Number.isNaN(v)) return NO_DATA;
  if (Math.abs(v) >= 1e7) return `₹${(v / 1e7).toLocaleString("en-IN", { maximumFractionDigits: 1 })} crore`;
  if (Math.abs(v) >= 1e5) return `₹${(v / 1e5).toLocaleString("en-IN", { maximumFractionDigits: 1 })} lakh`;
  return `₹${Math.round(v).toLocaleString("en-IN")}`;
}
export function fmtRange(a, b, f) {
  if (a == null && b == null) return NO_DATA;
  if (a == null || b == null) return f(a ?? b);
  if (a === b) return f(a);
  return `${f(a)} to ${f(b)}`;
}
export const fmtPct = (v, d = 1) => (v == null || Number.isNaN(v) ? NO_DATA : `${Number(v).toFixed(d)}%`);
export const fmtDec = (v, d = 2) => (v == null || Number.isNaN(v) ? NO_DATA : Number(v).toLocaleString("en-IN", { maximumFractionDigits: d }));

// the terrain what-if tables (raw vs corrected DEM against the laser height): /api/sdg/terrain/summary
export const fetchTerrainSummary = async () => {
  const res = await fetch(`${BASE_URL}/terrain/summary`);
  if (!res.ok) { let d = ""; try { d = (await res.json()).detail || ""; } catch (e) { /* no body */ } throw new Error(d || `SDG terrain API error (${res.status})`); }
  return res.json();
};
export const fetchRegionTerrain = (p) => getJson("/chain/region/terrain", p);

const FBASE = `${API_BASE}/sdg/forecast`;
async function getForecast(path, params = {}) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v != null).map(([k, v]) => [k, String(v)])).toString();
  const res = await fetch(`${FBASE}${path}${qs ? `?${qs}` : ""}`);
  if (!res.ok) {
    let detail = "";
    try { detail = (await res.json()).detail || ""; } catch (e) { /* no body */ }
    throw new Error(detail || `Forecast API error (${res.status}): ${path}`);
  }
  return res.json();
}
export const fetchOutlook = (p) => getForecast("/outlook", p);
export const fetchRainModel = (p) => getForecast("/rain", p);
export const fetchPlaceForecast = (p) => getForecast("/place", p);

export const fetchScene = (p) => getJson("/chain/scene", p);
export const fetchScene3d = (p) => getJson("/chain/scene3d", p);
export const fetchBhuvanLayers = (p) => getJson("/bhuvan/layers", p);
export const fetchCurve = (p) => getJson("/chain/curve", p);
