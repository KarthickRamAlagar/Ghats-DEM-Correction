// Micro and macro reading of a recovery need. Scale only: every input comes from /api/sdg/meta (config/sdg_economy.yaml, with sources).
export function readEconomy(meta) {
  const e = meta?.economy;
  if (!e) return null;
  const hh = e.census_2011?.average_household_size;
  const mr = e.micro?.mpce_rural_2023_24?.value_inr, mu = e.micro?.mpce_urban_2023_24?.value_inr;
  const gsdp = e.macro?.gsdp_2024_25_constant?.value_inr_crore;
  return {
    hh, mpceRural: mr, mpceUrban: mu, hhSpendRural: mr && hh ? mr * hh : null, hhSpendUrban: mu && hh ? mu * hh : null,
    gsdp: gsdp ? gsdp * 1e7 : null, pci: e.macro?.per_capita_income_2024_25_constant?.value_inr ?? null,
    pop: e.census_2011?.population ?? null, stunting: e.nutrition_nfhs5_2019_21?.stunting_pct?.value ?? null,
    relief: meta.assumptions?.relief_cash_per_household ? { low: meta.assumptions.relief_cash_per_household.low?.value ?? meta.assumptions.relief_cash_per_household.low, high: meta.assumptions.relief_cash_per_household.high?.value ?? meta.assumptions.relief_cash_per_household.high } : null,
  };
}

// need = [min, max] rupees, people = persons exposed, households = [min, max]
export function microMacro(econ, need, people, households) {
  if (!econ) return null;
  const [lo, hi] = need ?? [null, null];
  const share = (v) => (v == null || !econ.gsdp ? null : (100 * v) / econ.gsdp);
  return {
    shareOfGsdp: [share(lo), share(hi)],
    perPerson: [lo != null && people ? lo / people : null, hi != null && people ? hi / people : null],
    perHousehold: [lo != null && households?.[1] ? lo / households[1] : null, hi != null && households?.[0] ? hi / households[0] : null],
    reliefMonthsRural: econ.relief && econ.hhSpendRural ? [econ.relief.low / econ.hhSpendRural, econ.relief.high / econ.hhSpendRural] : null,
    peopleShareOfState: people && econ.pop ? (100 * people) / econ.pop : null,
  };
}

// A very small percentage printed so it does not read as an exact zero.
export function pctSmall(v) {
  if (v == null || Number.isNaN(v)) return null;
  if (v === 0) return "0%";
  if (v < 0.0001) return "less than 0.0001%";
  return `${v.toFixed(4).replace(/0+$/, "").replace(/\.$/, "")}%`;
}
