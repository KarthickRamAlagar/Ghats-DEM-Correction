import { lazy, Suspense, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { fetchScenario, fetchPointCheck, fetchCropContext, fmtInt, fmtDec, NO_DATA } from "../../lib/sdgApi";
import { Banner, Figures, Section } from "./Ui";
import MapTabs from "./MapTabs";
import ResultCards from "./ResultCards";
const Scene3D = lazy(() => import("./Scene3D"));
import ReadAloud from "./ReadAloud";
import { FloodPanel, CommunityPanel, HouseholdPanel, LandPanel, MoneyPanel, basis } from "./ScenarioPanels";

// Place chain: choose a place, a circle and a water rise, then read the whole chain from terrain to money.
export default function ChainTab({ initialPoint, meta, onRunFlow }) {
  const [pt, setPt] = useState(initialPoint ?? { lat: 13.0827, lng: 80.2707 });
  const [radius, setRadius] = useState(10);
  const [rise, setRise] = useState(2);
  const [mode, setMode] = useState("level");
  const [show3d, setShow3d] = useState(false);
  useEffect(() => { if (initialPoint) setPt(initialPoint); }, [initialPoint]);
  const sc = useQuery({ queryKey: ["sdg-scn", pt.lat.toFixed(3), pt.lng.toFixed(3), radius, rise, mode], queryFn: () => fetchScenario({ lat: pt.lat, lon: pt.lng, radius_km: radius, rise_m: rise, mode }), retry: 0 });
  const pc = useQuery({ queryKey: ["sdg-pt", pt.lat, pt.lng, rise, initialPoint?.rawZ], enabled: initialPoint?.rawZ != null, retry: 0,
    queryFn: () => fetchPointCheck({ lat: pt.lat, lon: pt.lng, raw_z: initialPoint.rawZ, corrected_z: initialPoint.correctedZ, z_lo: initialPoint.zLo, z_hi: initialPoint.zHi, rise_m: rise }) });
  const dname = sc.data?.place?.district;
  const crops = useQuery({ queryKey: ["sdg-crops", dname], queryFn: () => fetchCropContext({ district: dname }), retry: 0, enabled: !!dname });
  const d = sc.data, t = d?.terrain, b = d ? basis(d) : null, u = t?.union;
  const district = d?.place?.district ?? NO_DATA;
  const touched = d?.place?.touched ?? [];
  const most = touched.length ? touched[0].district : district;
  const say = d ? `Place chosen: ${district}. ${b?.people == null ? "No people figure is available here." : `About ${fmtInt(b.people)} people are exposed at a ${rise} metre water rise.`}` : "";
  return (
    <div className="mt-5">
      <MapTabs pt={pt} setPt={setPt} radius={radius} setRadius={setRadius} rise={rise} setRise={setRise} overlay={t} mode={mode} setMode={setMode} />
      <div className="mt-4 rounded-xl border border-ink-700/60 bg-ink-900/50 p-5 flex flex-wrap items-center gap-4">
        <div className="min-w-0">
          <div className="text-[14px] font-semibold text-white">Place chosen</div>
          <div className="text-[13px] text-ink-200 tabular-nums">{pt.lat.toFixed(4)} N, {pt.lng.toFixed(4)} E · {radius} km circle · {rise} m {mode === "river" ? "river rise" : "water rise"}</div>
        </div>
        <div className="ml-auto flex items-center gap-3">
          {say && <ReadAloud text={say} />}
          {onRunFlow && <button type="button" onClick={() => onRunFlow(pt)} className="inline-flex items-center gap-1.5 rounded-lg bg-signal-teal px-5 py-2 text-[13px] font-semibold text-ink-950">Run the full SDG flow <ArrowRight size={14} /></button>}
        </div>
      </div>
      {sc.isLoading && <p className="mt-4 text-[13px] text-ink-300">Working out the chain...</p>}
      {sc.isError && <div className="mt-4"><Banner tone="amber">{sc.error.message}</Banner></div>}
      {d && (
        <>
          {(d.notes || []).length > 0 && <div className="mt-4 space-y-2">{d.notes.map((n, i) => <Banner key={i} tone="amber">{n}</Banner>)}</div>}
          <ResultCards sc={d} pt={pt} rise={rise} mode={mode} />
          <Section title="3D view of this place" note="Raw and corrected terrain with the water plane at the chosen rise. Heights are exaggerated; VR and AR open if your browser supports them.">
            {show3d ? <Suspense fallback={<p className="text-[13px] text-ink-300">Loading the 3D view...</p>}><Scene3D lat={pt.lat} lon={pt.lng} radiusKm={Math.min(radius, 3)} rise={rise} mode={mode} /></Suspense>
              : <button type="button" onClick={() => setShow3d(true)} className="rounded-lg border border-signal-teal/60 bg-signal-teal/10 px-4 py-2 text-[13px] text-white">Show the 3D view</button>}
          </Section>
          <FloodPanel sc={d} point={pc.data} riseM={rise} />
          <CommunityPanel sc={d} />
          <HouseholdPanel sc={d} meta={meta} />
          <LandPanel sc={d} crops={crops.data} />
          <MoneyPanel sc={d} meta={meta} />
        </>
      )}
    </div>
  );
}
