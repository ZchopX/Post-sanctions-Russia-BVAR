# Phase 7 Persistence Summary

This summary is rendered from the machine-readable Phase 7 persistence artifacts.

## Run Surface
- Phase: `phase7_persistence_estimation`
- Break date: `2022-03`
- Selected transition window: `1`
- Phase 7 status: `COMPLETED`
- Exchange-rate variant: `baseline`
- Exchange-rate source: `NEER_BIS_2000`
- Exchange-rate formula: `-100 * Delta log(NEER_BIS_2000)`
- Positive-`ex` interpretation: Positive ex means RUB depreciation; NEER appreciation is inverted by construction.
- Phase 7 assumption provenance: `.agent/references/Phase7_Half_Life_And_Warning_Assumption_2026-03-16.md`
- Phase 7 method provenance: `.agent/references/Phase7_Persistence_Method_Assumption_2026-03-16.md`

## Regime Status
| regime | sample_start | sample_end | row_count | ar1_feasible | selected_d | failure_reason |
|---|---|---|---:|---:|---:|---|
| pre_break | 2015-02-28 | 2022-02-28 | 85 | true | -1 |  |
| post_break_selected | 2022-04-30 | 2025-12-31 | 45 | true | 1 |  |

## Summary Records
| regime | metric_type | point_estimate | interval_lower | interval_upper | valid_draws_share |
|---|---|---:|---:|---:|---:|
| pre_break | ar1_coefficient | 0.577204 | 0.503139 | 0.649331 | 1.000000 |
| pre_break | sum_ar_coefficients | 0.577094 | 0.503139 | 0.649512 | 1.000000 |
| pre_break | half_life | 1.261277 | 1.009112 | 1.605205 | 1.000000 |
| post_break_selected | ar1_coefficient | 0.527660 | 0.399271 | 0.633319 | 1.000000 |
| post_break_selected | sum_ar_coefficients | 0.683162 | 0.566392 | 0.774849 | 1.000000 |
| post_break_selected | half_life | 1.084222 | 0.754967 | 1.517459 | 1.000000 |

## Warning Log
| warning_code | regime | metric_type | affected_draws | total_draws | valid_draws_share |
|---|---|---|---:|---:|---:|
| WARN_PERSISTENCE_LP_UNRESOLVED | NA | NA | NA | NA | NA |

## Notes
- LP validation status: `UNRESOLVED_METHODOLOGY` (executed=`false`).
- No half-life undefined warnings were triggered.
