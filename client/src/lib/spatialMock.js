// Genuine geographic meridians/parallels (not decorative) — every 20°, so
// the "Coordinate Grid" layer is real, correct geometry, just a simple one.
export function buildGraticuleGeoJSON(stepDeg = 20) {
  const features = [];
  for (let lon = -180; lon <= 180; lon += stepDeg) {
    const coords = [];
    for (let lat = -85; lat <= 85; lat += 5) coords.push([lon, lat]);
    features.push({ type: "Feature", geometry: { type: "LineString", coordinates: coords }, properties: {} });
  }
  for (let lat = -80; lat <= 80; lat += stepDeg) {
    const coords = [];
    for (let lon = -180; lon <= 180; lon += 5) coords.push([lon, lat]);
    features.push({ type: "Feature", geometry: { type: "LineString", coordinates: coords }, properties: {} });
  }
  return { type: "FeatureCollection", features };
}

// Areas of interest to jump between with "New AOI". The first one is the whole study region: Tamil Nadu.
export const AOI_PRESETS = [
  { id: "tn-all", name: "Tamil Nadu", label: "Whole state, both Ghats sides, the plain and the coast", bounds: [[8.0, 76.2], [13.6, 80.4]] },
  { id: "tn-north", name: "North coast", label: "Chennai coast and Palar basin", bounds: [[12.4, 79.4], [13.6, 80.4]] },
  { id: "tn-west", name: "Western Ghats", label: "Nilgiris, Anamalai and Palani hills", bounds: [[10.0, 76.4], [11.9, 77.6]] },
  { id: "tn-delta", name: "Cauvery delta", label: "Delta districts, eastern Tamil Nadu", bounds: [[10.2, 78.8], [11.4, 79.9]] },
  { id: "tn-south", name: "Deep south", label: "Tamirabarani basin to Kanyakumari", bounds: [[8.0, 77.0], [9.4, 78.4]] },
];

export function boundsCenter(bounds) {
  const [[s, w], [n, e]] = bounds;
  return [(s + n) / 2, (w + e) / 2];
}
