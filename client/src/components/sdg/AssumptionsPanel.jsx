import { fmtMoney } from "../../lib/sdgApi";
import { Banner, Section, DataTable } from "./Ui";

const STATUS = { documented: "Official order", official: "Official release", reported: "Reported in news", derived: "Computed here", approximate: "Read off a chart", assumption: "Our assumption" };

// Every unit cost and context figure, with its source and how firm it is. Nothing is hidden.
export default function AssumptionsPanel({ meta }) {
  const a = meta.assumptions, e = meta.economy;
  const rows = [
    ["Relief cash per household (low)", fmtMoney(a.relief_cash_per_household.low.value), a.relief_cash_per_household.low.status, a.relief_cash_per_household.low.source],
    ["Relief cash per household (high)", fmtMoney(a.relief_cash_per_household.high.value), a.relief_cash_per_household.high.status, a.relief_cash_per_household.high.source],
    ["Crop input subsidy per ha (low)", fmtMoney(a.crop_loss_per_ha.low.value), a.crop_loss_per_ha.low.status, a.crop_loss_per_ha.low.source],
    ["Crop input subsidy per ha (high)", fmtMoney(a.crop_loss_per_ha.high.value), a.crop_loss_per_ha.high.status, a.crop_loss_per_ha.high.source],
    ["Household size", String(a.household_size.low), a.household_size.status, a.household_size.source],
    ["State GSDP 2024-25 (constant prices)", fmtMoney(e.macro.gsdp_2024_25_constant.value_inr_crore * 1e7), e.macro.gsdp_2024_25_constant.status, e.macro.gsdp_2024_25_constant.source],
    ["Per-capita income (constant prices)", `₹${e.macro.per_capita_income_2024_25_constant.value_inr.toLocaleString("en-IN")}`, e.macro.per_capita_income_2024_25_constant.status, e.macro.per_capita_income_2024_25_constant.source],
    ["Monthly spend per person, rural", `₹${e.micro.mpce_rural_2023_24.value_inr.toLocaleString("en-IN")}`, e.micro.mpce_rural_2023_24.status, e.micro.mpce_rural_2023_24.source],
    ["Monthly spend per person, urban", `₹${e.micro.mpce_urban_2023_24.value_inr.toLocaleString("en-IN")}`, e.micro.mpce_urban_2023_24.status, e.micro.mpce_urban_2023_24.source],
    ["Child stunting (NFHS-5)", `${e.nutrition_nfhs5_2019_21.stunting_pct.value}%`, e.nutrition_nfhs5_2019_21.stunting_pct.status, e.nutrition_nfhs5_2019_21.stunting_pct.source],
  ].map(([k, v, st, src]) => ({ k, v, st: STATUS[st] ?? st, src }));
  return (
    <div className="mt-5">
      <Banner>{meta.label}</Banner>
      <Section title="Unit costs and context figures" note="Each value says where it came from and how firm it is.">
        <DataTable caption="Assumptions" rowKey={(r) => r.k} columns={[
          { key: "k", label: "Item", align: "left" }, { key: "v", label: "Value", align: "right" }, { key: "st", label: "Status", align: "left" },
          { key: "src", label: "Source", align: "left", render: (r) => <span className="text-ink-300 text-[12.5px] leading-snug">{r.src}</span> }]} rows={rows} />
      </Section>
      <Section title="House damage"><p className="text-[13px] text-ink-200 max-w-3xl">{a.house_damage?.note ?? "No Tamil Nadu per-unit house rate was found, so house damage is not added to the need."}</p></Section>
      <Section title="What this does not tell you">
        <ul className="list-disc pl-5 space-y-1.5 text-[13px] text-ink-100 max-w-4xl leading-relaxed">{meta.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>
      </Section>
    </div>
  );
}
