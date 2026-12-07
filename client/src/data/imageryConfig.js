// Which near-real-time imagery layer (if any) applies to each satellite.
// This is deliberately conservative: a satellite only gets an entry here if
// there's a real, verifiable public layer for it. Guessing a layer ID that
// doesn't exist just produces a silent blank tile grid, which is worse than
// an honest "no imagery source" state.
//
// Layer names are read from env vars (with a best-guess fallback) because we
// genuinely can't know what you named the layers in your own Sentinel Hub
// configuration — if tiles come back blank, this is the first thing to
// check. Fastest way to check: use the "View available layers" link that
// appears in the Imagery banner (or build the URL yourself with
// sentinelHubCapabilitiesUrl() from src/lib/imagery.js) — it lists every
// layer name that actually exists on your instance.
const s2Layer = import.meta.env.VITE_SENTINELHUB_S2_LAYER || "TRUE-COLOR-S2L2A";
const s1Layer = import.meta.env.VITE_SENTINELHUB_S1_LAYER || "SENTINEL1-SAR-BACKSCATTER";

export const imageryConfig = {
  TERRA: {
    type: "gibs",
    layer: "MODIS_Terra_CorrectedReflectance_TrueColor",
    matrixLevel: 9,
    label: "MODIS Terra — true color (GIBS, ~daily)",
  },
  "SENTINEL-2A": {
    type: "sentinelhub-wms",
    layer: s2Layer,
    label: `Sentinel-2 L2A — true color (layer: ${s2Layer})`,
  },
  "SENTINEL-1A": {
    // Sentinel-1 is radar (SAR), not optical — there's no single global
    // "true color" layer for it, and it's very common for a Sentinel-2
    // instance to have NO Sentinel-1 layer at all (they're usually separate
    // "Configuration Utility" instances built from different templates). If
    // this stays blank, you likely need a second instance created from the
    // Sentinel-1 template — set VITE_SENTINELHUB_S1_INSTANCE_ID to that
    // one's ID (see ImageryMap.jsx), separate from your main instance ID.
    type: "sentinelhub-wms",
    layer: s1Layer,
    label: `Sentinel-1 — SAR backscatter (layer: ${s1Layer})`,
  },
  // NOAA-19 (AVHRR) and Landsat-8 don't have a near-real-time GIBS/Sentinel
  // Hub layer we can point to with confidence — NOAA-19 isn't a GIBS source
  // (GIBS is MODIS/VIIRS-based), and Landsat's ~16-day revisit doesn't suit
  // a "current imagery" overlay the way daily MODIS/Sentinel-2 passes do.
  // ISS has no Earth-imaging instrument at all. Leaving these unset renders
  // an honest "no imagery source" state instead of a guessed, likely-wrong
  // layer ID.
};

