import { useState } from "react";
import { Note } from "../../pages/evaluation/ui";
import { BinsChart, Big, ChartCard, C, CoverageBars, DataTable, HBars, KeyVals, LineSeries, Meter, NoData, PairBars, Pill, Section, Spark, big, inr, isNo, num, pc, statusTone, when } from "./OpsUi";

const f2 = (v) => (isNo(v) ? null : Number(v).toFixed(2));
const f3 = (v) => (isNo(v) ? null : Number(v).toFixed(3));
const Grid = ({ cols = "sm:grid-cols-2 xl:grid-cols-4", children }) => <div className={`grid grid-cols-1 gap-3 ${cols}`}>{children}</div>;
const layerOf = (L, id) => (L?.layers || []).find((l) => l.id === id);
const mval = (l, start) => l?.metrics.find((m) => m.label.startsWith(start))?.value;

function fmtMetric(m) {
  const v = m.value;
  if (isNo(v)) return null;
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (typeof v === "number") {
    if (m.unit === "fraction") return pc(v, v < 0.01 ? 3 : 1);
    return `${num(v, Number.isInteger(v) ? 0 : Math.abs(v) < 10 ? 3 : 1)}${m.unit ? ` ${m.unit}` : ""}`;
  }
  return String(v);
}

// ---------------------------------------------------------------- Overview
export function OverviewView({ L, health, goTo }) {
  const d = L?.data || {}, dem = d.dem || {}, raw = dem.raw, ch = dem.chosen, api = health?.api, tt = d.sdg?.totals, ec = d.sdg?.economics;
  const l1 = layerOf(L, 1);
  return (
    <div className="space-y-4">
      <Grid>
        <Big label="Height error, raw DEM → corrected" value={raw && ch ? `${f2(raw.rmse)} → ${f2(ch.rmse)} m` : null} sub={raw && ch ? `${f2(ch.red)}% lower on a strip the model never saw (RMSE)` : null} />
        <Big label="Technique chosen" value={dem.selected || null} sub={dem.frozen_n ? `scored once on ${num(dem.frozen_n)} unseen-strip points` : null} />
        <Big label="Golden table rows" value={mval(layerOf(L, 10), "Rows in the current") != null ? num(mval(layerOf(L, 10), "Rows in the current")) : (mval(l1, "Rows") != null ? num(mval(l1, "Rows")) : null)} sub="Tamil Nadu, ICESat-2 reference" />
        <Big label="Model" value={mval(layerOf(L, 10), "Model version") || null} sub={mval(layerOf(L, 10), "Model built") ? `built ${when(mval(layerOf(L, 10), "Model built"))}` : null} small />
      </Grid>
      <Grid cols="sm:grid-cols-2 xl:grid-cols-4">
        <Big label="API speed (p95, last 5 min)" value={api && !isNo(api.p95_ms) ? `${Math.round(api.p95_ms)} ms` : null} sub={api ? `${api.requests} requests, error rate ${isNo(api.error_rate) ? "No data" : pc(api.error_rate, 1)}` : "Server not read yet"} />
        <Big label="People in observed floods" value={tt?.people_exposed != null ? big(tt.people_exposed) : null} sub="Four mapped flood areas; elsewhere No data" />
        <Big label="Estimated recovery need" value={tt?.need_max != null ? `${inr(tt.need_min)} – ${inr(tt.need_max)}` : null} sub={ec?.need_share_of_gsdp_pct?.[1] != null ? `up to ${ec.need_share_of_gsdp_pct[1].toFixed(4)}% of state GSDP` : "Not a release decision"} small />
        <Big label="Flood layer" value="Terrain what-if" sub="Land at or below a chosen height. Not a forecast, no flow physics" tone="text-ink-100" />
      </Grid>
      <Section title="The ten metric layers" subtitle="Every layer is built from files that exist. A metric that was never computed stays “No data”. Click a layer to open all metrics.">
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-2.5">
          {(L?.layers || []).map((l) => {
            const have = l.metrics.filter((m) => !isNo(m.value)).length;
            return (
              <button key={l.id} type="button" onClick={() => goTo("metrics", l.id)} className="text-left rounded-lg border border-ink-700/60 bg-ink-850/60 hover:border-signal-teal/50 px-3.5 py-3 transition-colors">
                <p className="text-[12px] text-ink-400">Layer {l.id}</p>
                <p className="mt-0.5 text-[14px] text-white leading-snug">{l.name}</p>
                <div className="mt-2.5 flex items-center justify-between gap-2"><Pill tone={statusTone(l.status)}>{l.status}</Pill><span className="text-[12px] text-ink-400 tabular-nums">{l.status === "Live" ? "live" : `${have} of ${l.metrics.length}`}</span></div>
              </button>
            );
          })}
        </div>
      </Section>
      {(d.limits || []).length > 0 && <Note>{d.limits.join(" ")}</Note>}
    </div>
  );
}

// ---------------------------------------------------------------- Space and satellite (the DEM engine)
const SOURCES = [
  ["CartoDEM", "The 30 m height model being corrected", "Model input (raw height)"],
  ["ICESat-2 ATL08", "Laser heights used as the reference (labels), 2018 to 2023", "Labels only"],
  ["Sentinel-2", "Colour bands and indices (NDVI, EVI, NDWI, NDSI, BSI)", "Model inputs"],
  ["Sentinel-1", "Radar VV and VH", "Features, and the source of observed floods"],
  ["Copernicus GFM", "Observed flood extent, 20 m (Sentinel-1 based)", "Flood layers and exposure"],
  ["WorldPop, VIDA, WorldCover, OpenStreetMap", "People, buildings, cropland, rivers and facilities", "Exposure"],
];

export function SpaceView({ L }) {
  const d = L?.data || {}, dem = d.dem || {}, raw = dem.raw, ch = dem.chosen, cvr = dem.cv_raw, cvc = dem.cv_chosen, l3 = layerOf(L, 3);
  const rows = [
    { label: "Unseen strip (frozen test)", raw: raw?.rmse, corrected: ch?.rmse },
    { label: "Outer spatial CV", raw: cvr?.rmse, corrected: cvc?.rmse },
    { label: "Hills to plains", raw: mval(l3, "Hills to plains, raw"), corrected: mval(l3, "Hills to plains, corrected") },
    { label: "Plains to hills", raw: mval(l3, "Plains to hills, raw"), corrected: mval(l3, "Plains to hills, corrected") },
  ].filter((r) => !isNo(r.raw) || !isNo(r.corrected));
  const cands = (dem.candidates || []).map((r) => ({ ...r, chosen: r.technique === dem.selected }));
  const secs = d.seconds_per_fold || {};
  const boot = (dem.bootstrap?.rows || []).filter((r) => r.technique !== dem.bootstrap?.reference);
  const ex = d.extras || {};
  const STG = { frozen: "Unseen strip", cv: "Outer spatial CV", hills_to_plains: "Hills to plains", plains_to_hills: "Plains to hills" };
  const cov = (ex.coverage?.rows || []).filter((r) => r.technique === dem.selected).map((r) => ({ label: STG[r.stage] || r.stage, value: r.coverage, hw: r.mean_half_width, n: r.n }));
  const imp = ex.importance?.features || [];
  const terr = (ex.terrain || []).map((r) => ({ label: `${r.by}: ${r.class}`, n: r.n, raw: r.rmse_raw, corrected: r.rmse }));
  return (
    <div className="space-y-4">
      <Grid>
        <Big label="RMSE on the unseen strip" value={ch ? `${f2(ch.rmse)} m` : null} sub={raw ? `raw ${f2(raw.rmse)} m` : null} />
        <Big label="NMAD (robust spread)" value={ch ? `${f2(ch.nmad)} m` : null} sub={raw ? `raw ${f2(raw.nmad)} m` : null} />
        <Big label="90% error limit (LE90)" value={ch ? `${f2(ch.le90)} m` : null} sub={raw ? `raw ${f2(raw.le90)} m` : null} />
        <Big label="R squared" value={ch ? f3(ch.r2) : null} sub={raw ? `raw ${f3(raw.r2)}` : null} />
      </Grid>
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <ChartCard title="Height error before and after" subtitle="RMSE in metres. Lower is better. The unseen strip was never used for fitting, tuning or choosing the technique."
          legend={[{ label: "Raw CartoDEM", color: C.raw }, { label: "Corrected", color: C.good }]}
          columns={[{ key: "label", label: "Test" }, { key: "raw", label: "Raw (m)", right: true, fmt: f2 }, { key: "corrected", label: "Corrected (m)", right: true, fmt: f2 }]} rows={rows}>
          {rows.length ? <PairBars rows={rows} /> : <NoData />}
        </ChartCard>
        <ChartCard title="Is the gain real?" subtitle="Bootstrap 95% interval on the RMSE change against raw, with Holm-adjusted p. An interval that stays below 0 means the technique reliably beats raw."
          columns={[{ key: "label", label: "Technique" }, { key: "delta", label: "Change (m)", right: true, fmt: f2 }, { key: "lo", label: "Low", right: true, fmt: f2 }, { key: "hi", label: "High", right: true, fmt: f2 }, { key: "p", label: "p (Holm)", right: true, fmt: f3 }]}
          rows={boot.slice(0, 12).map((r) => ({ label: r.technique, delta: r.delta, lo: r.lo, hi: r.hi, p: r.p }))}>
          {boot.length ? <HBars rows={boot.slice(0, 12).map((r) => ({ label: r.technique, value: Math.abs(r.delta ?? 0) }))} fmt={(v) => `${f2(v)} m`} label="Size of change vs raw" /> : <NoData />}
        </ChartCard>
      </div>
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <ChartCard title="How big the errors are" subtitle="Share of unseen-strip points by size of the height error, raw against corrected. More points in the left groups is better."
          legend={[{ label: "Raw CartoDEM", color: C.raw }, { label: "Corrected", color: C.good }]}
          columns={[{ key: "label", label: "Error size" }, { key: "raw", label: "Raw", right: true, fmt: (v) => pc(v, 1) }, { key: "corrected", label: "Corrected", right: true, fmt: (v) => pc(v, 1) }]}
          rows={ex.hist ? ex.hist.labels.map((l, i) => ({ label: l, raw: ex.hist.raw[i], corrected: ex.hist.corrected[i] })) : []}
          footnote={ex.hist ? `Within 2 m: raw ${pc(ex.hist.within_2m.raw, 1)}, corrected ${pc(ex.hist.within_2m.corrected, 1)} (${num(ex.hist.n)} points, ${ex.hist.technique}).` : null}>
          {ex.hist ? <BinsChart labels={ex.hist.labels} raw={ex.hist.raw} corrected={ex.hist.corrected} /> : <NoData why="needs data/final/maths/predictions.parquet from scripts/run_maths_evaluation.py" />}
        </ChartCard>
        <ChartCard title="Error by slope and canopy" subtitle="RMSE in metres on the unseen strip by terrain class. Where the correction helps most and least."
          legend={[{ label: "Raw CartoDEM", color: C.raw }, { label: "Corrected", color: C.good }]}
          columns={[{ key: "label", label: "Class" }, { key: "n", label: "Points", right: true, fmt: (v) => num(v) }, { key: "raw", label: "Raw (m)", right: true, fmt: f2 }, { key: "corrected", label: "Corrected (m)", right: true, fmt: f2 }]}
          rows={terr}>
          {terr.length ? <PairBars rows={terr} /> : <NoData why="needs terrain_breakdown.csv from the evaluation run" />}
        </ChartCard>
      </div>
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <ChartCard title="How often the true height falls inside the band" subtitle="Share of points whose laser height lies inside the model's 90% interval, by test. The dashed line is the 90% target."
          columns={[{ key: "label", label: "Test" }, { key: "coverage", label: "Inside the band", right: true, fmt: (v) => pc(v, 1) }, { key: "hw", label: "Mean half-width (m)", right: true, fmt: f2 }, { key: "n", label: "Points", right: true, fmt: (v) => num(v) }]}
          rows={cov.map((r) => ({ label: r.label, coverage: r.value, hw: r.hw, n: r.n }))}>
          {cov.length ? <CoverageBars rows={cov.map((r) => ({ label: r.label, value: r.value }))} target={ex.coverage?.target ?? 0.9} /> : <NoData why="needs interval_coverage.csv from the evaluation run" />}
        </ChartCard>
        <ChartCard title="What the model looks at" subtitle="Mean absolute pull of each input on the height correction, from the fitted ridge stage. Bigger bar, bigger effect."
          columns={[{ key: "label", label: "Input" }, { key: "value", label: "Mean |contribution| (m)", right: true, fmt: f3 }]} rows={imp.map((r) => ({ label: r.name, value: r.value }))}>
          {imp.length ? <HBars rows={imp.map((r) => ({ label: r.name, value: r.value }))} fmt={(v) => f3(v)} label="Mean absolute contribution of each input" /> : <NoData why="needs the fitted model with global_importance (scripts/train_final_maths.py)" />}
        </ChartCard>
      </div>
      <Section title="Unseen-strip scores for every technique" subtitle="One scoring on the frozen strip. The chosen technique is marked. Time is the mean fit time per fold.">
        <DataTable dense columns={[{ key: "technique", label: "Technique", fmt: (v, r) => (r.chosen ? `${v}  (chosen)` : v) }, { key: "rmse", label: "RMSE", right: true, fmt: f2 }, { key: "red", label: "Reduction %", right: true, fmt: (v) => f2(v) }, { key: "nmad", label: "NMAD", right: true, fmt: f2 },
          { key: "le90", label: "LE90", right: true, fmt: f2 }, { key: "r2", label: "R²", right: true, fmt: f3 }, { key: "t", label: "Fit s / fold", right: true, fmt: (_, r) => (secs[r.technique] != null ? num(secs[r.technique], 1) : null) }]} rows={cands} />
      </Section>
      <Section title="Satellite and reference data" subtitle="Fixed text for orientation, not read from a file.">
        <DataTable dense columns={[{ key: "0", label: "Source" }, { key: "1", label: "Used for" }, { key: "2", label: "In this system" }]} rows={SOURCES.map((s) => ({ 0: s[0], 1: s[1], 2: s[2] }))} />
      </Section>
      <Section title="Label year" subtitle="ICESat-2 laser rows by acquisition year. These are the reference heights the model learns from.">
        {ex.label_years ? <DataTable dense columns={[{ key: "year", label: "Label year" }, { key: "rows", label: "Rows", right: true, fmt: (v) => num(v) }, { key: "imagery_year", label: "Imagery year used" }]} rows={ex.label_years.rows} /> : <NoData why="source_year is not in the golden table" />}
        {ex.label_years && !ex.label_years.imagery_column && <p className="mt-3 text-[12.5px] text-ink-400">The golden table has no imagery-year column, so the imagery year is No data rather than guessed.</p>}
      </Section>
      <Note>Study area: Tamil Nadu (8.0 to 13.6 N, 76.2 to 80.4 E), the Western Ghats hills and the east-coast plains. The corrected DEM is not claimed to improve flood prediction.</Note>
    </div>
  );
}

// ---------------------------------------------------------------- Analyst
export function AnalystView({ L }) {
  const sdg = L?.data?.sdg, st = L?.data?.sdg_terrain;
  if (!sdg) return <Note>No SDG tables were found, so there is nothing to show. Run the SDG build (see the app guide) and press Refresh.</Note>;
  const t = sdg.totals, ec = sdg.economics, a = st?.accuracy, fy = L?.data?.extras?.flood_years;
  return (
    <div className="space-y-4">
      <p className="text-[12.5px] text-ink-400">{sdg.districts_with_flood_data} of {sdg.districts_total} districts have flood data (inside the four mapped flood areas) and are included. The rest are No data, not zero.</p>
      <Grid>
        <Big label="People inside observed floods (ever flooded)" value={big(t.people_exposed)} sub={t.district_pop ? `${pc(t.people_exposed / t.district_pop, 1)} of people in these districts` : null} />
        <Big label="Cropland inside observed floods" value={t.cropland_ha_exposed == null ? null : `${num(t.cropland_ha_exposed / 1000, 1)} k ha`} sub={t.district_cropland_ha ? `${pc(t.cropland_ha_exposed / t.district_cropland_ha, 1)} of district cropland` : null} />
        <Big label="Households (est.)" value={t.households_min == null ? null : `${big(t.households_min)} – ${big(t.households_max)}`} sub={`people ÷ ${ec?.household_size ?? 3.9}`} small />
        <Big label="Buildings inside observed floods" value={null} sub="Building footprints are read in the place chain only, so no district total is shown" />
      </Grid>
      {fy && (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
          <ChartCard title="Tamil Nadu: cropland in observed floods by year" subtitle="Hectares under flood each year, seen by Sentinel-1 radar. Upper bound counts every flagged scene; the conservative line drops flagged scenes."
            legend={[{ label: "Upper bound", color: C.good }, { label: "Conservative", color: C.second }]}
            columns={[{ key: "y", label: "Year" }, { key: "u", label: "Upper (ha)", right: true, fmt: (v) => num(v) }, { key: "c", label: "Conservative (ha)", right: true, fmt: (v) => num(v) }]} rows={fy.years.map((y, i) => ({ y, u: fy.crop_ha_upper[i], c: fy.crop_ha_lower[i] }))}>
            <LineSeries xs={fy.years} series={[{ name: "Upper", color: C.good, values: fy.crop_ha_upper }, { name: "Conservative", color: C.second, values: fy.crop_ha_lower }]} fmt={(v) => big(v)} label="Cropland in observed floods by year" />
          </ChartCard>
          <ChartCard title="Tamil Nadu: people in observed floods by year" subtitle="People living on land the radar saw under water that year (WorldPop 2020, modelled)."
            legend={[{ label: "Upper bound", color: C.good }, { label: "Conservative", color: C.second }]}
            columns={[{ key: "y", label: "Year" }, { key: "u", label: "Upper", right: true, fmt: (v) => num(v) }, { key: "c", label: "Conservative", right: true, fmt: (v) => num(v) }]} rows={fy.years.map((y, i) => ({ y, u: fy.people_upper[i], c: fy.people_lower[i] }))}>
            <LineSeries xs={fy.years} series={[{ name: "Upper", color: C.good, values: fy.people_upper }, { name: "Conservative", color: C.second, values: fy.people_lower }]} fmt={(v) => big(v)} label="People in observed floods by year" />
          </ChartCard>
        </div>
      )}
      <Section title="Districts with the most people in observed floods" subtitle="Ever-flooded footprint. Districts with flood data only.">
        <DataTable dense columns={[{ key: "district", label: "District" }, { key: "people_exposed", label: "People", right: true, fmt: (v) => num(v) }, { key: "cropland_ha_exposed", label: "Cropland (ha)", right: true, fmt: (v) => num(v) },
          { key: "need", label: "Estimated need (INR)", right: true, fmt: (_, r) => (r.need_max == null ? null : `${inr(r.need_min)} – ${inr(r.need_max)}`) }, { key: "coverage", label: "Flood data covers", right: true, fmt: (v) => pc(v, 0) }]} rows={sdg.top_districts} />
      </Section>
      <Section title="Does the corrected DEM change the low-lying land call?" subtitle="Land at or below the chosen height, raw and corrected DEM against the ICESat-2 laser height, on the unseen strip.">
        {a ? (
          <>
            <Grid cols="sm:grid-cols-2 xl:grid-cols-4">
              <Big label={`Low-lying land at or below ${st.threshold_m} m (corrected)`} value={st.state?.low_km2_cor == null ? null : `${num(st.state.low_km2_cor)} km²`} sub={st.state?.low_km2_raw == null ? null : `raw DEM says ${num(st.state.low_km2_raw)} km²`} />
              <Big label="F1, raw DEM" value={f2(a.raw?.f1)} /><Big label="F1, corrected DEM" value={f2(a.cor?.f1)} />
              <Big label="Unseen-strip land points" value={num(a.n)} sub="scored against the laser" />
            </Grid>
            <p className="mt-3 text-[13px] text-ink-300 leading-relaxed">F1 combines misses and false alarms; 1.00 is perfect. Precision-recall curves, ROC-AUC and calibration were not computed.</p>
          </>
        ) : <NoData />}
      </Section>
      <Note tone="teal">Observed flood exposure comes from Copernicus GFM (Sentinel-1 radar). It is weak under dense vegetation, in cities and on flat sand, so real flooding is probably higher there (Chennai city shows 0 people although it flooded in 2015, 2021 and 2023). Population is a 2020 modelled snapshot; cropland is WorldCover class 40 (no crop type, no yield).</Note>
    </div>
  );
}

// ---------------------------------------------------------------- Fintech and policy
const statusTag = (s) => { const t = String(s || "").toLowerCase(); return t === "documented" || t === "official" ? "green" : t === "reported" || t === "derived" ? "amber" : "red"; };

export function FintechView({ L }) {
  const sdg = L?.data?.sdg, d = L?.data || {};
  if (!sdg) return <Note>No recovery-need table was found, so there is nothing to show here.</Note>;
  const t = sdg.totals, ec = sdg.economics, A = sdg.assumptions?.norms || {}, E = sdg.assumptions?.economy || {};
  const fyn = d.extras?.flood_years;
  const upMax = fyn ? Math.max(...fyn.need_high_upper.filter((v) => v != null), 0) : null, loMax = fyn ? Math.max(...fyn.need_high_lower.filter((v) => v != null), 0) : null;
  const top5 = sdg.top_districts.slice(0, 5).reduce((s, r) => s + (r.need_max || 0), 0);
  const conc = t.need_max ? top5 / t.need_max : null;
  const rows = [
    { k: "Relief cash per household (low)", v: A.relief_cash_low_per_household ? `INR ${num(A.relief_cash_low_per_household.value)}` : null, src: A.relief_cash_low_per_household?.source, st: A.relief_cash_low_per_household?.status },
    { k: "Relief cash per household (high)", v: A.relief_cash_per_household ? `INR ${num(A.relief_cash_per_household.value)}` : null, src: A.relief_cash_per_household?.source, st: A.relief_cash_per_household?.status },
    { k: "Crop input subsidy per ha", v: A.crop_loss_per_ha ? `INR ${num(A.crop_loss_per_ha.low?.value)} to ${num(A.crop_loss_per_ha.high?.value)}` : null, src: A.crop_loss_per_ha?.low?.source, st: A.crop_loss_per_ha?.low?.status },
    { k: "Household size", v: A.household_size ? num(A.household_size.low, 2) : null, src: A.household_size?.source, st: A.household_size?.status },
    { k: "State GSDP 2024-25 (constant prices)", v: E.macro?.gsdp_2024_25_constant ? inr(E.macro.gsdp_2024_25_constant.value_inr_crore * 1e7) : null, src: E.macro?.gsdp_2024_25_constant?.source, st: E.macro?.gsdp_2024_25_constant?.status },
    { k: "Monthly spend per person, rural", v: E.micro?.mpce_rural_2023_24 ? `INR ${num(E.micro.mpce_rural_2023_24.value_inr)}` : null, src: E.micro?.mpce_rural_2023_24?.source, st: E.micro?.mpce_rural_2023_24?.status },
  ];
  return (
    <div className="space-y-4">
      <Note tone="amber"><b>Estimated recovery need, not a release decision.</b> These are observed flood exposure multiplied by documented unit costs. They are not forecasts, not damage or loss estimates, and not an inflation model. Nothing here authorises any release of funds.</Note>
      <Grid cols="sm:grid-cols-2 xl:grid-cols-4">
        <Big label="Relief cash" value={t.relief_cash_max == null ? null : `${inr(t.relief_cash_min)} – ${inr(t.relief_cash_max)}`} sub="INR 2,000 to 6,000 per household" small />
        <Big label="Crop input subsidy" value={t.crop_max == null ? null : `${inr(t.crop_min)} – ${inr(t.crop_max)}`} sub="INR 3,000 to 20,000 per ha, a ceiling" small />
        <Big label="Total need" value={t.need_max == null ? null : `${inr(t.need_min)} – ${inr(t.need_max)}`} sub="low – high unit-cost range" small />
        <Big label="Concentration: top 5 districts" value={pc(conc, 0)} sub="share of the high figure" />
      </Grid>
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <Section title="Micro economics" subtitle="What the need means for one household (MoSPI HCES 2023-24 spending times census household size).">
          <KeyVals rows={[["Rural household spend per month", ec?.household_monthly_spend_rural ? inr(ec.household_monthly_spend_rural) : null],
            ["Urban household spend per month", ec?.household_monthly_spend_urban ? inr(ec.household_monthly_spend_urban) : null],
            ["Relief cash as months of rural spend (low to high)", ec?.relief_months_of_rural_spend != null ? `up to ${num(ec.relief_months_of_rural_spend, 2)}` : null],
            ["Need per exposed person", ec?.need_per_exposed_person?.[1] != null ? `${inr(ec.need_per_exposed_person[0])} – ${inr(ec.need_per_exposed_person[1])}` : null]]} />
        </Section>
        <Section title="Macro economics" subtitle="What the need means for the state. Constant-price GSDP, as reported from the MoSPI release.">
          <KeyVals rows={[["State GSDP (constant prices)", ec?.gsdp_inr ? inr(ec.gsdp_inr) : null],
            ["Need as share of GSDP", ec?.need_share_of_gsdp_pct?.[1] != null ? `${ec.need_share_of_gsdp_pct[0]?.toFixed(4)}% to ${ec.need_share_of_gsdp_pct[1].toFixed(4)}%` : null],
            ["Per-capita income (constant prices)", ec?.per_capita_income ? `INR ${num(ec.per_capita_income)}` : null],
            ["Exposed people, share of state", ec?.exposed_people_share_of_state_pct != null ? `${ec.exposed_people_share_of_state_pct.toFixed(3)}%` : null]]} />
        </Section>
      </div>
      {fyn && (
        <ChartCard title="Estimated recovery need by flood year" subtitle="High end of the unit-cost range, per year of observed floods. Upper bound counts every flagged scene; conservative drops them."
          legend={[{ label: "Upper bound", color: C.good }, { label: "Conservative", color: C.second }]}
          columns={[{ key: "y", label: "Year" }, { key: "u", label: "Upper, high (INR)", right: true, fmt: (v) => inr(v) }, { key: "c", label: "Conservative, high (INR)", right: true, fmt: (v) => inr(v) }]} rows={fyn.years.map((y, i) => ({ y, u: fyn.need_high_upper[i], c: fyn.need_high_lower[i] }))}>
          <LineSeries xs={fyn.years} series={[{ name: "Upper", color: C.good, values: fyn.need_high_upper }, { name: "Conservative", color: C.second, values: fyn.need_high_lower }]} fmt={(v) => `${num(v / 1e7, 0)} cr`} label="Estimated recovery need by flood year" />
        </ChartCard>
      )}
      <Section title="Where the need is concentrated" subtitle="High end of the unit-cost range, ever-flooded footprint.">
        <HBars fmt={(v) => `${num(v / 1e7, 1)} cr`} rows={sdg.top_districts.map((r) => ({ label: r.district, value: r.need_max || 0 }))} label="Estimated recovery need by district" />
      </Section>
      <Section title="Policy-relevant measures this data supports" subtitle="Only measures the files can support. Anything else stays No data.">
        <DataTable dense columns={[{ key: "m", label: "Measure" }, { key: "v", label: "Value" }, { key: "b", label: "Basis" }]} rows={[
          { m: "Agricultural exposure (cropland in observed floods)", v: t.cropland_ha_exposed == null ? null : `${num(t.cropland_ha_exposed)} ha`, b: "WorldCover class 40 inside the GFM footprint, not yield loss" },
          { m: "People exposed", v: t.people_exposed == null ? null : num(t.people_exposed), b: "WorldPop 2020 inside the GFM footprint, not casualties" },
          { m: "Scenario sensitivity (upper against conservative)", v: upMax && loMax ? `${num(upMax / loMax, 2)}x between bounds` : null, b: "Worst flood year, high end of the unit-cost range" },
          { m: "Production disruption, price or inflation link", v: null, b: "Not modelled" },
        ]} />
      </Section>
      <Section title="Assumptions behind the money figures" subtitle="Each value carries its source and how firm it is.">
        <DataTable dense columns={[{ key: "k", label: "Assumption" }, { key: "v", label: "Value" }, { key: "src", label: "Source" }, { key: "st", label: "Status", fmt: (v) => (v ? <Pill tone={statusTag(v)}>{String(v)}</Pill> : null) }]} rows={rows} />
        <p className="mt-3 text-[12.5px] text-ink-400 leading-relaxed">House damage is not added: no Tamil Nadu per-unit house rate was found. Crop subsidy applies only where crop loss is 33% or more, so the crop line is a ceiling. No current-price GSDP figure was found, so the constant-price figure is used and labelled.</p>
      </Section>
      <Section title="Audit trail" subtitle="What a reviewer needs to reproduce these numbers.">
        <KeyVals rows={[["Model version", mval(layerOf(L, 10), "Model version")], ["Golden table rows", mval(layerOf(L, 10), "Rows in the current") != null ? num(mval(layerOf(L, 10), "Rows in the current")) : null],
          ["Dataset version (SHA-256)", mval(layerOf(L, 10), "Dataset version")], ["SDG tables built", d.sdg_terrain?.built_utc ? when(d.sdg_terrain.built_utc) : null], ["Assumptions file", "config/sdg_norms.yaml, config/sdg_economy.yaml"]]} />
      </Section>
      <Section title="Model and data risk, in plain words">
        <ul className="space-y-2.5 text-[13.5px] text-ink-200 leading-relaxed list-disc pl-5">
          <li>Flood exposure is only known inside four mapped areas. A district outside them is No data, not zero, so the state total is a floor, not a ceiling.</li>
          <li>The money figures use observed floods, so they do not depend on the DEM correction. The correction matters for the terrain what-if only.</li>
          <li>Radar misses flooding in cities, under dense vegetation and on flat sand, so exposure there is probably higher.</li>
          <li>Several figures are reported rather than official (see the status column).</li>
        </ul>
      </Section>
    </div>
  );
}

// ---------------------------------------------------------------- All metrics
export function MetricsView({ L, open }) {
  const [sel, setSel] = useState(open || 1);
  const layers = L?.layers || [];
  const lay = layers.find((l) => l.id === sel) || layers[0];
  return (
    <div className="grid grid-cols-1 lg:grid-cols-[16rem_1fr] gap-4">
      <nav aria-label="Metric layers" className="flex lg:flex-col gap-1.5 overflow-x-auto">
        {layers.map((l) => (
          <button key={l.id} type="button" onClick={() => setSel(l.id)} aria-current={lay?.id === l.id}
            className={`shrink-0 text-left rounded-lg border px-3 py-2 text-[13.5px] transition-colors ${lay?.id === l.id ? "border-signal-teal/60 bg-signal-teal/10 text-ink-100" : "border-ink-700/60 text-ink-300 hover:text-white"}`}>
            <span className="text-ink-500 mr-2 tabular-nums">{l.id}</span>{l.name}</button>))}
      </nav>
      {lay ? (
        <Section title={`Layer ${lay.id}: ${lay.name}`} subtitle={lay.note} right={<Pill tone={statusTone(lay.status)}>{lay.status}</Pill>}>
          <DataTable columns={[{ key: "label", label: "Metric" }, { key: "v", label: "Value", fmt: (_, r) => fmtMetric(r) }, { key: "note", label: "Note", fmt: (v) => v || "" }]} rows={lay.metrics} />
        </Section>
      ) : <NoData />}
    </div>
  );
}

export function SystemView({ health, pipeline, history }) {
  const h = health, host = h?.host, sv = h?.server, api = h?.api;
  const memUsed = host?.mem_total_gb ? (1 - host.mem_free_gb / host.mem_total_gb) * 100 : null;
  const diskUsed = host?.disk ? (1 - host.disk.free_gb / host.disk.total_gb) * 100 : null;
  const ser = (k) => history.map((x) => x[k]);
  return (
    <div className="space-y-4">
      <Grid cols="sm:grid-cols-3">
        <Meter label="CPU" value={host?.cpu_percent} sub={host ? `${host.cpus} logical processors` : null} />
        <Meter label="Memory in use" value={memUsed} sub={host?.mem_total_gb ? `${host.mem_free_gb} GB free of ${host.mem_total_gb} GB` : "install psutil for memory readings"} />
        <Meter label="Disk in use (project drive)" value={diskUsed} sub={host?.disk ? `${host.disk.free_gb} GB free of ${host.disk.total_gb} GB` : null} />
      </Grid>
      <Grid cols="sm:grid-cols-2 xl:grid-cols-4">
        <Big label="API latency p50 / p95 / p99" value={api && !isNo(api.p50_ms) ? `${Math.round(api.p50_ms)} / ${Math.round(api.p95_ms)} / ${Math.round(api.p99_ms)} ms` : null} sub={api ? `${api.requests} requests in the last ${Math.round(api.window_s / 60)} min` : null} small><div className="mt-2"><Spark values={ser("p95")} label="p95 latency, recent" /></div></Big>
        <Big label="Server error rate (5xx)" value={api ? (isNo(api.error_rate) ? "No requests yet" : pc(api.error_rate, 1)) : null} sub="monitoring calls are not counted" />
        <Big label="Server process" value={sv ? (sv.rss_mb ? `${sv.rss_mb} MB` : "Running") : null} sub={sv ? `up ${Math.floor(sv.uptime_s / 60)} min, pid ${sv.pid}` : null}><div className="mt-2"><Spark values={ser("cpu")} color={C.second} label="CPU, recent" /></div></Big>
        <Big label="Last reading" value={h ? when(h.time) : null} sub="refreshes every 5 seconds while this tab is open" small />
      </Grid>
      <Section title="Services" subtitle="What this build runs on. The Maths build is one Python server, with no gateway, database or cache in front of it.">
        <ul className="divide-y divide-ink-800/80">
          {(h?.services || []).map((c) => (
            <li key={c.name} className="flex items-center justify-between gap-3 py-2.5 text-[13.5px]"><span className="text-ink-100">{c.name}</span>
              <span className="flex items-center gap-3 text-right"><span className="text-[12.5px] text-ink-400">{c.detail}</span><Pill tone={c.ok ? "green" : "amber"}>{c.ok ? "Running" : "Missing"}</Pill></span></li>))}
          {!h && <li className="py-3"><NoData /></li>}
        </ul>
      </Section>
      <Section title="What the app needs" subtitle="Green = present. Amber = the page that uses it shows its instruction instead of numbers.">
        <ul className="divide-y divide-ink-800/80">
          {(h?.checks || []).map((c) => (
            <li key={c.name} className="flex items-center justify-between gap-3 py-2.5 text-[13.5px]"><span className="text-ink-100">{c.name}</span>
              <span className="flex items-center gap-3 text-right"><span className="text-[12.5px] text-ink-400">{c.detail}</span><Pill tone={c.ok ? "green" : "amber"}>{c.ok ? "Present" : "Missing"}</Pill></span></li>))}
          {!h && <li className="py-3"><NoData /></li>}
        </ul>
      </Section>
      <Section title="Pipeline" subtitle={pipeline?.note || "Newest file change in each folder."}>
        <KeyVals rows={(pipeline?.stages || []).map((s) => [s.name, when(s.newest)])} />
      </Section>
    </div>
  );
}

// ---------------------------------------------------------------- Data and lineage
export function ProvenanceView({ quality, lineage }) {
  return (
    <div className="space-y-4">
      <Section title="Golden dataset checks" subtitle="Run on the file itself each time this tab is refreshed.">
        {quality ? (
          <ul className="divide-y divide-ink-800/80">
            {quality.checks.map((c) => (
              <li key={c.name} className="flex items-center justify-between gap-3 py-2.5 text-[13.5px]"><span className="text-ink-100">{c.name}</span>
                <span className="flex items-center gap-3 text-right"><span className="text-[12.5px] text-ink-400">{c.detail}</span><Pill tone={c.ok ? "green" : "amber"}>{c.ok ? "Pass" : "Check"}</Pill></span></li>))}
          </ul>
        ) : <NoData />}
      </Section>
      <Section title="Tables checked" subtitle="Size and completeness read from the file footer.">
        {quality?.tables?.length ? <DataTable dense columns={[{ key: "table", label: "Table" }, { key: "rows", label: "Rows", right: true, fmt: (v) => num(v) }, { key: "columns", label: "Columns", right: true }, { key: "cells_filled", label: "Cells filled", right: true, fmt: (v) => pc(v, 2) }, { key: "duplicates", label: "Duplicates", right: true }]} rows={quality.tables} /> : <NoData />}
      </Section>
      <Section title="Lineage" subtitle="Where each result comes from, step by step. Recorded means a file or version exists for it.">
        {lineage?.cards?.length ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            {lineage.cards.map((c) => (
              <div key={c.k} className="rounded-lg border border-ink-700/60 bg-ink-850/60 px-3.5 py-3">
                <div className="flex items-center justify-between gap-2"><p className="text-[13.5px] text-white">{c.k}</p><Pill tone={c.ok ? "green" : "grey"}>{c.ok ? "Recorded" : "Not recorded"}</Pill></div>
                <p className="mt-1.5 text-[12.5px] text-ink-100 break-all">{c.v || <NoData />}</p>
                {c.d && <p className="mt-0.5 text-[12px] text-ink-400">{c.d}</p>}
              </div>))}
          </div>
        ) : <NoData />}
      </Section>
      <Section title="File fingerprints" subtitle={lineage?.note || "SHA-256 of the files the results stand on."}>
        {lineage?.files?.length ? <DataTable dense columns={[{ key: "path", label: "File" }, { key: "size_mb", label: "MB", right: true, fmt: (v) => num(v, 1) }, { key: "modified", label: "Modified", fmt: when }, { key: "sha256_16", label: "SHA-256 (first 16)" }]} rows={lineage.files} /> : <NoData />}
      </Section>
    </div>
  );
}
