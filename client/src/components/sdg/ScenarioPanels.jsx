import { fetchSdgDistrict, fmtInt, fmtCompact, fmtMoney, fmtRange, fmtPct, fmtDec, NO_DATA } from "../../lib/sdgApi";
import { readEconomy, microMacro, pctSmall } from "../../lib/sdgEcon";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Banner, Figures, Section, DataTable } from "./Ui";
import AmountReveal from "./AmountReveal";
import { LEGEND } from "./PlaceMap";

const Pair = ({ a, b, f }) => <>{fmtRange(a, b, f)}</>;

export function PointCheck({ point, riseM }) {
  if (!point) return null;
  return (
        <Section title={`Is this exact point under ${riseM} m of water?`} note="Height above mean sea level = DEM height plus the fitted geoid offset. The yellow-shaded band is the DEM's own 95% interval, when the DEM engine gave one.">
          <Figures items={[
            { label: "Raw DEM height", value: point.height_msl_raw_m == null ? NO_DATA : `${point.height_msl_raw_m} m`, sub: point.raw_status ? `Reads ${point.raw_status} ${riseM} m` : "" },
            { label: "Corrected DEM height", value: point.height_msl_corrected_m == null ? NO_DATA : `${point.height_msl_corrected_m} m`, sub: point.corrected_status ? `Reads ${point.corrected_status} ${riseM} m` : "" },
            { label: "Did the correction change the answer?", value: point.changed_by_correction == null ? NO_DATA : point.changed_by_correction ? "Yes" : "No", sub: point.district?.name ? `District: ${point.district.name}` : "" },
          ]} />
        </Section>
  );
}

// Page 2: the water what-if. Terrain raw vs corrected, then the observed flood footprint.
export function FloodPanel({ sc, point, riseM, hidePoint }) {
  const t = sc?.terrain, o = sc?.observed;
  return (
    <>
      {point && !hidePoint && <PointCheck point={point} riseM={riseM} />}
      <Section title={sc?.mode === "river" ? `Land up to ${riseM} m above the nearest river, inside ${sc?.radius_km} km` : `Land at or below ${riseM} m above sea level, within ${sc?.radius_km} km`} note={t?.note || "Terrain what-if from the corrected rasters."}>
        {!t ? <Banner tone="amber">{(sc?.notes || []).find((n) => n.includes("DEM") || n.includes("Geoid")) || "No corrected DEM tile covers this place yet."}</Banner> : (
          <DataTable caption="Raw vs corrected terrain what-if" rowKey={(r) => r.k}
            columns={[{ key: "k", label: "DEM", align: "left", render: (r) => r.k }, { key: "km", label: "Land under water (km²)", align: "right", render: (r) => fmtDec(r.low_km2, 1) },
              { key: "p", label: "People", align: "right", render: (r) => fmtInt(r.people) }, { key: "c", label: "Cropland (ha)", align: "right", render: (r) => fmtInt(r.cropland_ha) }]}
            rows={[{ k: "Raw DEM", ...t.raw }, { k: "Maths-corrected DEM", ...t.corrected }]} />
        )}
      </Section>
      {t?.classes && (
        <Section title="What the two elevation models say, inside the circle" note="Each cell is put in one class: flooded on both DEMs, only on the corrected DEM, or only on the raw DEM. Buildings need the VIDA footprint file; otherwise they show No data."
          read={`Inside the circle, ${fmtInt(t.classes.both.people)} people are flooded on both models, ${fmtInt(t.classes.only_corrected.people)} only with the corrected model, and ${fmtInt(t.classes.only_raw.people)} only with the raw model.`}>
          <div className="mb-3 flex flex-wrap gap-x-5 gap-y-1">{LEGEND.map(([c, l]) => <span key={l} className="inline-flex items-center gap-2 text-[12.5px] text-ink-200"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: c }} />{l}</span>)}</div>
          <DataTable caption="Raw vs corrected, by class" rowKey={(r) => r.k}
            columns={[{ key: "k", label: "", align: "left" }, { key: "raw", label: "Raw DEM", align: "right" }, { key: "cor", label: "Corrected DEM", align: "right" }, { key: "oc", label: "Only corrected", align: "right" }, { key: "or", label: "Only raw", align: "right" }, { key: "all", label: "All inside", align: "right" }]}
            rows={[["Buildings", "buildings"], ["People", "people"], ["Cropland (ha)", "cropland_ha"]].map(([lab, f]) => {
              const c = t.classes, v = (x) => (x == null ? NO_DATA : fmtInt(x));
              const sum = (a, b) => (a == null || b == null ? null : a + b);
              return { k: lab, raw: v(sum(c.both[f], c.only_raw[f])), cor: v(sum(c.both[f], c.only_corrected[f])), oc: v(c.only_corrected[f]), or: v(c.only_raw[f]), all: v(t.union?.[f]) };
            })} />
          <p className="mt-2 text-[12.5px] text-ink-400">Area: both {fmtDec(t.classes.both.km2, 1)} km², only corrected {fmtDec(t.classes.only_corrected.km2, 1)} km², only raw {fmtDec(t.classes.only_raw.km2, 1)} km².</p>
        </Section>
      )}
      <Section title="Floods the satellite actually saw here (2019-2025)" note="Copernicus GFM radar. Only the four mapped flood areas have this. Elsewhere it is No data, not zero.">
        <Figures items={[
          { label: "Seen flooded in this circle", value: o?.flooded_km2 == null ? NO_DATA : `${fmtDec(o.flooded_km2, 1)} km²`, noData: o?.flooded_km2 == null, sub: o?.mapped ? `Inside the ${o.area ?? "mapped"} flood area` : "Outside the four mapped areas" },
          { label: "People in it", value: fmtInt(o?.people), noData: o?.people == null, sub: "WorldPop 2020, modelled" },
          { label: "Cropland in it", value: o?.cropland_ha == null ? NO_DATA : `${fmtInt(o.cropland_ha)} ha`, noData: o?.cropland_ha == null, sub: "ESA WorldCover 2021" },
        ]} />
      </Section>
    </>
  );
}

// SDG 11 and SDG 2 use the observed footprint when the place has one, else the terrain what-if on the corrected DEM.
export function basis(sc) {
  const o = sc?.observed, t = sc?.terrain?.corrected;
  if (o?.mapped && o.people != null) return { kind: "observed", people: o.people, crop: o.cropland_ha, money: o.money, buildings: o.buildings, label: "Observed flood footprint (satellite)" };
  if (t) return { kind: "terrain", people: t.people, crop: t.cropland_ha, money: t.money, buildings: null, label: "Terrain what-if on the corrected DEM" };
  return { kind: "none", people: null, crop: null, money: null, buildings: null, label: "No basis here" };
}

export function CommunityPanel({ sc }) {
  const b = basis(sc);
  const s = sc?.terrain?.raw;
  return (
    <>
    <Section read={b.people == null ? undefined : `About ${fmtInt(b.people)} people are exposed in the flooded area.`} title="People and buildings in the flooded area" note={`Basis: ${b.label}. WorldPop 2020 modelled population. Exposure, not casualties or damage.`}>
      <Figures items={[
        { label: "People exposed", value: fmtInt(b.people), noData: b.people == null },
        { label: "Same, on the raw DEM", value: fmtInt(s?.people), noData: s?.people == null, sub: "Terrain what-if, for comparison" },
        { label: "Buildings exposed", value: b.buildings == null ? NO_DATA : fmtInt(b.buildings), noData: b.buildings == null, sub: sc?.observed?.buildings_total != null ? `of ${fmtInt(sc.observed.buildings_total)} in the circle (VIDA)` : "Building footprints not available here" },
      ]} />
    </Section>
    <ServicesPanel sc={sc} />
    </>
  );
}

const MAIN_ROADS = ["motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link", "secondary", "secondary_link", "tertiary", "tertiary_link"];

// Roads, schools and health facilities of the district the place lies in (OpenStreetMap and NIN). District totals, not counts inside the flooded area.
function ServicesPanel({ sc }) {
  const name = sc?.place?.district;
  const q = useQuery({ queryKey: ["sdg-district-row", name], queryFn: () => fetchSdgDistrict(name), enabled: !!name, retry: 0 });
  const r = q.data?.row;
  if (!name) return null;
  const sum = (keys) => { if (!r) return null; const v = keys.map((k) => r[`road_${k}_km`]).filter((x) => typeof x === "number"); return v.length ? v.reduce((a, b) => a + b, 0) : null; };
  const all = r ? Object.keys(r).filter((k) => /^road_.*_km$/.test(k) && typeof r[k] === "number").reduce((a, k) => a + r[k], 0) : null;
  const n = (k) => (r?.[k] == null ? NO_DATA : fmtInt(r[k]));
  return (
    <Section title={`Roads, schools and health in ${name} district`} note="District totals from OpenStreetMap and the National Institute of Health (NIN) list. They are NOT counts inside the flooded area: facilities inside the footprint are not built yet.">
      <Figures items={[
        { label: "Main roads", value: sum(MAIN_ROADS) == null ? NO_DATA : `${fmtInt(sum(MAIN_ROADS))} km`, noData: sum(MAIN_ROADS) == null, sub: all ? `${fmtInt(all)} km of all mapped roads` : "" },
        { label: "Schools", value: n("osm_school"), noData: r?.osm_school == null, sub: r?.osm_college != null ? `${fmtInt(r.osm_college)} colleges, ${fmtInt(r.osm_university ?? 0)} universities` : "OpenStreetMap" },
        { label: "Health facilities", value: n("nin_health_facilities"), noData: r?.nin_health_facilities == null, sub: r?.osm_hospital != null ? `OpenStreetMap: ${fmtInt(r.osm_hospital)} hospitals, ${fmtInt(r.osm_clinic ?? 0)} clinics` : "" },
        { label: "Shelters", value: n("osm_shelter"), noData: r?.osm_shelter == null, sub: "OpenStreetMap, may be incomplete" },
      ]} />
    </Section>
  );
}

export function HouseholdPanel({ sc, meta }) {
  const b = basis(sc), hh = b.money?.households;
  return (
    <Section title="Households and the farmland that feeds them" note={`Basis: ${b.label}. Households = people ÷ household size (${meta?.assumptions?.household_size?.low ?? 3.9}; census 2011 state average).`}>
      <Figures items={[
        { label: "Households exposed", value: hh ? fmtRange(hh[0], hh[1], fmtInt) : NO_DATA, noData: !hh || hh[0] == null },
        { label: "Cropland flooded", value: b.crop == null ? NO_DATA : `${fmtInt(b.crop)} ha`, noData: b.crop == null },
        { label: "Child stunting, Tamil Nadu (NFHS-5)", value: meta?.economy?.nutrition_nfhs5_2019_21?.stunting_pct?.value == null ? NO_DATA : `${meta.economy.nutrition_nfhs5_2019_21.stunting_pct.value}%`, sub: "State figure, not a district one" },
      ]} />
    </Section>
  );
}

export function LandPanel({ sc, crops }) {
  const b = basis(sc);
  const rows = crops?.rows ?? crops?.crops ?? [];
  return (
    <Section title="Land and production" note="Cropland inside the flooded area. Exposure, not crop loss. Crop value at risk is No data until a verified price table is added.">
      <Figures items={[
        { label: "Cropland flooded", value: b.crop == null ? NO_DATA : `${fmtInt(b.crop)} ha`, noData: b.crop == null },
        { label: "Crop input subsidy", value: b.money ? fmtRange(b.money.crop[0], b.money.crop[1], fmtMoney) : NO_DATA, noData: !b.money, sub: "Rs 3,000 to 20,000 per ha, ceiling" },
        { label: "Crop value at risk", value: NO_DATA, noData: true, sub: "Needs a price table" },
      ]} />
      <div className="mt-3"><Figures items={[
        { label: "Rice on flooded cropland, at support price (ceiling)", value: NO_DATA, noData: true, sub: "Needs a verified Tamil Nadu rice yield and MSP table. Not guessed." },
        { label: "Housing repair, ceiling (shown separately)", value: NO_DATA, noData: true, sub: "No Tamil Nadu house-damage rate was found. Not guessed." },
        { label: "Districts touched", value: sc?.place?.touched?.length ? sc.place.touched.map((d) => d.district).join(", ") : NO_DATA, noData: !sc?.place?.touched?.length, sub: sc?.place?.touched?.length ? "Districts the circle overlaps" : "" },
      ]} /></div>
      {rows.length > 0 && <div className="mt-4"><DataTable caption="Main crops" rowKey={(r) => r.crop} columns={Object.keys(rows[0]).slice(0, 5).map((k, i) => ({ key: k, label: k.replace(/_/g, " "), align: i === 0 ? "left" : "right", render: (r) => (typeof r[k] === "number" ? fmtDec(r[k], 1) : String(r[k] ?? NO_DATA)) }))} rows={rows.slice(0, 8)} /></div>}
      {crops?.note && <p className="mt-2 text-[13px] text-ink-300">{crops.note}</p>}
    </Section>
  );
}

function SpendTables({ meta }) {
  const m = meta?.economy?.micro;
  const rows = [["Rural", "mpce_rural_2023_24", "mpce_all_india_rural_2023_24"], ["Urban", "mpce_urban_2023_24", "mpce_all_india_urban_2023_24"]];
  const link = (src) => { const u = String(src || "").match(/https?:\/\/\S+/); return u ? u[0] : null; };
  if (!m) return null;
  return (
    <Section title="Household spending: Tamil Nadu and all-India" note="MoSPI HCES 2023-24, monthly spending per person (MPCE), with imputation. The all-India figures are labelled as reported.">
      <DataTable caption="Monthly spending per person" rowKey={(r) => r.k}
        columns={[{ key: "k", label: "", align: "left" }, { key: "tn", label: "Tamil Nadu", align: "right" }, { key: "ai", label: "All-India", align: "right" }, { key: "src", label: "Source", align: "left", render: (r) => (r.url ? <a className="text-signal-teal underline" href={r.url} target="_blank" rel="noreferrer">MoSPI press note</a> : NO_DATA) }]}
        rows={rows.map(([k, a, b]) => ({ k, tn: m[a]?.value_inr == null ? NO_DATA : `₹${fmtInt(m[a].value_inr)}`, ai: m[b]?.value_inr == null ? NO_DATA : `₹${fmtInt(m[b].value_inr)}`, url: link(m[a]?.source) }))} />
    </Section>
  );
}

export function MoneyPanel({ sc, meta, autoReveal, onRevealed }) {
  const [modal, setModal] = useState(!!autoReveal);
  useEffect(() => { if (autoReveal) onRevealed?.(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const b = basis(sc), econ = readEconomy(meta);
  const need = b.money?.need, hh = b.money?.households;
  const mm = microMacro(econ, need, b.people, hh);
  return (
    <>
      {modal && need && <AmountReveal need={need} households={hh && hh[0] != null ? hh : null} onClose={() => setModal(false)} />}
      <div className="mt-6"><button type="button" onClick={() => setModal(true)} className="rounded-lg bg-signal-teal px-5 py-2 text-[13px] font-semibold text-ink-950">{autoReveal ? "Show the amount again" : "How much money is needed?"}</button></div>
      <Section read={need ? `The estimated recovery need is ${fmtMoney(need[0])} to ${fmtMoney(need[1])}.` : undefined} title="Estimated recovery need" note="Relief cash per household plus crop input subsidy. A range, from the low to the high official unit amount. It does not authorise any release of funds.">
        <Figures items={[
          { label: "Relief cash", value: b.money ? fmtRange(b.money.relief_cash[0], b.money.relief_cash[1], fmtMoney) : NO_DATA, noData: !b.money, sub: "₹2,000 to ₹6,000 per household" },
          { label: "Crop input subsidy", value: b.money ? fmtRange(b.money.crop[0], b.money.crop[1], fmtMoney) : NO_DATA, noData: !b.money, sub: "₹3,000 to ₹20,000 per ha" },
          { label: "Total need", value: need ? fmtRange(need[0], need[1], fmtMoney) : NO_DATA, noData: !need },
        ]} />
      </Section>
      <Section title="Micro economics: what it means for a household" note="Household spending is MoSPI HCES 2023-24 (monthly per person) times the census household size.">
        <Figures items={[
          { label: "Rural household spends", value: econ?.hhSpendRural ? `${fmtMoney(econ.hhSpendRural)} a month` : NO_DATA, sub: `₹${fmtInt(econ?.mpceRural)} per person` },
          { label: "Relief cash is", value: mm?.reliefMonthsRural ? `${fmtDec(mm.reliefMonthsRural[0], 2)} to ${fmtDec(mm.reliefMonthsRural[1], 2)} months` : NO_DATA, sub: "of that spending" },
          { label: "Need per exposed person", value: mm?.perPerson?.[1] == null ? NO_DATA : fmtRange(mm.perPerson[0], mm.perPerson[1], fmtMoney) },
        ]} />
      </Section>
      <Section title="Macro economics: what it means for the state" note="Tamil Nadu GSDP at constant prices, as reported from the MoSPI release (labelled; no current-price figure was found).">
        <Figures items={[
          { label: "Need as share of state GSDP", value: mm?.shareOfGsdp?.[1] == null ? NO_DATA : mm.shareOfGsdp[1] < 0.0001 ? `${pctSmall(mm.shareOfGsdp[1])}` : `${pctSmall(mm.shareOfGsdp[0])} to ${pctSmall(mm.shareOfGsdp[1])}`, sub: econ?.gsdp ? `GSDP ${fmtMoney(econ.gsdp)}` : "" },
          { label: "Per-capita income (constant)", value: econ?.pci ? `₹${fmtInt(econ.pci)}` : NO_DATA },
          { label: "Exposed people, share of state", value: mm?.peopleShareOfState == null ? NO_DATA : fmtPct(mm.peopleShareOfState, 3), sub: "Census 2011 population" },
        ]} />
      </Section>
      <SpendTables meta={meta} />
    </>
  );
}
