# Final Appendix

This appendix records diagnostic and warning surfaces from the authoritative machine-readable artifacts.

## Run Surface
- Run id: `2000-usdrub-brent`
- Exchange-rate variant: `usdrub`
- Exchange-rate source: `RUBUSD`
- Exchange-rate formula: `+100 * Delta log(RUBUSD)`
- Positive-`ex` interpretation: Positive ex means RUB depreciation; a higher RUBUSD level is a weaker RUB.
- Phase 4 surface count: `8`
- Phase 6 warning count: `20`
- Phase 7 warning count: `1`
- Phase 8 branch count: `9`
- Phase 9 available: `true`

## ERPT Warning Rows
| warning_code | regime | horizon | affected_draws | valid_draws_share |
|---|---|---|---|---|
| WARN_ERPT_DENOM_SMALL | pre_break | 3 | 197 | 0.8998474834773768 |
| WARN_ERPT_DENOM_SMALL | pre_break | 6 | 197 | 0.8998474834773768 |
| WARN_ERPT_DENOM_SMALL | pre_break | 12 | 197 | 0.8998474834773768 |
| WARN_ERPT_DENOM_SMALL | pre_break | 24 | 197 | 0.8998474834773768 |
| WARN_ERPT_DENOM_SMALL | pre_break | 48 | 197 | 0.8998474834773768 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 3 | 197 | 0.8998474834773768 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 6 | 197 | 0.8998474834773768 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 12 | 197 | 0.8998474834773768 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 24 | 197 | 0.8998474834773768 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 48 | 197 | 0.8998474834773768 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 3 | 90 | 0.9 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 6 | 90 | 0.9 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 12 | 90 | 0.9 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 24 | 90 | 0.9 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 48 | 90 | 0.9 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 3 | 90 | 0.9 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 6 | 90 | 0.9 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 12 | 90 | 0.9 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 24 | 90 | 0.9 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 48 | 90 | 0.9 |

## Persistence Warning Rows
| warning_code | regime | metric_type | affected_draws | valid_draws_share |
|---|---|---|---|---|
| WARN_PERSISTENCE_LP_UNRESOLVED | NA | NA | NA | NA |

## Extension Warning Rows
| warning_code | anchor_id | horizon | affected_draws | valid_draws_share |
|---|---|---|---|---|
| WARN_ERPT_DENOM_SMALL | anchor_2021_12 | 3 | 181 | 0.8996117581808097 |
| WARN_ERPT_DENOM_SMALL | anchor_2021_12 | 6 | 181 | 0.8996117581808097 |
| WARN_ERPT_DENOM_SMALL | anchor_2021_12 | 12 | 181 | 0.8996117581808097 |
| WARN_ERPT_DENOM_SMALL | anchor_2021_12 | 24 | 181 | 0.8996117581808097 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2021_12 | 3 | 181 | 0.8996117581808097 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2021_12 | 6 | 181 | 0.8996117581808097 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2021_12 | 12 | 181 | 0.8996117581808097 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2021_12 | 24 | 181 | 0.8996117581808097 |
| WARN_ERPT_DENOM_SMALL | anchor_2022_12 | 3 | 193 | 0.899896265560166 |
| WARN_ERPT_DENOM_SMALL | anchor_2022_12 | 6 | 193 | 0.899896265560166 |
| WARN_ERPT_DENOM_SMALL | anchor_2022_12 | 12 | 193 | 0.899896265560166 |
| WARN_ERPT_DENOM_SMALL | anchor_2022_12 | 24 | 193 | 0.899896265560166 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2022_12 | 3 | 193 | 0.899896265560166 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2022_12 | 6 | 193 | 0.899896265560166 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2022_12 | 12 | 193 | 0.899896265560166 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2022_12 | 24 | 193 | 0.899896265560166 |
| WARN_ERPT_DENOM_SMALL | anchor_2024_12 | 3 | 40 | 0.8984771573604061 |
| WARN_ERPT_DENOM_SMALL | anchor_2024_12 | 6 | 40 | 0.8984771573604061 |
| WARN_ERPT_DENOM_SMALL | anchor_2024_12 | 12 | 40 | 0.8984771573604061 |
| WARN_ERPT_DENOM_SMALL | anchor_2024_12 | 24 | 40 | 0.8984771573604061 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2024_12 | 3 | 40 | 0.8984771573604061 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2024_12 | 6 | 40 | 0.8984771573604061 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2024_12 | 12 | 40 | 0.8984771573604061 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2024_12 | 24 | 40 | 0.8984771573604061 |
| WARN_ERPT_DENOM_SMALL | latest_available | 3 | 158 | 0.899873257287706 |
| WARN_ERPT_DENOM_SMALL | latest_available | 6 | 158 | 0.899873257287706 |
| WARN_ERPT_DENOM_SMALL | latest_available | 12 | 158 | 0.899873257287706 |
| WARN_ERPT_DENOM_SMALL | latest_available | 24 | 158 | 0.899873257287706 |
| WARN_ERPT_EFFECTIVE_SAMPLE | latest_available | 3 | 158 | 0.899873257287706 |
| WARN_ERPT_EFFECTIVE_SAMPLE | latest_available | 6 | 158 | 0.899873257287706 |
| WARN_ERPT_EFFECTIVE_SAMPLE | latest_available | 12 | 158 | 0.899873257287706 |
| WARN_ERPT_EFFECTIVE_SAMPLE | latest_available | 24 | 158 | 0.899873257287706 |

## Extension Caveats
- Phase 9 reported partial extension outputs.
- Phase 9 extension contains partial outputs; completed extension surfaces are reported with caveats while incomplete rows remain visible in appendix tables.
- Rolling persistence includes 246 incomplete rows.

## Robustness Caveats
- fevd_dominance: FAILED (FEVD_DOMINANCE_THRESHOLD_NOT_MET: posterior median FEVD shares fell below 0.25 for monetary->i.)
- stan_bvar_robustness: FAILED_RUNTIME_BACKEND (STAN_BACKEND_EXECUTION_FAILURE: Argument "refresh" must be a positive integer value, found 0.)

## Brent Caveats
- None.

## Monetary Identification Diagnosis
- Accepted structural draws: `900`
- Median `monetary -> i` FEVD share: `0.059`
- Mean competitor gap in `i`: `-0.489`
- Owner distribution `i`: `supply` count `66`, share `0.073`
- Owner distribution `i`: `monetary` count `13`, share `0.014`
- Owner distribution `i`: `demand` count `155`, share `0.172`
- Owner distribution `i`: `fx` count `666`, share `0.740`
- Monetary cross-loading `pi` median share: `0.117`
- Monetary cross-loading `y` median share: `0.065`
- Monetary cross-loading `ex` median share: `0.093`
- Interpretation flag `monetary_target_not_dominant`: `true`
- Interpretation flag `thin_structural_draw_surface`: `false`
- Interpretation flag `fx_outcompetes_monetary_in_i`: `true`
- Interpretation flag `demand_outcompetes_monetary_in_i`: `false`

## Artifact References
- Manifest: `reports/final_reporting_results.json`
- IRF diagnostics table: `reports/tables/irf_diagnostics_table.csv`
- ERPT table: `reports/tables/erpt_table.csv`
- Persistence table: `reports/tables/persistence_table.csv`
- Extension summary table: `reports/tables/extension_summary_table.csv`
- Extension table: `reports/tables/extension_table.csv`
- Robustness table: `reports/tables/robustness_table.csv`
- Monetary-identification table: `reports/tables/monetary_identification_table.csv`
- IRF headline figure: `reports/figures/irf_profiles.png`
- IRF FX shock figure: `reports/figures/irf_fx_profiles.png`
- IRF supply shock figure: `reports/figures/irf_supply_profiles.png`
- IRF monetary shock figure: `reports/figures/irf_monetary_profiles.png`
- IRF demand shock figure: `reports/figures/irf_demand_profiles.png`
- ERPT figure: `reports/figures/erpt_horizon_profiles.png`
- Persistence figure: `reports/figures/persistence_comparison.png`
- Extension figure: `reports/figures/extension_comparison.png`
- Brent ERPT table: `reports/tables/brent_erpt_table.csv`
- Brent ERPT figure: `reports/figures/brent_erpt_horizon_profiles.png`
- Brent FX shock figure: `reports/figures/brent_irf_fx_profiles.png`
- Brent supply shock figure: `reports/figures/brent_irf_supply_profiles.png`
- Brent monetary shock figure: `reports/figures/brent_irf_monetary_profiles.png`
- Brent demand shock figure: `reports/figures/brent_irf_demand_profiles.png`
