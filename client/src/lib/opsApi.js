// Hidden monitoring dashboard: talks to the secret monitoring routes of the Python server (/__monitor/<key>/...).
// The key is typed by the developer and kept in this browser tab only (sessionStorage). It is never in the code bundle.
const KEY = "ops_monitor_key";
import { API_ORIGIN } from "./apiBase";
export const gatewayBase = () => String(import.meta.env.VITE_GATEWAY_BASE || API_ORIGIN).replace(/\/$/, "");

export function getKey() {
  try { return sessionStorage.getItem(KEY) || ""; } catch { return ""; }
}
export function setKey(v) {
  try { if (v) sessionStorage.setItem(KEY, v); else sessionStorage.removeItem(KEY); } catch { /* storage blocked: the key just is not remembered */ }
}

// name: health | pipeline | overview | quality | lineage
export async function opsGet(name, key) {
  let r;
  try {
    r = await fetch(`${gatewayBase()}/__monitor/${encodeURIComponent(key)}/${name}`, { cache: "no-store" });
  } catch {
    const e = new Error("The server did not answer."); e.kind = "network"; throw e;
  }
  if (!r.ok) {
    let detail = ""; try { detail = (await r.json()).detail || ""; } catch { /* no body */ }
    const e = new Error(r.status === 404 ? "Not available." : detail || `Server error ${r.status}`); e.kind = r.status === 404 ? "denied" : "server"; e.status = r.status; throw e;
  }
  return r.json();
}
