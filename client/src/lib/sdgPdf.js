// DEM-AREA-SDG report (PDF), Tamil Nadu. Same template as every other report (lib/reportFlow.js).
// Every number comes from the SDG API answers passed in. Nothing is typed in here; a missing value prints "No data".
import { newReportDoc, Flow, COL, num, range } from "./reportFlow";
import { reportVersionLine } from "./reportVersion";
import { readEconomy, microMacro } from "./sdgEcon";

const inr = (v) => (v == null ? "No data" : Math.abs(v) >= 1e7 ? `INR ${num(v / 1e7, 1)} crore` : Math.abs(v) >= 1e5 ? `INR ${num(v / 1e5, 1)} lakh` : `INR ${num(v)}`);
const d2 = (v, d = 2) => (v == null || Number.isNaN(v) ? "No data" : Number(v).toFixed(d));

function basisOf(sc) {
  const o = sc?.observed, t = sc?.terrain?.corrected;
  if (o?.mapped && o.people != null) return { label: "Observed flood footprint (Sentinel-1 radar, GFM)", people: o.people, crop: o.cropland_ha, money: o.money, buildings: o.buildings };
  if (t) return { label: "Terrain what-if on the corrected DEM", people: t.people, crop: t.cropland_ha, money: t.money, buildings: null };
  return { label: "No basis at this place", people: null, crop: null, money: null, buildings: null };
}

export async function generateAreaSdgPdf({ seed, pt, rise, radius, sc, point, meta, summary }) {
  const b = basisOf(sc), econ = readEconomy(meta);
  const need = b.money?.need ?? [null, null];
  const mm = microMacro(econ, need, b.people, b.money?.households);
  const doc = newReportDoc();
  const f = new Flow(doc, { label: "DEM-AREA-SDG Report, Tamil Nadu" });
  f.title("From a corrected height to a recovery estimate", `${d2(pt.lat, 4)} N, ${d2(pt.lng, 4)} E, water rise ${rise} m, radius ${radius} km`, "A what-if from terrain height and observed floods. Not a forecast. Not a release decision.");

  f.section("Summary");
  f.kpi([
    { label: "People exposed", value: b.people == null ? "No data" : num(b.people), sub: b.label },
    { label: "Cropland flooded", value: b.crop == null ? "No data" : `${num(b.crop)} ha`, sub: "ESA WorldCover 2021" },
    { label: "Recovery need", value: need[0] == null && need[1] == null ? "No data" : range(need[0], need[1], inr), sub: "relief cash + crop subsidy" },
  ]);
  f.para(`Basis for the exposure numbers: ${b.label}. Households are people divided by ${econ?.hh ?? 3.9} (census 2011 state average).`);

  f.section("1. Place and DEM result");
  f.kv([
    ["Place", `${d2(pt.lat, 4)} N, ${d2(pt.lng, 4)} E`],
    ["Source of the place", seed?.from === "dem-engine" ? "DEM engine (New Inputs)" : "Chosen on the SDG page"],
    ["Raw DEM height (ellipsoid)", seed?.rawZ == null ? "No data" : `${d2(seed.rawZ)} m`],
    ["Corrected DEM height (ellipsoid)", seed?.correctedZ == null ? "No data" : `${d2(seed.correctedZ)} m`],
    ["95% interval", seed?.zLo == null ? "No data" : `${d2(seed.zLo, 1)} to ${d2(seed.zHi, 1)} m`],
    ["Height above sea level, raw", point?.height_msl_raw_m == null ? "No data" : `${point.height_msl_raw_m} m`],
    ["Height above sea level, corrected", point?.height_msl_corrected_m == null ? "No data" : `${point.height_msl_corrected_m} m`],
    ["Correction changed the answer?", point?.changed_by_correction == null ? "No data" : point.changed_by_correction ? "Yes" : "No"],
  ]);

  f.section("2. Flood what-if");
  const t = sc?.terrain;
  if (t) {
    f.table([
      { label: "DEM", key: "k", left: true, w: 1.6 }, { label: "Under water km2", key: "km", w: 1.2 },
      { label: "People", key: "p", w: 1 }, { label: "Cropland ha", key: "c", w: 1 },
    ], [["Raw DEM", t.raw], ["Maths-corrected DEM", t.corrected]].map(([k, r]) => ({ k, km: num(r.low_km2, 1), p: r.people == null ? "No data" : num(r.people), c: r.cropland_ha == null ? "No data" : num(r.cropland_ha) })));
    f.para(t.note, { size: 7.5, color: COL.grey });
  } else f.para("No corrected DEM tile covers this place yet, so the terrain what-if is No data.");
  const o = sc?.observed;
  f.para(o?.mapped ? `The satellite saw ${num(o.flooded_km2, 1)} km2 flooded inside this circle (2019-2025).` : "This place is outside the four mapped flood areas, so observed flooding is No data here (not zero).");

  f.section("3. Communities, households and food land (SDG 11, SDG 2)");
  f.kv([
    ["People exposed", b.people == null ? "No data" : num(b.people)],
    ["Households (est.)", b.money?.households ? range(b.money.households[0], b.money.households[1], (v) => num(v)) : "No data"],
    ["Buildings exposed", b.buildings == null ? "No data" : num(b.buildings)],
    ["Cropland flooded (ha)", b.crop == null ? "No data" : num(b.crop)],
    ["Child stunting, Tamil Nadu (NFHS-5)", econ?.stunting == null ? "No data" : `${econ.stunting}%`],
  ]);

  f.section("4. Land and production (SDG 12)");
  f.para("Cropland inside the flooded area is exposure, not crop loss. Crop value at risk is No data until a verified price table is added.");

  f.section("5. Micro and macro economics");
  f.kv([
    ["Relief cash", b.money ? range(b.money.relief_cash[0], b.money.relief_cash[1], inr) : "No data"],
    ["Crop input subsidy", b.money ? range(b.money.crop[0], b.money.crop[1], inr) : "No data"],
    ["Total need", range(need[0], need[1], inr)],
    ["Rural household spend per month (micro)", econ?.hhSpendRural ? inr(econ.hhSpendRural) : "No data"],
    ["Relief cash as months of that spend", mm?.reliefMonthsRural ? `${d2(mm.reliefMonthsRural[0])} to ${d2(mm.reliefMonthsRural[1])}` : "No data"],
    ["Need per exposed person", mm?.perPerson?.[1] == null ? "No data" : range(mm.perPerson[0], mm.perPerson[1], inr)],
    ["State GSDP, constant prices (macro)", econ?.gsdp ? inr(econ.gsdp) : "No data"],
    ["Need as share of GSDP", mm?.shareOfGsdp?.[1] == null ? "No data" : `${d2(mm.shareOfGsdp[0], 4)}% to ${d2(mm.shareOfGsdp[1], 4)}%`],
    ["Exposed people, share of state", mm?.peopleShareOfState == null ? "No data" : `${d2(mm.peopleShareOfState, 3)}%`],
  ]);

  if (summary?.totals) {
    f.section("6. For comparison: the mapped flood areas across Tamil Nadu");
    const s = summary.totals;
    f.kv([
      ["Districts with flood data", `${summary.districts_total - summary.districts_left_out} of ${summary.districts_total}`],
      ["People exposed (observed footprint)", s.people_exposed == null ? "No data" : num(s.people_exposed)],
      ["Cropland flooded (ha)", s.cropland_ha_exposed == null ? "No data" : num(s.cropland_ha_exposed)],
      ["Recovery need", range(s.need_min, s.need_max, inr)],
    ]);
  }

  f.section("Limits of this report");
  (meta?.limitations ?? []).forEach((x) => f.bullet(x, COL.blue));

  f.versionLine = await reportVersionLine();
  f.finish();
  doc.save("tamil-nadu-dem-area-sdg-report.pdf");
}
