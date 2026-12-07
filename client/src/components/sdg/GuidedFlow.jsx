import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Download } from "lucide-react";
import { FLOW_STEPS } from "../../lib/flowSteps";
import { fetchScenario, fetchPointCheck, fetchCropContext, fetchSdgSummary, fetchCurve, NO_DATA, fmtInt, fmtDec, fmtMoney, fmtRange, fmtPct } from "../../lib/sdgApi";
import { readEconomy, microMacro, pctSmall } from "../../lib/sdgEcon";
import { Banner, Figures, Section, SdgChip, TechContext, Tabs, DataTable } from "./Ui";
import MapTabs from "./MapTabs";
import ResultCards from "./ResultCards";
import RegionTerrainMaps from "./RegionTerrainMaps";
import RiseCurve from "./RiseCurve";
import EmptyState from "./EmptyState";
import { FloodPanel, PointCheck, CommunityPanel, HouseholdPanel, LandPanel, MoneyPanel, basis } from "./ScenarioPanels";

const Scene3D = lazy(() => import("./Scene3D"));
const inTn = (lat, lng) => lat >= 8.0 && lat <= 13.7 && lng >= 76.2 && lng <= 80.4;

function DistrictsTouched({ sc }) {
  const t = sc?.place?.touched ?? [];
  if (!t.length) return null;
  const keys = Object.keys(t[0]).filter((k) => k !== "district").slice(0, 3);
  return (
    <Section title="Districts the circle touches" note="Each district the circle overlaps, with the exposure counted inside it where the file has it.">
      <DataTable caption="Districts touched" rowKey={(r) => r.district}
        columns={[{ key: "district", label: "District", align: "left" }, ...keys.map((k) => ({ key: k, label: k.replace(/_/g, " "), align: "right", render: (r) => (k === "share" && typeof r[k] === "number" ? fmtPct(100 * r[k], 0) : typeof r[k] === "number" ? fmtInt(r[k]) : String(r[k] ?? NO_DATA)) }))]} rows={t} />
    </Section>
  );
}

// Final cards: the DEM-engine result, the exposure and the money, together, before the PDF.
function FinalCards({ sc, meta, seed, pt, rise }) {
  const b = basis(sc), econ = readEconomy(meta), need = b.money?.need, hh = b.money?.households;
  const mm = microMacro(econ, need, b.people, hh);
  return (
    <Section title="Final summary" note="Everything from the seven pages in one place. A what-if from terrain height, not a forecast, and not a release decision.">
      <Figures items={[
        { label: "Place", value: sc.place?.district ?? NO_DATA, noData: !sc.place?.district, sub: `${pt.lat.toFixed(4)} N, ${pt.lng.toFixed(4)} E` },
        { label: "DEM engine height, raw to corrected", value: seed?.rawZ == null ? NO_DATA : `${seed.rawZ.toFixed(2)} to ${seed.correctedZ.toFixed(2)} m`, noData: seed?.rawZ == null, sub: seed?.zLo != null ? `95% interval ${seed.zLo.toFixed(1)} to ${seed.zHi.toFixed(1)} m` : "" },
        { label: `If the water rises ${rise} m`, value: sc.terrain?.union?.km2 == null ? NO_DATA : `${fmtDec(sc.terrain.union.km2, 1)} km² flooded`, noData: sc.terrain?.union?.km2 == null },
      ]} />
      <div className="mt-3"><Figures items={[
        { label: "People exposed", value: fmtInt(b.people), noData: b.people == null },
        { label: "Households exposed", value: hh ? fmtRange(hh[0], hh[1], fmtInt) : NO_DATA, noData: !hh },
        { label: "Cropland flooded", value: b.crop == null ? NO_DATA : `${fmtInt(b.crop)} ha`, noData: b.crop == null },
      ]} /></div>
      <div className="mt-3"><Figures items={[
        { label: "Total recovery need", value: need ? fmtRange(need[0], need[1], fmtMoney) : NO_DATA, noData: !need },
        { label: "Micro: need per exposed person", value: mm?.perPerson?.[1] == null ? NO_DATA : fmtRange(mm.perPerson[0], mm.perPerson[1], fmtMoney), noData: mm?.perPerson?.[1] == null },
        { label: "Macro: need as share of state GSDP", value: mm?.shareOfGsdp?.[1] == null ? NO_DATA : mm.shareOfGsdp[1] < 0.0001 ? `${pctSmall(mm.shareOfGsdp[1])}` : `${pctSmall(mm.shareOfGsdp[0])} to ${pctSmall(mm.shareOfGsdp[1])}`, noData: mm?.shareOfGsdp?.[1] == null },
      ]} /></div>
    </Section>
  );
}

// The seven-page guided flow for one place. The place and the water rise lock when the run starts.
export default function GuidedFlow({ seed, meta, onExit }) {
  // progress is kept in this tab's session storage, so a page reload resumes the same page with the same locked inputs
  const saved = useMemo(() => { try { const r = JSON.parse(sessionStorage.getItem("sdg_flow_state") || "null"); return r && r.lat === seed?.lat && r.lng === seed?.lng ? r : null; } catch { return null; } }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const [i, setI] = useState(saved?.i ?? 0);
  const [started, setStarted] = useState(saved?.started ?? false);
  const [pt, setPt] = useState({ lat: seed?.lat ?? 13.0827, lng: seed?.lng ?? 80.2707 });
  const [rise, setRise] = useState(saved?.rise ?? 2);
  const [mode, setMode] = useState(saved?.mode ?? "river");
  const [floodTab, setFloodTab] = useState(saved?.floodTab ?? "maps");
  const [radius, setRadius] = useState(saved?.radius ?? 10);
  const [busy, setBusy] = useState(false);
  const [revealSeen, setRevealSeen] = useState(saved?.revealSeen ?? false);
  const [err, setErr] = useState("");
  const ok = inTn(pt.lat, pt.lng);
  const sc = useQuery({ queryKey: ["flow-scn", pt.lat, pt.lng, radius, rise, mode], enabled: started && ok, retry: 0, queryFn: () => fetchScenario({ lat: pt.lat, lon: pt.lng, radius_km: radius, rise_m: rise, mode }) });
  const pc = useQuery({ queryKey: ["flow-pt", pt.lat, pt.lng, rise], enabled: started && ok && seed?.rawZ != null, retry: 0,
    queryFn: () => fetchPointCheck({ lat: pt.lat, lon: pt.lng, raw_z: seed.rawZ, corrected_z: seed.correctedZ, z_lo: seed.zLo, z_hi: seed.zHi, rise_m: rise }) });
  const curve = useQuery({ queryKey: ["flow-curve", pt.lat, pt.lng, radius, mode], enabled: started && ok && floodTab === "graphs" && FLOW_STEPS[i].id === "flood", retry: 0, queryFn: () => fetchCurve({ lat: pt.lat, lon: pt.lng, radius_km: radius, mode }) });
  const crops = useQuery({ queryKey: ["sdg-crops", sc.data?.place?.district], queryFn: () => fetchCropContext({ district: sc.data?.place?.district }), retry: 0, enabled: !!sc.data && started && FLOW_STEPS[i].id === "sdg12" });
  const step = FLOW_STEPS[i];
  const Icon = step.icon;
  useEffect(() => { window.scrollTo?.(0, 0); }, [i]);

  const download = async () => {
    setBusy(true); setErr("");
    try {
      const [{ generateAreaSdgPdf }, summary] = await Promise.all([import("../../lib/sdgPdf"), fetchSdgSummary()]);
      generateAreaSdgPdf({ seed, pt, rise, radius, sc: sc.data, point: pc.data, meta, summary });
    } catch (e) { setErr(String(e.message || e)); }
    setBusy(false);
  };

  const body = () => {
    if (step.id === "inputs") return (
      <Section title="Place and DEM result">
        <Figures items={[
          { label: "Place", value: `${pt.lat.toFixed(4)} N, ${pt.lng.toFixed(4)} E`, sub: seed?.from === "dem-engine" ? "From the DEM engine (New Inputs)" : "Chosen here" },
          { label: "Raw DEM height", value: seed?.rawZ == null ? NO_DATA : `${seed.rawZ.toFixed(2)} m`, noData: seed?.rawZ == null, sub: "Ellipsoid height, golden table" },
          { label: "Corrected DEM height", value: seed?.correctedZ == null ? NO_DATA : `${seed.correctedZ.toFixed(2)} m`, noData: seed?.correctedZ == null, sub: seed?.zLo != null ? `95% interval ${seed.zLo.toFixed(1)} to ${seed.zHi.toFixed(1)} m` : "" },
        ]} />
        {seed?.from === "dem-engine" && (
          <div className="mt-3"><Figures items={[
            { label: "Date entered", value: seed.date ?? NO_DATA, noData: !seed.date, sub: "From the DEM engine run" },
            { label: "Model", value: seed.engine?.model ?? seed.engine?.name ?? (typeof seed.engine === "string" ? seed.engine : "Maths engine"), sub: "Elevation correction used for this flow" },
            { label: "Correction applied", value: seed.rawZ != null && seed.correctedZ != null ? `${(seed.correctedZ - seed.rawZ).toFixed(2)} m` : NO_DATA, noData: seed.rawZ == null || seed.correctedZ == null, sub: "Corrected minus raw height" },
          ]} /></div>
        )}
        <div className="mt-5">
          <MapTabs pt={pt} setPt={setPt} radius={radius} setRadius={setRadius} rise={rise} setRise={setRise} mode={mode} setMode={setMode} locked={started} fixedPlace={seed?.rawZ != null} />
        </div>
        {!ok && <div className="mt-4"><Banner tone="amber">This place is outside Tamil Nadu (76.2 to 80.4 E, 8.0 to 13.7 N). No numbers are given outside the study region.</Banner></div>}
        {started && <p className="mt-3 text-[13px] text-ink-300">Inputs are locked for this run. Leave the flow to change them.</p>}
      </Section>
    );
    if (sc.isLoading) return (
      <div className="mt-6 animate-pulse space-y-4" aria-busy="true">
        <p className="text-[13px] text-ink-300">Working out the chain for {pt.lat.toFixed(3)} N, {pt.lng.toFixed(3)} E. The first run reads the rasters and can take up to a minute...</p>
        <div className="grid grid-cols-3 gap-3">{[0, 1, 2].map((k) => <div key={k} className="h-20 rounded-lg bg-ink-800" />)}</div>
        <div className="h-64 rounded-lg bg-ink-800" />
      </div>
    );
    if (sc.isError) return <Banner tone="amber">{sc.error.message}</Banner>;
    if (!sc.data) return null;
    if (step.id === "flood") {
      const t3 = sc.data.terrain;
      const empty = t3 && (t3.union?.km2 ?? 0) === 0;
      return (
        <>
          <ResultCards sc={sc.data} pt={pt} rise={rise} mode={mode} />
          {empty && (
            <div className="mt-5"><EmptyState compact emoji="🏔️" title={`Nothing is under water at ${rise} m`}>
              {mode === "river" ? `No land inside the ${radius} km circle is within ${rise} m of a mapped river.` : `No land inside the ${radius} km circle is at or below ${rise} m above sea level.`} The settings are locked for this run; leave the flow and start a new one with a higher rise, or pick a place near a river or the coast. People, cropland and money are 0 here because nothing is flooded, not because data is missing.
            </EmptyState></div>
          )}
          <div className="mt-6"><Tabs label="Flood page sections" value={floodTab} onChange={setFloodTab} tabs={[{ id: "maps", label: "Flood maps" }, { id: "view3d", label: "3D view" }, { id: "point", label: "Your point" }, { id: "graphs", label: "Graphs" }]} /></div>
          <div role="tabpanel" className="pt-2">
            {floodTab === "maps" && (<>
              <Section title="Around your place" note="Blue: flooded on both DEMs. Purple: only on the corrected DEM. Orange: only on the raw DEM. Dashed boxes: where satellite flood data exists.">
                <MapTabs pt={pt} setPt={setPt} radius={radius} setRadius={setRadius} rise={rise} setRise={setRise} mode={mode} setMode={setMode} overlay={t3} locked fixedPlace />
              </Section>
              <Section title="How the correction changes the flood map" note="The same rise run on the raw and the corrected DEM in each flood area.">
                <RegionTerrainMaps />
              </Section>
              <FloodPanel sc={sc.data} point={pc.data} riseM={rise} hidePoint />
            </>)}
            {floodTab === "view3d" && (
              <Section title="See the flood in 3D" note="Raw or corrected terrain with the water plane at your rise. VR and AR open if your browser supports them.">
                <Suspense fallback={<p className="text-[13px] text-ink-300">Loading the 3D view...</p>}><Scene3D lat={pt.lat} lon={pt.lng} radiusKm={Math.min(radius, 3)} rise={rise} mode={mode} /></Suspense>
              </Section>
            )}
            {floodTab === "point" && (pc.data ? <PointCheck point={pc.data} riseM={rise} /> : <p className="mt-6 max-w-2xl text-[13px] leading-relaxed text-ink-200">This run did not start from a DEM engine result, so there is no corrected elevation to check against the water line. Start from New Inputs to see the point check.</p>)}
            {floodTab === "graphs" && (
              <Section title="How the numbers grow as the water rises" note={curve.data?.note}>
                {curve.isLoading && <p className="text-[13px] text-ink-300">Working out the curves...</p>}
                {curve.isError && <Banner tone="amber">{curve.error.message}</Banner>}
                {curve.data && <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
                  <RiseCurve curve={curve.data} rise={rise} field="km2" title="Land under water as the water rises" unit="km²" />
                  <RiseCurve curve={curve.data} rise={rise} field="people" title="People on flooded land as the water rises" unit="people" />
                </div>}
                <p className="mt-3 text-[13px] text-ink-300 max-w-3xl">Teal is the corrected DEM, amber is the raw DEM, the dotted line is the rise you chose.</p>
              </Section>
            )}
          </div>
        </>
      );
    }
    const lazy3d = (layer, title, note) => (
      <Section title={title} note={note}>
        <Suspense fallback={<p className="text-[13px] text-ink-300">Loading the 3D view...</p>}><Scene3D lat={pt.lat} lon={pt.lng} radiusKm={Math.min(radius, 3)} rise={rise} mode={mode} defaultLayer={layer} /></Suspense>
      </Section>
    );
    const pageMap = (title, note) => (
      <Section title={title} note={note}>
        <MapTabs pt={pt} setPt={setPt} radius={radius} setRadius={setRadius} rise={rise} setRise={setRise} mode={mode} setMode={setMode} overlay={sc.data.terrain} locked fixedPlace height={320} />
      </Section>
    );
    if (step.id === "sdg11") return <>{pageMap("Where the people and buildings are", "Blue: flooded on both DEMs. Purple: only the corrected DEM. Orange: only the raw DEM. People and buildings below are counted on these cells.")}<CommunityPanel sc={sc.data} />{lazy3d("buildings", "Buildings and people in 3D", "Buildings and people on the terrain, raw against corrected DEM.")}</>;
    if (step.id === "sdg2") return <>{pageMap("Where the households live", "The same flooded cells, read as households (people divided by household size).")}<HouseholdPanel sc={sc.data} meta={meta} /><DistrictsTouched sc={sc.data} /></>;
    if (step.id === "sdg12") return <>{pageMap("Where the cropland is flooded", "The same flooded cells, read as cropland (ESA WorldCover class 40). Exposure, not crop loss. Bhuvan tab shows ISRO land cover here.")}<LandPanel sc={sc.data} crops={crops.data} />{lazy3d("crops", "Cropland in 3D", "Fields on the terrain, raw against corrected DEM.")}</>;
    if (step.id === "money") return <MoneyPanel sc={sc.data} meta={meta} autoReveal={!revealSeen} onRevealed={() => setRevealSeen(true)} />;
    return (
      <>
      <FinalCards sc={sc.data} meta={meta} seed={seed} pt={pt} rise={rise} />
      <Section title="Report" note="The PDF has the inputs, the DEM result, the flood what-if, exposure, micro and macro economics, and what the numbers do not tell you.">
        <button type="button" onClick={download} disabled={busy} className="inline-flex items-center gap-2 rounded-lg border border-signal-teal/60 bg-signal-teal px-5 py-3 text-[13px] font-semibold text-ink-950 hover:opacity-90 disabled:opacity-60"><Download size={16} />{busy ? "Building the PDF..." : "Download the DEM-AREA-SDG report"}</button>
        {err && <div className="mt-3"><Banner tone="amber">{err}</Banner></div>}
      </Section>
      </>
    );
  };

  const [technical, setTechnical] = useState(false);
  const [maxSeen, setMaxSeen] = useState(saved?.maxSeen ?? 0);
  useEffect(() => { try { sessionStorage.setItem("sdg_flow_state", JSON.stringify({ lat: seed?.lat, lng: seed?.lng, i, started, rise, mode, floodTab, radius, revealSeen, maxSeen })); } catch { /* storage blocked */ } }, [seed, i, started, rise, mode, floodTab, radius, revealSeen, maxSeen]);
  useEffect(() => { setMaxSeen((m) => Math.max(m, i)); }, [i]);
  const Lock = ({ k, v }) => <div className="flex justify-between gap-3 text-[12.5px]"><span className="text-ink-400">{k}</span><span className={`text-right ${v === NO_DATA ? "text-ink-500" : "text-ink-100"}`}>{v}</span></div>;
  const t = sc.data?.terrain;
  return (
    <div className="mt-6 grid gap-6 lg:grid-cols-[15rem_minmax(0,1fr)]">
      <aside className="lg:sticky lg:top-4 self-start space-y-5">
        <ol className="space-y-1">
          {FLOW_STEPS.map((x, n) => {
            const done = n < i, on = n === i, ok2 = n <= maxSeen && (started || n === 0);
            return (
              <li key={x.id}>
                <button type="button" disabled={!ok2} onClick={() => setI(n)} className={`w-full flex items-start gap-3 rounded-lg px-2 py-1.5 text-left ${on ? "bg-signal-teal/10" : ""} ${ok2 ? "" : "opacity-50 cursor-default"}`}>
                  <span className={`mt-0.5 h-5 w-5 shrink-0 rounded-full text-[11px] flex items-center justify-center ${done ? "bg-signal-teal text-ink-950" : on ? "bg-signal-teal text-ink-950" : "border border-ink-600 text-ink-400"}`}>{done ? "✓" : n + 1}</span>
                  <span className="min-w-0"><span className={`block text-[13px] ${on ? "text-white font-medium" : "text-ink-200"}`}>{x.title}</span>{x.sdg && <SdgChip goal={x.sdg} />}</span>
                </button>
              </li>
            );
          })}
        </ol>
        <div className="rounded-lg border border-ink-700/60 bg-ink-900/50 p-3 space-y-1.5">
          <div className="text-[12.5px] text-ink-200 font-medium">{started ? "Inputs are locked" : "Inputs"}</div>
          <Lock k="Place" v={`${pt.lat.toFixed(3)} N, ${pt.lng.toFixed(3)} E`} />
          <Lock k="Water rise" v={`${rise} m`} />
          <Lock k="Circle" v={`${radius} km`} />
          <Lock k="Raw elevation" v={seed?.rawZ == null ? NO_DATA : `${seed.rawZ.toFixed(2)} m`} />
          <Lock k="Corrected elevation" v={seed?.correctedZ == null ? NO_DATA : `${seed.correctedZ.toFixed(2)} m`} />
          <Lock k="Model range" v={seed?.zLo == null ? NO_DATA : `${seed.zLo.toFixed(1)} to ${seed.zHi.toFixed(1)} m`} />
          <Lock k="DEM in this circle" v={t ? "Raw and corrected" : sc.data ? NO_DATA : "..."} />
        </div>
        <button type="button" onClick={onExit} className="text-[12.5px] text-ink-300 underline hover:text-white">Cancel this flow</button>
      </aside>
      <div className="min-w-0">
        <div className="flex items-center gap-3">
          <div className="min-w-0">
            <div className="text-[13px] text-ink-300">Page {i + 1} of {FLOW_STEPS.length}</div>
            <div className="flex items-center gap-3"><Icon size={18} className="text-signal-teal" /><h2 className="text-[20px] font-semibold text-white">{step.title}</h2><SdgChip goal={step.sdg} /></div>
          </div>
          <div className="ml-auto inline-flex rounded-lg border border-ink-700 p-0.5" role="group" aria-label="Detail level">
            {[[false, "Simple"], [true, "Technical"]].map(([v, l]) => <button key={l} type="button" aria-pressed={technical === v} onClick={() => setTechnical(v)} className={`px-3 py-1.5 rounded-md text-[13px] ${technical === v ? "bg-signal-teal/20 text-white" : "text-ink-300"}`}>{l}</button>)}
          </div>
        </div>
        <div className="mt-3 h-1.5 rounded-full bg-ink-800 overflow-hidden"><div className="h-full bg-signal-teal transition-all" style={{ width: `${((i + 1) / FLOW_STEPS.length) * 100}%` }} /></div>
        <p className="mt-3 text-[13px] text-ink-200 max-w-3xl">{technical ? step.what : step.you}</p>
        <TechContext.Provider value={technical}>{body()}</TechContext.Provider>
        <div className="mt-8 flex items-center gap-3 border-t border-ink-700/60 pt-4">
          <button type="button" disabled={i === 0} onClick={() => setI(i - 1)} className="inline-flex items-center gap-1.5 rounded-lg border border-ink-600 px-4 py-2 text-[13px] text-ink-100 disabled:opacity-40"><ArrowLeft size={14} />Back</button>
          {i === 0 && !started && <button type="button" disabled={!ok} onClick={() => { setStarted(true); setI(1); }} className="ml-auto inline-flex items-center gap-1.5 rounded-lg bg-signal-teal px-5 py-2 text-[13px] font-semibold text-ink-950 disabled:opacity-40">Start <ArrowRight size={14} /></button>}
          {(i > 0 || started) && i < FLOW_STEPS.length - 1 && <button type="button" onClick={() => setI(i + 1)} className="ml-auto inline-flex items-center gap-1.5 rounded-lg bg-signal-teal px-5 py-2 text-[13px] font-semibold text-ink-950">Next: {FLOW_STEPS[i + 1].title} <ArrowRight size={14} /></button>}
          {i === FLOW_STEPS.length - 1 && <button type="button" onClick={onExit} className="ml-auto rounded-lg bg-signal-teal px-5 py-2 text-[13px] font-semibold text-ink-950">Finish</button>}
        </div>
      </div>
    </div>
  );
}
