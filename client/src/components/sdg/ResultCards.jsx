import { fmtInt, fmtDec, NO_DATA } from "../../lib/sdgApi";
import { Figures } from "./Ui";
import { basis } from "./ScenarioPanels";
import ReadAloud from "./ReadAloud";

// The five result cards of a place: place, flooded area, people and cropland, buildings, most people exposed in.
export function resultCards(sc, pt, rise, mode) {
  if (!sc) return null;
  const t = sc.terrain, b = basis(sc), u = t?.union;
  const district = sc.place?.district ?? NO_DATA;
  const touched = sc.place?.touched ?? [];
  const bld = b?.buildings ?? u?.buildings;
  return [
    { label: "Place", value: district, noData: district === NO_DATA, sub: `${pt.lat.toFixed(4)} N, ${pt.lng.toFixed(4)} E` },
    { label: "Flooded area", value: u?.km2 == null ? NO_DATA : `${fmtDec(u.km2, 1)} km²`, noData: u?.km2 == null, sub: mode === "river" ? `Within ${rise} m of the nearest river, either DEM` : `Land at or below ${rise} m, either DEM` },
    { label: "People and cropland", value: b?.people == null ? NO_DATA : `${fmtInt(b.people)} people`, noData: b?.people == null, sub: b?.crop == null ? "" : `${fmtInt(b.crop)} ha of cropland` },
    { label: "Buildings", value: bld == null ? NO_DATA : fmtInt(bld), noData: bld == null, sub: "VIDA building footprints" },
    { label: "Most people exposed in", value: touched[0]?.district ?? district, noData: !touched[0] && district === NO_DATA, sub: touched.length > 1 ? `Circle touches ${touched.length} districts` : "" },
  ];
}

export default function ResultCards({ sc, pt, rise, mode }) {
  const c = resultCards(sc, pt, rise, mode);
  if (!c) return null;
  const b = basis(sc);
  const say = `Place: ${c[0].value}. ${b?.people == null ? "No people figure is available here." : `About ${fmtInt(b.people)} people are exposed.`}`;
  return (
    <div className="mt-4">
      <div className="mb-2 flex items-center gap-3"><h3 className="text-[16px] font-semibold text-white">Result</h3><ReadAloud text={say} /></div>
      <Figures items={c.slice(0, 3)} /><div className="mt-3"><Figures items={c.slice(3)} /></div>
    </div>
  );
}
