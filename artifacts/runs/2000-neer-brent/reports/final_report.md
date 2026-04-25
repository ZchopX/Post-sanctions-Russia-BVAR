# Final Report

This report is rendered from persisted machine-readable artifacts only.

## Run Surface
- Run id: `2000-neer-brent`
- Exchange-rate variant: `baseline`
- Exchange-rate source: `NEER_BIS_2000`
- Exchange-rate formula: `-100 * Delta log(NEER_BIS_2000)`
- Positive-`ex` interpretation: Positive ex means RUB depreciation; NEER appreciation is inverted by construction.
- Phase 10 status: `COMPLETED`
- Phase 6 status: `COMPLETED`
- Phase 7 status: `COMPLETED`
- Phase 8 status: `FAILED_REQUIRED_BRANCHES`
- Phase 9 status: `COMPLETED_PARTIAL_OUTPUTS`

## Baseline IRFs
- Headline figure: `reports/figures/irf_profiles.png`
- FX shock figure: `reports/figures/irf_fx_profiles.png`
- Supply shock figure: `reports/figures/irf_supply_profiles.png`
- Monetary shock figure: `reports/figures/irf_monetary_profiles.png`
- Demand shock figure: `reports/figures/irf_demand_profiles.png`

## ERPT
- Table: `reports/tables/erpt_table.csv`
- Figure: `reports/figures/erpt_horizon_profiles.png`
- Warning rows carried through: `20`

## Persistence
- Table: `reports/tables/persistence_table.csv`
- Figure: `reports/figures/persistence_comparison.png`
- Caveat: LP validation remains unresolved and is reported as a methodology warning rather than hidden.
- Warning rows carried through: `1`

## Phase 9 Extension
- Summary table: `reports/tables/extension_summary_table.csv`
- Audit table: `reports/tables/extension_table.csv`
- Figure: `reports/figures/extension_comparison.png`
- Secondary extension evidence is available.
- Caveat: Phase 9 reported partial extension outputs.
- Caveat: Phase 9 extension contains partial outputs; completed extension surfaces are reported with caveats while incomplete rows remain visible in appendix tables.
- Caveat: Rolling persistence includes 246 incomplete rows.
- Extension warning rows carried through: `32`

## Brent Robustness
- Brent ERPT table: `reports/tables/brent_erpt_table.csv`
- Brent ERPT figure: `reports/figures/brent_erpt_horizon_profiles.png`
- Brent FX shock figure: `reports/figures/brent_irf_fx_profiles.png`
- Brent supply shock figure: `reports/figures/brent_irf_supply_profiles.png`
- Brent monetary shock figure: `reports/figures/brent_irf_monetary_profiles.png`
- Brent demand shock figure: `reports/figures/brent_irf_demand_profiles.png`
- Brent warning rows carried through: `20`

## Robustness Summary
- Table: `reports/tables/robustness_table.csv`
- Branch-level caveats remain explicit even when optional Brent economics outputs are unavailable.
- Caveat: fevd_dominance: FAILED (FEVD_DOMINANCE_THRESHOLD_NOT_MET: posterior median FEVD shares fell below 0.25 for monetary->i.)
- Caveat: stan_bvar_robustness: FAILED_RUNTIME_BACKEND (STAN_BACKEND_EXECUTION_FAILURE: Argument "refresh" must be a positive integer value, found 0.)

## Monetary Identification Diagnosis
- Accepted structural draws: `886`
- Median FEVD share for `monetary -> i`: `0.063`
- Threshold pass share for `monetary -> i`: `0.094`
- Most frequent owner of `i`: `fx` with draw share `0.674`
- Compact table: `reports/tables/monetary_identification_table.csv`

## Conclusion Scaffold
- The single-run regime comparison remains the headline result surface.
- Run-level FX provenance is read from persisted run metadata rather than re-derived ad hoc.
- Warning and caveat blocks are preserved explicitly rather than inferred from markdown summaries.
- The appendix and machine-readable manifest should be treated as the audit trail for supporting diagnostics.
