import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchOutlook, fetchRainModel, fetchPlaceForecast, fmtInt, fmtDec, fmtMoney, fmtPct, NO_DATA } from "../../lib/sdgApi";
import { Banner, Segmented, Section, DataTable, Figures } from "./Ui";

const rng = (a, f = fmtInt) => (a == null || a[0] == null || a[2] == null ? NO_DATA : `${f(a[0])} to ${f(a[2])}`);

function Outlook({ bound }) {
  const q = useQuery({ queryKey: ["fc-outlook", bound], queryFn: () => fetchOutlook({ bound, min_cover: 0.5 }), retry: 0 });
  if (q.isLoading) return <p className="mt-4 text-[13px] text-ink-300">Working out the outlook...</p>;
  if (q.isError) return <div className="mt-4"><Banner tone="amber">{q.error.message}</Banner></div>;
  const rows = q.data?.rows ?? [];
  if (!rows.length) return <div className="mt-4"><Banner tone="amber">{q.data?.note ?? NO_DATA}</Banner></div>;
  const bt = q.data.backtest;
  return (
    <>
      <Section title={`A typical coming year (${q.data.next_year}): districts with the highest estimated need`} note={q.data.note}>
        <DataTable caption="District outlook" rowKey={(r) => r.district}
          columns={[{ key: "district", label: "District", align: "left" }, { key: "p", label: "Chance of any flooding", align: "right", render: (r) => (r.p_any?.[1] == null ? NO_DATA : fmtPct(100 * r.p_any[1], 0)) },
            { key: "pe", label: "People exposed (10th to 90th)", align: "right", render: (r) => rng(r.people) },
            { key: "c", label: "Cropland, ha", align: "right", render: (r) => rng(r.cropland_ha) },
            { key: "n", label: "Recovery need", align: "right", render: (r) => (r.need?.[0] == null ? NO_DATA : `${fmtMoney(r.need[0])} to ${fmtMoney(r.need[2])}`) }]}
          rows={rows} />
      </Section>
      <Section title="How the model was chosen" note="Each model predicts a year using only the years before it. A model other than the plain history is used only if it had lower error and beat the history in more than half of the test years.">
        <Figures items={[
          { label: "People: model used", value: bt.people.model_used.replace("_", " "), sub: `${bt.people.test_years} test years` },
          { label: "Cropland: model used", value: bt.cropland_ha.model_used.replace("_", " "), sub: `${bt.cropland_ha.district_tests} district tests` },
          { label: "Years of record", value: `${q.data.years[0]} to ${q.data.years[q.data.years.length - 1]}`, sub: `${q.data.districts_total} districts with flood data` },
        ]} />
      </Section>
    </>
  );
}

function Rain({ bound }) {
  const q = useQuery({ queryKey: ["fc-rain", bound], queryFn: () => fetchRainModel({ bound }), retry: 0 });
  if (q.isLoading) return <p className="mt-4 text-[13px] text-ink-300">Testing the rain model...</p>;
  if (q.isError) return <div className="mt-4"><Banner tone="amber">{q.error.message}</Banner></div>;
  const d = q.data;
  if (!d?.tests) return <div className="mt-4"><Banner tone="amber">{d?.note ?? NO_DATA}</Banner></div>;
  return (
    <>
      <Section title="Does knowing how wet the season was help?" note="Leave one year out: the model is fitted without a year and asked to predict it. Compared with each flood area's own history. Errors are on a log scale of flooded km².">
        <DataTable caption="Rain tests" rowKey={(r) => r.k} columns={[{ key: "k", label: "Rain measure", align: "left" }, { key: "e", label: "Mean error", align: "right" }, { key: "w", label: "Years better than history", align: "right" }]}
          rows={[{ k: "History only (no rain)", e: fmtDec(d.history_mean_abs_error, 3), w: "-" }, ...Object.entries(d.tests).map(([k, v]) => ({ k: k.replace(/_/g, " "), e: fmtDec(v.mean_abs_error, 3), w: `${v.years_better_than_history} of ${d.test_years}` }))]} />
        <p className="mt-3 text-[13px] text-ink-200">{d.rain_helps ? `Rain helped on unseen years (best measure: ${d.driver.replace(/_/g, " ")}).` : d.note}</p>
      </Section>
      {d.rain_helps && d.scenarios.map((s) => (
        <Section key={s.label} title={`${s.label} (rain ${s.rain_vs_usual_pct >= 0 ? "+" : ""}${fmtDec(s.rain_vs_usual_pct, 0)}% vs usual)`}>
          <DataTable caption={s.label} rowKey={(r) => r.box} columns={[{ key: "box", label: "Flood area", align: "left", render: (r) => r.box.replace(/_/g, " ") }, { key: "f", label: "Flooded area (km²)", align: "right", render: (r) => fmtDec(r.flooded_km2, 1) }]} rows={s.rows} />
        </Section>
      ))}
      {d.rain_helps && <p className="mt-3 text-[13px] text-ink-300 max-w-3xl">{d.note}</p>}
    </>
  );
}

function PlaceForecast() {
  const [pt, setPt] = useState({ lat: "10.79", lon: "79.14" });
  const [go, setGo] = useState({ lat: 10.79, lon: 79.14 });
  const q = useQuery({ queryKey: ["fc-place", go], queryFn: () => fetchPlaceForecast({ lat: go.lat, lon: go.lon }), enabled: !!go, retry: 0 });
  const inp = "mt-1 w-28 rounded-lg border border-ink-700 bg-ink-900 px-2 py-1.5 text-[13px] text-white";
  const d = q.data;
  const f1 = (v) => fmtDec(v, 0);
  return (
    <>
      <Section title="River-flow outlook for a place" note="GloFAS river discharge (about 5 km cells), June to January of each year. Climatology of the record, not a forecast of a coming flood.">
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-[12.5px] text-ink-300">Latitude (N)<input className={inp} value={pt.lat} onChange={(e) => setPt({ ...pt, lat: e.target.value })} /></label>
          <label className="text-[12.5px] text-ink-300">Longitude (E)<input className={inp} value={pt.lon} onChange={(e) => setPt({ ...pt, lon: e.target.value })} /></label>
          <button type="button" onClick={() => { const la = parseFloat(pt.lat), lo = parseFloat(pt.lon); if (Number.isFinite(la) && Number.isFinite(lo)) setGo({ lat: la, lon: lo }); }} className="rounded-lg border border-signal-teal/60 bg-signal-teal/10 px-3 py-1.5 text-[13px] text-white">Look up</button>
        </div>
        {q.isLoading && <p className="mt-3 text-[13px] text-ink-300">Reading the river record...</p>}
        {q.isError && <div className="mt-3"><Banner tone="amber">{q.error.message}</Banner></div>}
        {d && !d.river && <div className="mt-3"><Banner tone="amber">{d.note ?? NO_DATA}</Banner></div>}
      </Section>
      {d?.river && (<>
        <Section title="Nearest river cell">
          <Figures items={[
            { label: "River cell", value: `${d.cell.lat.toFixed(2)} N, ${d.cell.lon.toFixed(2)} E`, sub: `${fmtDec(d.cell.distance_km, 1)} km from the place` },
            { label: "Average flow", value: `${f1(d.cell.mean_m3s)} m³/s`, sub: `${d.years[0]} to ${d.years[d.years.length - 1]}` },
            { label: "Strongest day, latest year", value: `${f1(d.annual_max_m3s[d.annual_max_m3s.length - 1])} m³/s`, sub: String(d.years[d.years.length - 1]) },
          ]} />
        </Section>
        <Section title="Flow reached or beaten once in 2, 5 and 20 years" note={d.note}>
          <DataTable caption="Return levels" rowKey={(r) => r.id}
            columns={[{ key: "label", label: "Level", align: "left" }, { key: "m", label: "Flow, m³/s (10th to 90th)", align: "right", render: (r) => `${f1(r.m3s[1])} (${f1(r.m3s[0])} to ${f1(r.m3s[2])})` }, { key: "rise", label: "Planning river rise", align: "right", render: (r) => `${r.assumed_rise_m} m` }]}
            rows={d.return_levels} />
          <p className="mt-2 text-[12.5px] text-ink-400">To see what such a rise covers, pick this place on the Place chain, switch to "River rises" and set the rise. The rise values are assumptions, not measured water levels.</p>
        </Section>
        <Section title="Strongest day of each year">
          <DataTable caption="Annual maximum" rowKey={(r) => r.y} columns={[{ key: "y", label: "Year", align: "left" }, { key: "v", label: "Flow, m³/s", align: "right" }]} rows={d.years.map((y, k) => ({ y, v: f1(d.annual_max_m3s[k]) }))} />
        </Section>
      </>)}
    </>
  );
}

// Future prediction: statistics on the 2019-2025 record, tested on unseen years. Not warnings.
export default function FuturePanel() {
  const [sub, setSub] = useState("outlook");
  const [bound, setBound] = useState("lower");
  return (
    <div className="mt-5">
      <Banner>Scenarios drawn from a seven-year satellite record, tested on years the model had not seen. Not a flood warning and not a weather forecast.</Banner>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <Segmented options={[{ id: "outlook", label: "District outlook" }, { id: "rain", label: "Rain what-if" }, { id: "place", label: "Place forecast" }]} value={sub} onChange={setSub} label="Prediction" />
        {sub !== "place" && <Segmented options={[{ id: "lower", label: "Conservative" }, { id: "upper", label: "Upper" }]} value={bound} onChange={setBound} label="Bound" />}
      </div>
      {sub === "outlook" && <Outlook bound={bound} />}
      {sub === "rain" && <Rain bound={bound} />}
      {sub === "place" && <PlaceForecast />}
    </div>
  );
}
