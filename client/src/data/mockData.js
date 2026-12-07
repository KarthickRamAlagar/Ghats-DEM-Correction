// Nav rail config. The old fictitious "shipment" content (WDH/JFK route,
// delivery, payment, product specs) has been removed — the mission panel
// (SatellitePanel.jsx) now shows real, live per-satellite data sourced from
// src/data/satelliteCatalog.js and propagated in src/lib/orbitEngine.js.
export const navItems = [
  { id: "dashboard", label: "Dashboard" },
  { id: "datasets", label: "Datasets" },
  { id: "spatial", label: "Spatial Exp." },
  { id: "eda", label: "EDA" },
  { id: "ask", label: "Ask Your Data" },
  { id: "elevation-correction", label: "Elevation Correction" },
  { id: "new-inputs", label: "New Inputs" },
  { id: "evaluation", label: "Evaluation" }, { id: "sdg", label: "SDG Impact" },
  // mockData.js
{ id: "settings", label: "Settings" }
];
