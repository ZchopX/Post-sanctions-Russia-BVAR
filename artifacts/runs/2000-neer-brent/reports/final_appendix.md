# Final Appendix

This appendix records diagnostic and warning surfaces from the authoritative machine-readable artifacts.

## Run Surface
- Run id: `2000-neer-brent`
- Exchange-rate variant: `baseline`
- Exchange-rate source: `NEER_BIS_2000`
- Exchange-rate formula: `-100 * Delta log(NEER_BIS_2000)`
- Positive-`ex` interpretation: Positive ex means RUB depreciation; NEER appreciation is inverted by construction.
- Phase 4 surface count: `8`
- Phase 6 warning count: `20`
- Phase 7 warning count: `1`
- Phase 8 branch count: `9`
- Phase 9 available: `true`

## ERPT Warning Rows
| warning_code | regime | horizon | affected_draws | valid_draws_share |
|---|---|---|---|---|
| WARN_ERPT_DENOM_SMALL | pre_break | 3 | 197 | 0.8997455470737914 |
| WARN_ERPT_DENOM_SMALL | pre_break | 6 | 197 | 0.8997455470737914 |
| WARN_ERPT_DENOM_SMALL | pre_break | 12 | 197 | 0.8997455470737914 |
| WARN_ERPT_DENOM_SMALL | pre_break | 24 | 197 | 0.8997455470737914 |
| WARN_ERPT_DENOM_SMALL | pre_break | 48 | 197 | 0.8997455470737914 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 3 | 197 | 0.8997455470737914 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 6 | 197 | 0.8997455470737914 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 12 | 197 | 0.8997455470737914 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 24 | 197 | 0.8997455470737914 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 48 | 197 | 0.8997455470737914 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 3 | 89 | 0.899548532731377 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 6 | 89 | 0.899548532731377 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 12 | 89 | 0.899548532731377 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 24 | 89 | 0.899548532731377 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 48 | 89 | 0.899548532731377 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 3 | 89 | 0.899548532731377 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 6 | 89 | 0.899548532731377 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 12 | 89 | 0.899548532731377 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 24 | 89 | 0.899548532731377 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 48 | 89 | 0.899548532731377 |

## Persistence Warning Rows
| warning_code | regime | metric_type | affected_draws | valid_draws_share |
|---|---|---|---|---|
| WARN_PERSISTENCE_LP_UNRESOLVED | NA | NA | NA | NA |

## Extension Warning Rows
| warning_code | anchor_id | horizon | affected_draws | valid_draws_share |
|---|---|---|---|---|
| WARN_ERPT_DENOM_SMALL | anchor_2021_12 | 3 | 182 | 0.8998348926802422 |
| WARN_ERPT_DENOM_SMALL | anchor_2021_12 | 6 | 182 | 0.8998348926802422 |
| WARN_ERPT_DENOM_SMALL | anchor_2021_12 | 12 | 182 | 0.8998348926802422 |
| WARN_ERPT_DENOM_SMALL | anchor_2021_12 | 24 | 182 | 0.8998348926802422 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2021_12 | 3 | 182 | 0.8998348926802422 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2021_12 | 6 | 182 | 0.8998348926802422 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2021_12 | 12 | 182 | 0.8998348926802422 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2021_12 | 24 | 182 | 0.8998348926802422 |
| WARN_ERPT_DENOM_SMALL | anchor_2022_12 | 3 | 193 | 0.8999481596682218 |
| WARN_ERPT_DENOM_SMALL | anchor_2022_12 | 6 | 193 | 0.8999481596682218 |
| WARN_ERPT_DENOM_SMALL | anchor_2022_12 | 12 | 193 | 0.8999481596682218 |
| WARN_ERPT_DENOM_SMALL | anchor_2022_12 | 24 | 193 | 0.8999481596682218 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2022_12 | 3 | 193 | 0.8999481596682218 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2022_12 | 6 | 193 | 0.8999481596682218 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2022_12 | 12 | 193 | 0.8999481596682218 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2022_12 | 24 | 193 | 0.8999481596682218 |
| WARN_ERPT_DENOM_SMALL | anchor_2024_12 | 3 | 39 | 0.8981723237597912 |
| WARN_ERPT_DENOM_SMALL | anchor_2024_12 | 6 | 39 | 0.8981723237597912 |
| WARN_ERPT_DENOM_SMALL | anchor_2024_12 | 12 | 39 | 0.8981723237597912 |
| WARN_ERPT_DENOM_SMALL | anchor_2024_12 | 24 | 39 | 0.8981723237597912 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2024_12 | 3 | 39 | 0.8981723237597912 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2024_12 | 6 | 39 | 0.8981723237597912 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2024_12 | 12 | 39 | 0.8981723237597912 |
| WARN_ERPT_EFFECTIVE_SAMPLE | anchor_2024_12 | 24 | 39 | 0.8981723237597912 |
| WARN_ERPT_DENOM_SMALL | latest_available | 3 | 157 | 0.8995521433141395 |
| WARN_ERPT_DENOM_SMALL | latest_available | 6 | 157 | 0.8995521433141395 |
| WARN_ERPT_DENOM_SMALL | latest_available | 12 | 157 | 0.8995521433141395 |
| WARN_ERPT_DENOM_SMALL | latest_available | 24 | 157 | 0.8995521433141395 |
| WARN_ERPT_EFFECTIVE_SAMPLE | latest_available | 3 | 157 | 0.8995521433141395 |
| WARN_ERPT_EFFECTIVE_SAMPLE | latest_available | 6 | 157 | 0.8995521433141395 |
| WARN_ERPT_EFFECTIVE_SAMPLE | latest_available | 12 | 157 | 0.8995521433141395 |
| WARN_ERPT_EFFECTIVE_SAMPLE | latest_available | 24 | 157 | 0.8995521433141395 |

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
- Accepted structural draws: `886`
- Median `monetary -> i` FEVD share: `0.063`
- Mean competitor gap in `i`: `-0.468`
- Owner distribution `i`: `supply` count `82`, share `0.093`
- Owner distribution `i`: `monetary` count `18`, share `0.020`
- Owner distribution `i`: `demand` count `189`, share `0.213`
- Owner distribution `i`: `fx` count `597`, share `0.674`
- Monetary cross-loading `pi` median share: `0.114`
- Monetary cross-loading `y` median share: `0.071`
- Monetary cross-loading `ex` median share: `0.085`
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
