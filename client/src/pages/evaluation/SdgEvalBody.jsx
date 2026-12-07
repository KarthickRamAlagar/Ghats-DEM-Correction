import { useEffect, useState } from "react";
import { Card, Stat, Note, Table, f2, f3 } from "./ui";
import { fetchTerrainSummary, fetchSdgSummary, fetchSdgMeta, fmtInt, fmtMoney, fmtRange, fmtDec, NO_DATA } from "../../lib/sdgApi";

const pct1 = (v) => (v == null || Number.isNaN(v) ? "-" : `${(v * 100).toFixed(1)}%`);

// SDG evaluation in the same layout as the DEM sections: stats row, tables, honest notes. Every number comes from the stored SDG files.
export default function SdgEvalBody() {
  const [t, setT] = useState(null), [s, setS] = useState(null), [m, setM] = useState(null);
  const [err, setErr] = useState({});
  useEffect(() => {
    fetchTerrainSummary().then(setT).catch((e) => setErr((o) => ({ ...o, t: String(e.message || e) })));
    fetchSdgSummary().then(setS).catch((e) => setErr((o) => ({ ...o, s: String(e.message || e) })));
    fetchSdgMeta().then(setM).catch(() => {});
  }, []);
  const thr = t?.default_threshold_m, st = t?.state?.find((x) => x.threshold_m === thr), ac = t?.accuracy?.rows?.find((x) => x.threshold_m === thr);
  const tot = s?.totals;
  return (
    <div className="space-y-4">
      <Card title="1. Does the correction change the low-lying land call?" subtitle="Land at or below a chosen height above sea level, called from the raw and from the corrected DEM, and scored against the ICESat-2 laser height on the frozen strip (ground the model never saw).">
        {err.t && <Note>{err.t}</Note>}
        {t && (
          <>
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              <Stat label={`F1 at or below ${thr} m, raw`} value={f2(ac?.raw?.f1)} sub="1.00 is perfect" />
              <Stat label="F1, corrected" value={f2(ac?.cor?.f1)} sub={`${fmtInt(t.accuracy?.n_frozen_land)} unseen-strip land points`} tone="text-signal-teal" />
              <Stat label="Low-lying land, corrected" value={st?.low_km2_cor == null ? NO_DATA : `${fmtInt(st.low_km2_cor)} km²`} sub={st?.low_km2_raw == null ? "" : `raw ${fmtInt(st.low_km2_raw)} km²`} />
              <Stat label="Height datum offset" value={t.datum ? `${f2(t.datum.mean_offset_m)} m` : NO_DATA} sub="golden heights sit below Copernicus" />
            </div>
            <div className="mt-5">
              <Table cols={[
                { key: "threshold_m", label: "Height (m)", left: true, fmt: (v) => `<= ${v}` },
                { key: "share_ref", label: "Laser: share low", fmt: pct1 }, { key: "raw_share", label: "Raw: share low", fmt: pct1 }, { key: "cor_share", label: "Corrected: share low", fmt: pct1 },
                { key: "raw_f1", label: "F1 raw", fmt: f2 }, { key: "cor_f1", label: "F1 corrected", fmt: f2 }, { key: "raw_fn", label: "Missed raw", fmt: (v) => fmtInt(v) }, { key: "cor_fn", label: "Missed corrected", fmt: (v) => fmtInt(v) },
              ]} rows={(t.accuracy?.rows || []).map((r) => ({ ...r, raw_share: r.raw?.share, cor_share: r.cor?.share, raw_f1: r.raw?.f1, cor_f1: r.cor?.f1, raw_fn: r.raw?.fn, cor_fn: r.cor?.fn }))} highlight={(r) => (r.threshold_m === thr ? "win" : null)} />
            </div>
            <p className="mt-3 text-[12.5px] text-ink-400">Missed = laser says low, the DEM says not low. Scored on frozen-strip land points only, one band of latitude, not every district. Precision-recall curves, ROC-AUC and calibration were not computed.</p>
          </>
        )}
      </Card>

      <Card title="2. Observed flood exposure and recovery need" subtitle="Copernicus GFM radar footprints for four mapped areas, with WorldPop people and WorldCover cropland. Exposure, not casualties or damage. This part does not depend on the DEM correction.">
        {err.s && <Note>{err.s}</Note>}
        {tot && (
          <>
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              <Stat label="Districts with flood data" value={`${s.districts_total - s.districts_left_out} of ${s.districts_total}`} sub="others are No data, not zero" />
              <Stat label="People in observed floods" value={fmtInt(tot.people_exposed)} sub={tot.district_pop ? `${((100 * tot.people_exposed) / tot.district_pop).toFixed(1)}% of these districts` : ""} />
              <Stat label="Cropland in observed floods" value={`${fmtInt(tot.cropland_ha_exposed)} ha`} sub="ESA WorldCover 2021" />
              <Stat label="Recovery need" value={fmtRange(tot.need_min, tot.need_max, fmtMoney)} sub="not a release decision" />
            </div>
            <div className="mt-5">
              <Table cols={[{ key: "area", label: "Mapped flood area", left: true }, { key: "flooded", label: "Seen flooded (km²)", fmt: (v) => fmtInt(v) }, { key: "mapped", label: "Mapped (km²)", fmt: (v) => fmtInt(v) }, { key: "share", label: "Share", fmt: pct1 }]}
                rows={Object.entries(s.boxes || {}).map(([k, v]) => ({ area: k.replace(/_/g, " "), flooded: v.flooded_km2, mapped: v.area_km2, share: v.area_km2 ? v.flooded_km2 / v.area_km2 : null }))} />
            </div>
          </>
        )}
      </Card>

      <Card title="3. Micro and macro economics" subtitle="Scale only. The need is set beside household spending (micro) and state output (macro). Sources are on the SDG page, Assumptions tab.">
        {s?.economics && (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <Stat label="Rural household spend / month" value={fmtMoney(s.economics.household_monthly_spend_rural)} sub="MoSPI HCES 2023-24 × 3.9" />
            <Stat label="Relief cash as months of spend" value={s.economics.relief_months_of_rural_spend == null ? NO_DATA : `up to ${fmtDec(s.economics.relief_months_of_rural_spend, 2)}`} />
            <Stat label="Need as share of state GSDP" value={s.economics.need_share_of_gsdp_pct?.[1] == null ? NO_DATA : `${fmtDec(s.economics.need_share_of_gsdp_pct[0], 4)}% to ${fmtDec(s.economics.need_share_of_gsdp_pct[1], 4)}%`} sub="constant-price GSDP" />
            <Stat label="Exposed people, share of state" value={s.economics.exposed_people_share_of_state_pct == null ? NO_DATA : `${fmtDec(s.economics.exposed_people_share_of_state_pct, 3)}%`} />
          </div>
        )}
      </Card>

      <Card title="4. Maths versus ML on the SDG layer" subtitle="Same layout as the DEM comparison. No head-to-head number is shown unless the ML arm was actually run on the same rows.">
        <Table cols={[{ key: "what", label: "Measure", left: true }, { key: "maths", label: "Maths engine" }, { key: "ml", label: "ML engine" }]} rows={[
          { what: `F1 of the low-lying call at ${thr ?? "-"} m`, maths: ac?.cor?.f1 == null ? NO_DATA : f2(ac.cor.f1), ml: NO_DATA },
          { what: "Observed-flood exposure (people, cropland)", maths: tot ? "Same GFM data" : NO_DATA, ml: "Same GFM data: not a DEM difference" },
          { what: "Recovery need", maths: tot ? fmtRange(tot.need_min, tot.need_max, fmtMoney) : NO_DATA, ml: NO_DATA },
        ]} />
        <div className="mt-4"><Note tone="teal">The ML SDG engine was built for India and the southern plains of Nepal, with a HAND river-rise scenario. It has not been run over Tamil Nadu, so there is no ML number for these rows and none is made up. Exposure and money come from observed floods and unit costs, which do not change with the DEM, so the two engines can only differ on the terrain what-if. To fill the ML column, the ML-corrected tiles must be run through the same what-if.</Note></div>
      </Card>

      {m?.limitations && (
        <Card title="What these numbers do not tell you">
          <ul className="list-disc pl-5 space-y-1.5 text-[13.5px] text-ink-200 leading-relaxed">{m.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>
        </Card>
      )}
    </div>
  );
}
