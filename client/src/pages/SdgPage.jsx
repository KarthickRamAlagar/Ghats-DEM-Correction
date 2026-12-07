import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Target } from "lucide-react";
import { fetchSdgMeta, fetchSdgSummary, fetchSdgYearly, fetchSdgDistricts, fetchSdgGeojson, fetchSdgMap, fetchCropContext, fmtInt, fmtMoney, fmtRange, fmtPct, fmtDec, NO_DATA } from "../lib/sdgApi";
import { readEconomy, microMacro } from "../lib/sdgEcon";
import { Banner, Segmented, StatCard, Section, DataTable, TechContext } from "../components/sdg/Ui";
import BhuvanTab from "../components/sdg/BhuvanTab";
import FuturePanel from "../components/sdg/FuturePanel";
import RegionTerrainMaps from "../components/sdg/RegionTerrainMaps";
import AssumptionsPanel from "../components/sdg/AssumptionsPanel";
import DistrictTable from "../components/sdg/DistrictTable";
import YearBars from "../components/sdg/YearBars";
import ChainTab from "../components/sdg/ChainTab";
import DistrictMap from "../components/sdg/DistrictMap";
import FlowIntro from "../components/sdg/FlowIntro";
import RegionFloodMaps from "../components/sdg/RegionFloodMaps";
import GuidedFlow from "../components/sdg/GuidedFlow";
import NeedDemModal from "../components/sdg/NeedDemModal";
import { readPayload, clearPayload } from "../lib/flowPayload";

const TABS = [
  { id: "chain", label: "Place chain" },
  { id: "region", label: "Flood maps" },
  { id: "sdg2", label: "SDG 2 Zero Hunger" },
  { id: "sdg11", label: "SDG 11 Resilient Communities" },
  { id: "sdg12", label: "SDG 12 Land and Production" },
  { id: "funding", label: "Funding need" },
  { id: "future", label: "Future prediction" },
  { id: "bhuvan", label: "Bhuvan" },
  { id: "about", label: "Assumptions" },
];
const COVER = [{ id: "0.01", label: "Any flood-data coverage" }, { id: "0.5", label: "50%+ covered" }, { id: "0.99", label: "99%+ covered" }];
const METRIC = { sdg2: "cropland", sdg11: "people", sdg12: "cropland", funding: "need" };

function MapPanel({ metric, minCover, fmt, label, year, bound }) {
  const geo = useQuery({ queryKey: ["sdg-geo"], queryFn: fetchSdgGeojson, retry: 0 });
  const map = useQuery({ queryKey: ["sdg-map", metric, minCover, year, bound], queryFn: () => fetchSdgMap({ metric, min_cover: minCover, year, bound }), retry: 0 });
  const rows = (map.data?.rows ?? []).map((r) => ({ key: r.key, [metric]: r.value }));
  if (geo.isError) return <Banner tone="amber">{geo.error.message}</Banner>;
  return <DistrictMap geojson={geo.data} rows={rows} metric={metric} selectedId={null} onSelect={() => {}} fmt={fmt} label={label} />;
}

export default function SdgPage() {
  const [payload] = useState(readPayload);          // set by "Continue" in New Inputs (DEM engine), used once
  // A page reload (dev server, browser refresh) must not throw the person out of a running flow: the seed is kept for this tab.
  const [resume] = useState(() => { if (readPayload()) return null; try { const r = JSON.parse(sessionStorage.getItem("sdg_flow_seed") || "null"); return r && Number.isFinite(r.lat) ? r : null; } catch { return null; } });
  const [mode, setMode] = useState(payload || resume ? "flow" : "intro");   // intro | flow | explore
  const [seed, setSeed] = useState(payload || resume);
  useEffect(() => { try { if (seed && mode === "flow") sessionStorage.setItem("sdg_flow_seed", JSON.stringify(seed)); } catch { /* storage blocked */ } }, [seed, mode]);
  const [needDem, setNeedDem] = useState(false);
  const goNewInputs = () => window.dispatchEvent(new CustomEvent("app-navigate", { detail: "new-inputs" }));
  const startFlow = () => { setNeedDem(false); setSeed(payload); setMode("flow"); };
  useEffect(() => { clearPayload(); }, []);
  useEffect(() => {
    const h = document.documentElement, b = document.body, ph = h.style.overflow, pb = b.style.overflow;
    h.style.overflow = "hidden"; b.style.overflow = "hidden"; window.scrollTo(0, 0);
    return () => { h.style.overflow = ph; b.style.overflow = pb; };
  }, []);
  const [tab, setTab] = useState("funding");
  const [minCover, setMinCover] = useState("0.01");
  const [technical, setTechnical] = useState(false);
  const [year, setYear] = useState("ever");
  const [bound, setBound] = useState("lower");
  const yp = year === "ever" ? undefined : year;
  const runFlow = (pt) => { try { sessionStorage.removeItem("sdg_flow_state"); } catch { /* storage blocked */ } setSeed({ lat: pt.lat, lng: pt.lng, rawZ: null, correctedZ: null, zLo: null, zHi: null, from: "map", inputs: null, engine: null, date: null }); setMode("flow"); };

  const meta = useQuery({ queryKey: ["sdg-meta"], queryFn: fetchSdgMeta, retry: 0 });
  const summary = useQuery({ queryKey: ["sdg-summary", minCover, yp, bound], queryFn: () => fetchSdgSummary({ min_cover: minCover, year: yp, bound }), retry: 0 });
  const yearly = useQuery({ queryKey: ["sdg-yearly", minCover], queryFn: () => fetchSdgYearly({ min_cover: minCover }), retry: 0 });
  const sortFor = { sdg2: "cropland", sdg12: "cropland", sdg11: "people", funding: "need" };
  const districts = useQuery({ queryKey: ["sdg-districts", minCover, tab, yp, bound], queryFn: () => fetchSdgDistricts({ min_cover: minCover, sort: sortFor[tab] ?? "people", limit: 15, year: yp, bound }), enabled: ["sdg2", "sdg11", "sdg12", "funding"].includes(tab), retry: 0 });
  const cropQ = useQuery({ queryKey: ["crop-ctx"], queryFn: () => fetchCropContext(), retry: 0, enabled: tab === "sdg12" });
  const s = summary.data, t = s?.totals;
  const econ = readEconomy(meta.data);
  const mm = t ? microMacro(econ, [t.need_min, t.need_max], t.people_exposed, [t.households_min, t.households_max]) : null;
  const showBar = !["chain", "region", "about", "future", "bhuvan"].includes(tab);
  const cropRows = cropQ.data?.rows ?? [];
  const yr = yearly.data?.rows ?? [];
  const yearSection = (field, fmt, title) => (yr.length > 0 ? <Section title="By year" note={yearly.data?.note}><div className="grid grid-cols-1 lg:grid-cols-2 gap-3"><YearBars rows={yr} field={field} format={fmt} title={title} /><YearBars rows={yr} field="flooded_km2" format={(v) => `${fmtInt(v)} km²`} title="Flooded area" /></div></Section> : null);

  return (
    <div className="h-full overflow-y-auto overscroll-contain bg-ink-950 text-ink-100">
      <div className="max-w-7xl mx-auto px-5 sm:px-8 py-7">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-signal-teal/15 flex items-center justify-center"><Target size={18} className="text-signal-teal" /></div>
          <div>
            <h1 className="text-[22px] font-semibold leading-tight text-white">SDG Impact</h1>
            <p className="text-[13px] text-ink-200">Observed floods, people, cropland and estimated recovery need, with micro and macro economics. Tamil Nadu.</p>
          </div>
          {mode === "explore" && (
            <button onClick={() => setMode("intro")} className="ml-auto inline-flex items-center gap-1.5 rounded-lg border border-ink-600 px-3.5 py-2 text-[13px] font-medium text-ink-100 hover:text-white"><ArrowLeft size={14} />Back to the guided flow</button>
          )}
        </div>

        {mode === "intro" && (<>
          <FlowIntro onStart={() => (payload ? startFlow() : setNeedDem(true))} onExplore={() => setMode("explore")} />
          {needDem && <NeedDemModal onGo={goNewInputs} />}
        </>)}
        {mode === "flow" && <GuidedFlow seed={seed} meta={meta.data} onExit={() => { try { sessionStorage.removeItem("sdg_flow_seed"); sessionStorage.removeItem("sdg_flow_state"); } catch { /* storage blocked */ } setSeed(null); setMode("intro"); }} />}

        {mode === "explore" && <TechContext.Provider value={technical}>
          <div className="mt-4"><Banner>{meta.data?.label ?? "Estimated recovery need from observed flood exposure. Not a forecast. Not a release decision."}</Banner></div>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <Segmented options={[{ id: "simple", label: "Simple" }, { id: "tech", label: "Technical" }]} value={technical ? "tech" : "simple"} onChange={(v) => setTechnical(v === "tech")} label="Detail level" />
            <span className="text-[13px] text-ink-300">{technical ? "Technical notes shown: sources, formulas and limits." : "Simple: short answers. Switch to Technical for sources and limits."}</span>
          </div>
          {showBar && (
            <div className="mt-4 flex flex-wrap items-center gap-3">
              <Segmented options={COVER} value={minCover} onChange={setMinCover} label="Flood-data coverage" />
              {(meta.data?.years ?? []).length > 0 && (<>
                <label className="text-[13px] text-ink-200">Ever flooded
                  <select value={year} onChange={(e) => setYear(e.target.value)} className="ml-2 rounded-lg border border-ink-700 bg-ink-900 px-2 py-1.5 text-[13px] text-white">
                    <option value="ever">All years combined ({meta.data.years[0]} to {meta.data.years[meta.data.years.length - 1]})</option>
                    {meta.data.years.map((y) => <option key={y} value={y}>{y} only</option>)}
                  </select></label>
                {year !== "ever" && <Segmented options={[{ id: "lower", label: "Conservative" }, { id: "upper", label: "Upper" }]} value={bound} onChange={setBound} label="Bound" />}
              </>)}
              <span className="text-[13px] text-ink-300">{(yearly.data?.rows ?? []).length ? "Headline numbers are the combined 'ever flooded' footprint. Year bars below show each year, conservative and upper bound." : "Per-year footprints are not built yet, so the data is a single 'ever flooded' footprint."}</span>
            </div>
          )}
          <div className="mt-4 flex flex-nowrap gap-1 overflow-x-auto border-b border-ink-700/60">
            {TABS.map((x) => (
              <button key={x.id} onClick={() => setTab(x.id)} className={`shrink-0 whitespace-nowrap px-3 py-2.5 text-[13px] font-medium border-b-2 -mb-px ${tab === x.id ? "border-signal-teal text-white" : "border-transparent text-ink-400 hover:text-white"}`}>{x.label}</button>
            ))}
          </div>
          {(summary.isError || meta.isError) && <div className="mt-4"><Banner tone="amber">{(summary.error || meta.error)?.message} Nothing is shown instead of guessing.</Banner></div>}
          {s && showBar && (
            <p className="mt-3 text-[13px] text-ink-300">{s.districts_total - s.districts_left_out} of {s.districts_total} districts shown{s.districts_left_out > 0 ? `; ${s.districts_left_out} have no flood data` : ""}. Districts outside the four mapped flood areas are No data, not zero.</p>
          )}

          {tab === "region" && <div className="mt-5"><RegionTerrainMaps /><RegionFloodMaps /></div>}
          {tab === "future" && <FuturePanel />}
          {tab === "bhuvan" && <BhuvanTab />}
          {tab === "chain" && <ChainTab initialPoint={null} meta={meta.data} onRunFlow={runFlow} />}

          {tab === "sdg2" && s && (<>
            <Section title="Cropland in the observed flood footprint" note="ESA WorldCover 2021 cropland inside the observed flood extent. Exposure, not crop loss.">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <StatCard label="Cropland flooded (ha)" value={fmtInt(t.cropland_ha_exposed)} sub={`${fmtPct(t.district_cropland_ha ? (100 * t.cropland_ha_exposed) / t.district_cropland_ha : null)} of cropland in these districts`} />
                <StatCard label="Households (est.)" value={fmtRange(t.households_min, t.households_max, fmtInt)} sub={`Household size ${econ?.hh ?? 3.9} (census 2011)`} />
                <StatCard label="Child stunting, Tamil Nadu" value={econ?.stunting == null ? NO_DATA : `${econ.stunting}%`} sub="NFHS-5, state figure" />
              </div>
            </Section>
            {yearSection("cropland_ha_exposed", (v) => `${fmtInt(v)} ha`, "Cropland flooded")}
            <Section title="Map of districts"><MapPanel year={yp} bound={bound} metric="cropland" minCover={minCover} fmt={(v) => `${fmtInt(v)} ha`} label="Cropland flooded" /></Section>
            <Section title="Districts with the most cropland flooded"><DistrictTable rows={districts.data?.rows} kind="sdg2" /></Section>
          </>)}

          {tab === "sdg11" && s && (<>
            <Section title="People in the observed flood footprint" note="WorldPop 2020 modelled population. Exposure, not casualties or damage.">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <StatCard label="People exposed" value={fmtInt(t.people_exposed)} sub={`${fmtPct(t.district_pop ? (100 * t.people_exposed) / t.district_pop : null)} of people in these districts`} />
                <StatCard label="Households (est.)" value={fmtRange(t.households_min, t.households_max, fmtInt)} sub="People ÷ household size" />
                <StatCard label="Buildings exposed" value={NO_DATA} noData sub="Building footprints are used in the place chain only" />
              </div>
            </Section>
            {yearSection("people_exposed", fmtInt, "People exposed")}
            <Section title="Map of districts"><MapPanel year={yp} bound={bound} metric="people" minCover={minCover} fmt={fmtInt} label="People exposed" /></Section>
            <Section title="Districts with the most people exposed"><DistrictTable rows={districts.data?.rows} kind="sdg11" /></Section>
          </>)}

          {tab === "sdg12" && s && (<>
            <Section title="Land and production (SDG 12)" note="Cropland is the production base of the flood plain. Exposure, not crop loss.">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <StatCard label="Cropland flooded" value={`${fmtInt(t.cropland_ha_exposed)} ha`} />
                <StatCard label="Crop input subsidy need" value={fmtRange(t.crop_min, t.crop_max, fmtMoney)} sub="Ceiling: applies only where crop loss is 33% or more" />
                <StatCard label="Crop value at risk" value={NO_DATA} noData sub="Needs a verified price table" />
              </div>
            </Section>
            {(yearly.data?.rows ?? []).length > 0 ? (
              <Section title="By year"><div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                <YearBars rows={yearly.data.rows} field="cropland_ha_exposed" format={(v) => `${fmtInt(v)} ha`} title="Cropland flooded" />
                <YearBars rows={yearly.data.rows} field="flooded_km2" format={(v) => `${fmtInt(v)} km²`} title="Flooded area" />
              </div></Section>
            ) : <Section title="By year"><p className="text-[13px] text-ink-300">{yearly.data?.note ?? NO_DATA}</p></Section>}
            {cropRows.length > 0 && <Section title="Main crops (agricultural production statistics)"><DataTable caption="Main crops" rowKey={(r) => JSON.stringify(r)} columns={Object.keys(cropRows[0]).slice(0, 5).map((k, i) => ({ key: k, label: k.replace(/_/g, " "), align: i === 0 ? "left" : "right", render: (r) => (typeof r[k] === "number" ? fmtDec(r[k], 1) : String(r[k] ?? NO_DATA)) }))} rows={cropRows.slice(0, 8)} /></Section>}
            <Section title="Districts with the most cropland flooded"><DistrictTable rows={districts.data?.rows} kind="sdg2" /></Section>
          </>)}

          {tab === "funding" && s && (<>
            <Section title="Estimated recovery need" note="Relief cash per household plus crop input subsidy, low to high official unit amount.">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <StatCard label="Relief cash" value={fmtRange(t.relief_cash_min, t.relief_cash_max, fmtMoney)} sub="₹2,000 to ₹6,000 per household" />
                <StatCard label="Crop input subsidy" value={fmtRange(t.crop_min, t.crop_max, fmtMoney)} sub="₹3,000 to ₹20,000 per ha" />
                <StatCard active label="Total need" value={fmtRange(t.need_min, t.need_max, fmtMoney)} sub="Not a release decision" />
              </div>
            </Section>
            <Section title="Micro and macro economics" note="Scale only. Sources and status of each figure are on the Assumptions tab.">
              <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
                <StatCard label="Need as share of state GSDP" value={mm?.shareOfGsdp?.[1] == null ? NO_DATA : `${fmtDec(mm.shareOfGsdp[0], 4)}% to ${fmtDec(mm.shareOfGsdp[1], 4)}%`} sub="GSDP at constant prices" />
                <StatCard label="Need per exposed person" value={mm?.perPerson?.[1] == null ? NO_DATA : fmtRange(mm.perPerson[0], mm.perPerson[1], fmtMoney)} />
                <StatCard label="Relief cash vs rural household spend" value={mm?.reliefMonthsRural ? `${fmtDec(mm.reliefMonthsRural[0], 2)} to ${fmtDec(mm.reliefMonthsRural[1], 2)} months` : NO_DATA} sub="MoSPI HCES 2023-24" />
                <StatCard label="Exposed people, share of state" value={mm?.peopleShareOfState == null ? NO_DATA : fmtPct(mm.peopleShareOfState, 3)} sub="Census 2011 population" />
              </div>
            </Section>
            {yearSection("need_max", fmtMoney, "Recovery need, upper amount")}
            <Section title="Map of districts"><MapPanel year={yp} bound={bound} metric="need" minCover={minCover} fmt={fmtMoney} label="Need (max)" /></Section>
            <Section title="Districts with the highest need"><DistrictTable rows={districts.data?.rows} kind="funding" /></Section>
          </>)}

          {tab === "about" && meta.data && <AssumptionsPanel meta={meta.data} />}
        </TechContext.Provider>}
      </div>
    </div>
  );
}
