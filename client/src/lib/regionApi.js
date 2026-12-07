import { API_BASE } from "./apiBase";

async function get(path) {
  const r = await fetch(`${API_BASE}${path}`);
  if (!r.ok) {
    let d = "";
    try { d = (await r.json()).detail || ""; } catch { /* not JSON */ }
    throw new Error(d || `Server answered ${r.status}`);
  }
  return r.json();
}

export const fetchTamilNadu = () => get("/region/tamil-nadu");
export const fetchNearest = (lat, lon) => get(`/region/nearest?lat=${lat}&lon=${lon}`);
