import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Building2, Users, Wheat } from "lucide-react";
import { fetchScene3d, fmtInt, NO_DATA } from "../../lib/sdgApi";
import { LEGEND, peopleUnit } from "../../lib/sceneWorld";
import { Segmented, DataTable } from "./Ui";
import EmptyState from "./EmptyState";
import SceneCore, { useDeviceModes } from "./SceneCore";

const RADII = [{ id: 1, label: "1 km" }, { id: 2, label: "2 km" }, { id: 3, label: "3 km" }];
const LAYERS = [{ id: "buildings", label: "Buildings" }, { id: "people", label: "People" }, { id: "crops", label: "Crops" }];
const DEMS = [{ id: "compare", label: "Compare" }, { id: "raw", label: "Raw DEM" }, { id: "corrected", label: "Corrected DEM" }];
const ICON = { buildings: Building2, people: Users, crops: Wheat };

// 3D view of the flood around a place: terrain, buildings or people or crops, raw against corrected DEM. Same scene as the ML prototype, on Tamil Nadu data.
export default function View3D({ point, rise, mode = "river", defaultLayer = "buildings", seedRadius = 2 }) {
  const modes = useDeviceModes();
  const [layer, setLayer] = useState(defaultLayer);
  const [dem, setDem] = useState("compare");
  const [radius, setRadius] = useState(Math.min(3, Math.max(1, Math.round(seedRadius))));
  const [exag, setExag] = useState(6);
  const [heightM, setHeightM] = useState(10);
  const [xrMsg, setXrMsg] = useState(null);
  const q = useQuery({
    queryKey: ["scene3d", point?.lat, point?.lng, radius, rise, mode],
    queryFn: () => fetchScene3d({ lat: point.lat, lon: point.lng, radius_km: radius, rise_m: rise, mode }),
    enabled: !!point, retry: 0, staleTime: 5 * 60 * 1000,
  });
  const d = q.data, tot = d?.totals, Ico = ICON[layer];
  const pick = (t, get, f) => { const v = (k) => (t?.[k] == null ? NO_DATA : f(get(t[k]))); return { raw: v("raw"), corrected: v("corrected"), co: v("corrected_only"), ro: v("raw_only"), all: v("all") }; };
  const rows = tot ? [
    { k: "Buildings", ...pick(tot.buildings, (x) => x, fmtInt) },
    { k: "People", ...pick(tot.cells, (x) => x.people, fmtInt) },
    { k: "Cropland (ha)", ...pick(tot.cells, (x) => x.crop_ha, fmtInt) },
  ] : [];
  const legend = LEGEND[dem];
  return (
    <div className="mt-4">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
        <Segmented label="Show" options={LAYERS} value={layer} onChange={setLayer} />
        <Segmented label="Elevation model" options={DEMS} value={dem} onChange={setDem} />
        <div className="flex items-center gap-2 text-[13px] text-ink-100">Radius <Segmented label="Radius" options={RADII} value={radius} onChange={setRadius} /></div>
      </div>
      <div className="mt-4">
        {q.isLoading && <p className="text-[13px] text-ink-300">Building the 3D scene...</p>}
        {q.isError && <EmptyState compact emoji="🧭" title="The 3D view is not available here" detail={q.error.message}>It needs the corrected DEM tile, the geoid fit and, in river mode, an OpenStreetMap river file. Nothing is guessed.</EmptyState>}
        {d && (
          <>
            <SceneCore data={d} layer={layer} dem={dem} exag={exag} heightM={heightM} modes={modes} onStatus={setXrMsg} />
            {xrMsg && <p className="mt-2 text-[13px] text-signal-amber">{xrMsg}</p>}
            <div className="mt-4 flex flex-wrap items-end gap-x-8 gap-y-3 text-[13px] text-ink-100">
              <label className="flex items-center gap-3">Terrain height <input type="range" min="1" max="20" step="1" value={exag} onChange={(e) => setExag(Number(e.target.value))} /> <span className="tabular-nums text-white">{exag}x</span></label>
              {layer === "buildings" && <label className="flex items-center gap-3">Block height (illustration) <input type="range" min="4" max="40" step="2" value={heightM} onChange={(e) => setHeightM(Number(e.target.value))} /> <span className="tabular-nums text-white">{heightM} m</span></label>}
              <ul className="m-0 flex list-none flex-wrap gap-x-5 gap-y-1.5 p-0">
                {legend.map(([t0, c0]) => { const sw = t0 === "Not under water"; const t = layer === "buildings" && sw ? "Building, not under water" : layer === "crops" && sw ? "Cropland, not under water" : layer === "people" && sw ? "People, not under water" : t0; const c = sw ? (layer === "buildings" ? "#e9e5dc" : layer === "crops" ? "#4ade80" : "#f2ece1") : c0; return <li key={t} className="inline-flex items-center gap-2"><span aria-hidden className="inline-block h-3 w-3 rounded-[3px]" style={{ background: c }} />{t}</li>; })}
              </ul>
            </div>
            <p className="mt-2 max-w-3xl text-[13px] leading-relaxed text-ink-300">
              {layer === "buildings" && "Each block is one mapped building footprint (VIDA), drawn 1.5 times larger so it can be seen. Real heights are not in the data, so every block uses the same illustrative height."}
              {layer === "people" && `Each small figure stands for about ${fmtInt(peopleUnit(d))} people (WorldPop 2020, modelled). A cell with more people gets more figures, up to 10. Figures are drawn larger than life so they can be seen.`}
              {layer === "crops" && "Each striped tile is one DEM cell. A deeper green means more of the cell is cropland (ESA WorldCover 2021)."}
              {" "}Under water means the cell or building is at or below the chosen {mode === "river" ? "river rise above the nearest river" : "water level above sea level"}. Exposure only, not damage, not a forecast.
            </p>
            <h4 className="mb-2 mt-6 inline-flex items-center gap-2 text-[13px] font-semibold text-white"><Ico size={15} aria-hidden /> What the two elevation models say, inside {radius} km</h4>
            <DataTable caption="Raw against corrected DEM inside the 3D circle" rows={rows} rowKey={(r) => r.k}
              columns={[{ key: "k", label: "Under water", render: (r) => r.k }, { key: "r", label: "Raw DEM", align: "right", render: (r) => r.raw }, { key: "c", label: "Corrected DEM", align: "right", render: (r) => r.corrected }, { key: "co", label: "Only corrected", align: "right", render: (r) => r.co }, { key: "ro", label: "Only raw", align: "right", render: (r) => r.ro }, { key: "a", label: "All inside", align: "right", render: (r) => r.all }]} />
            {d.notes.map((n) => <p key={n} className="mt-2 max-w-3xl text-[13px] leading-relaxed text-ink-300">{n}</p>)}
          </>
        )}
      </div>
    </div>
  );
}
