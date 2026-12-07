// Maths-engine results for the Evaluation and Maths-vs-ML pages.
// Tries the server first (/api/maths/results, /api/maths/compare); falls back to the stored JSON shipped in /data so the page also works without a server.
import { API_BASE } from "./apiBase";

async function getJson(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
  return r.json();
}

export async function loadMathsResults() {
  try { return await getJson(`${API_BASE}/maths/results`); } catch { /* fall back to the stored copy */ }
  return getJson("/data/maths_results.json");
}

// ML comparison arm: null until the comparison run has been stored.
export async function loadCompare() {
  for (const u of [`${API_BASE}/maths/compare`, "/data/maths_vs_ml.json"]) {
    try { const d = await getJson(u); if (d && d.ml) return d; } catch { /* try next */ }
  }
  return null;
}

export const GROUPS = {
  baseline: { label: "Baseline", cls: "text-ink-300 border-ink-600" },
  interp: { label: "Spatial interpolation", cls: "text-signal-sky border-signal-sky/40" },
  physics: { label: "Physics", cls: "text-signal-gold border-signal-gold/40" },
  residual: { label: "Residual / optimisation", cls: "text-signal-teal border-signal-teal/50" },
};
export const fx = (v, d = 3) => (v === null || v === undefined || Number.isNaN(v) ? "-" : Number(v).toFixed(d));
