// Real satellites this dashboard tracks. `name` is matched against
// CelesTrak's GP data feed (https://celestrak.org/NORAD/elements/gp.php?NAME=...)
// to get a live TLE. `norad` is the catalog number, shown for reference and
// used to look up a bundled fallback TLE (../lib/fallbackTle.js) if the live
// fetch fails — it isn't used in the fetch itself, so a slightly-off number
// here won't break tracking.
//
// Everything below `color` is real, publicly documented mission info (not
// live telemetry — that's computed from the TLE at render time). Keep this
// as the single source of truth: add a satellite here and the tabs, map,
// legend, and telemetry panel all pick it up automatically.
export const satelliteCatalog = [
  {
    id: "SENTINEL-1A",
    name: "SENTINEL-1A",
    norad: 39634,
    short: "S1A",
    color: "#a3e635", // lime
    agency: "ESA (Copernicus)",
    launched: "Apr 2014",
    orbitType: "Sun-synchronous, polar",
    instrument: "C-band Synthetic Aperture Radar (SAR)",
    purpose:
      "All-weather, day/night radar imaging — interferometric SAR (InSAR) pairs from repeat passes are widely used for terrain and DEM correction work.",
    revisit: "12-day repeat cycle (6 days while Sentinel-1B flew, retired Dec 2021)",
    refAltitudeKm: 693,
    refInclinationDeg: 98.2,
  },
  {
    id: "ISS",
    name: "ISS (ZARYA)",
    norad: 25544,
    short: "ISS",
    color: "#5eead4", // teal
    agency: "NASA / Roscosmos / ESA / JAXA / CSA",
    launched: "Nov 1998 (Zarya module)",
    orbitType: "Low Earth orbit, crewed",
    instrument: "Multiple external payloads & science racks",
    purpose: "Continuously crewed research laboratory in orbit.",
    revisit: "N/A — continuously crewed",
    refAltitudeKm: 400,
    refInclinationDeg: 51.6,
  },
  {
    id: "NOAA-19",
    name: "NOAA 19",
    norad: 33591,
    short: "NOAA-19",
    color: "#d9c48a", // gold
    agency: "NOAA / NASA",
    launched: "Feb 2009",
    orbitType: "Sun-synchronous, polar",
    instrument: "AVHRR/3, HIRS/4, AMSU-A, MHS",
    purpose: "Operational weather imaging and atmospheric sounding.",
    revisit: "~2 passes/day per site",
    refAltitudeKm: 870,
    refInclinationDeg: 98.7,
  },
  {
    id: "TERRA",
    name: "TERRA",
    norad: 25994,
    short: "TERRA",
    color: "#a78bfa", // violet
    agency: "NASA (EOS flagship)",
    launched: "Dec 1999",
    orbitType: "Sun-synchronous",
    instrument: "MODIS, ASTER, MISR, CERES, MOPITT",
    purpose: "Earth system and climate observation.",
    revisit: "1–2 days (MODIS)",
    refAltitudeKm: 705,
    refInclinationDeg: 98.2,
  },
  {
    id: "LANDSAT-8",
    name: "LANDSAT 8",
    norad: 39084,
    short: "LS-8",
    color: "#60a5fa", // sky
    agency: "USGS / NASA",
    launched: "Feb 2013",
    orbitType: "Sun-synchronous",
    instrument: "OLI (optical), TIRS (thermal)",
    purpose: "Land imaging — 30 m multispectral / 15 m panchromatic.",
    revisit: "16 days",
    refAltitudeKm: 705,
    refInclinationDeg: 98.2,
  },
  {
    id: "SENTINEL-2A",
    name: "SENTINEL-2A",
    norad: 40697,
    short: "S2A",
    color: "#fb7185", // coral
    agency: "ESA (Copernicus)",
    launched: "Jun 2015",
    orbitType: "Sun-synchronous",
    instrument: "MSI (MultiSpectral Instrument)",
    purpose: "Land and vegetation monitoring — 10–60 m resolution.",
    revisit: "10 days (5 days with Sentinel-2B)",
    refAltitudeKm: 786,
    refInclinationDeg: 98.6,
  },
];

export const DEFAULT_SATELLITE_ID = "SENTINEL-1A";
