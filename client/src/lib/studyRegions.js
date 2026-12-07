// Regions the Elevation Correction map can show. "ALL" is the full Tamil Nadu study region and is the default.
export const TN_BOUNDS = [[8.0, 76.2], [13.6, 80.4]];

const PRETTY = (k) => k.replace(/[_-]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

export function tileBounds(name) {
  const m = /^([NS])(\d+)([EW])(\d+)$/.exec(name || "");
  if (!m) return null;
  const lat = (m[1] === "N" ? 1 : -1) * Number(m[2]);
  const lon = (m[3] === "E" ? 1 : -1) * Number(m[4]);
  return [[lat, lon], [lat + 1, lon + 1]];
}

// focusBoxes: {name: [west, south, east, north]} from config/external.yaml (flood focus areas, mostly coastal). tiles: ["N10E078", ...]
export function buildRegions({ bbox, focusBoxes, tiles }) {
  const all = { id: "ALL", group: "Study region", label: "Full study region: Tamil Nadu", bounds: bbox ? [[bbox.south, bbox.west], [bbox.north, bbox.east]] : TN_BOUNDS, tile: null };
  const coastal = Object.entries(focusBoxes || {}).filter(([, v]) => Array.isArray(v) && v.length === 4).map(([k, [w, s, e, n]]) => ({ id: `box:${k}`, group: "Coastal and flood focus areas", label: PRETTY(k), bounds: [[s, w], [n, e]], tile: null }));
  const fallback = coastal.length ? [] : [
    { id: "preset:north", group: "Coastal and flood focus areas", label: "Chennai coast and Palar basin", bounds: [[12.4, 79.4], [13.6, 80.4]], tile: null },
    { id: "preset:delta", group: "Coastal and flood focus areas", label: "Cauvery delta coast", bounds: [[10.2, 78.8], [11.4, 79.9]], tile: null },
    { id: "preset:south", group: "Coastal and flood focus areas", label: "Deep south and Kanyakumari", bounds: [[8.0, 77.0], [9.4, 78.4]], tile: null },
  ];
  const hills = [{ id: "preset:ghats", group: "Hills", label: "Western Ghats: Nilgiris, Anamalai, Palani", bounds: [[10.0, 76.4], [11.9, 77.6]], tile: null }];
  const t = (tiles || []).map((n) => ({ id: `tile:${n}`, group: "Corrected 1-degree tiles", label: `Tile ${n}`, bounds: tileBounds(n), tile: n })).filter((r) => r.bounds);
  return [all, ...coastal, ...fallback, ...hills, ...t];
}
