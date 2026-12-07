import { MapPin, Waves, Building2, Wheat, Sprout, Coins, FileText } from "lucide-react";

// The guided flow, in order. One page per step. "sdg" is shown on the card; null for non-SDG pages.
export const FLOW_STEPS = [
  { id: "inputs", icon: MapPin, title: "Place and DEM result", sdg: null,
    what: "The place and the corrected elevation from the DEM engine, or a place you choose in Tamil Nadu.",
    you: "Check the values and choose how far the water rises. Press Start." },
  { id: "flood", icon: Waves, title: "Flood what-if", sdg: null,
    what: "Land at or below your chosen height on the raw and the corrected DEM, and the floods the satellite saw (2019-2025) in the four mapped areas.",
    you: "Compare raw and corrected, then press Next." },
  { id: "sdg11", icon: Building2, title: "Communities at risk", sdg: "SDG 11",
    what: "People, buildings and the district inside the flooded area.",
    you: "Read, then press Next. Exposure only, not casualties or damage." },
  { id: "sdg2", icon: Wheat, title: "Households and food land", sdg: "SDG 2",
    what: "Households exposed and the farmland that feeds them.",
    you: "Read, then press Next." },
  { id: "sdg12", icon: Sprout, title: "Land and production", sdg: "SDG 12",
    what: "Cropland under water, set against the district's cropland and its main crops. Crop value at risk stays No data until a verified price table is added.",
    you: "Read, then press Next." },
  { id: "money", icon: Coins, title: "Micro and macro economics", sdg: null,
    what: "Estimated recovery need per household and in total, set beside household spending (micro) and the state's output and income (macro).",
    you: "Check how reliable each unit cost is, then press Next." },
  { id: "report", icon: FileText, title: "Report", sdg: null,
    what: "A PDF: plain summary on page 1, technical annex after it.",
    you: "Download, then finish." },
];
