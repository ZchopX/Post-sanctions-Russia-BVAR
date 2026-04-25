# Phase 6 ERPT Summary

This summary is rendered from the machine-readable Phase 6 ERPT artifacts.

## Run Surface
- Phase: `phase6_erpt_engine`
- Break date: `2022-03`
- Selection status: `SELECTED`
- Selected transition window: `9`
- Phase 6 status: `COMPLETED`
- Exchange-rate variant: `cnyrub`
- Exchange-rate source: `RUBCNY`
- Exchange-rate formula: `+100 * Delta log(RUBCNY)`
- Positive-`ex` interpretation: Positive ex means RUB depreciation; a higher RUBCNY level is a weaker RUB.
- ERPT assumption provenance: `.agent/references/Phase6_ERPT_Mechanics_Assumption_2026-03-15.md`

## Regime Status
| regime | selected_d | accepted_draw_count | zero_acceptance_flag | failure_reason |
|---|---:|---:|---:|---|
| pre_break | -1 | 1968 | false |  |
| post_break_selected | 9 | 966 | false |  |

## Summary Records
| regime | horizon | metric_type | point_estimate | interval_lower | interval_upper | valid_draws_share |
|---|---:|---|---:|---:|---:|---:|
| pre_break | 3 | merpt | 0.002220 | 0.000660 | 0.004604 | 1.000000 |
| pre_break | 3 | cumulative_erpt | 0.002475 | 0.000743 | 0.005037 | 0.899898 |
| pre_break | 6 | merpt | 0.002367 | 0.000472 | 0.005126 | 1.000000 |
| pre_break | 6 | cumulative_erpt | 0.002596 | 0.000530 | 0.005488 | 0.899898 |
| pre_break | 12 | merpt | 0.001752 | -0.000293 | 0.004512 | 1.000000 |
| pre_break | 12 | cumulative_erpt | 0.001934 | -0.000268 | 0.004856 | 0.899898 |
| pre_break | 24 | merpt | 0.000985 | -0.001471 | 0.003786 | 1.000000 |
| pre_break | 24 | cumulative_erpt | 0.001116 | -0.001411 | 0.003987 | 0.899898 |
| pre_break | 48 | merpt | 0.000641 | -0.002017 | 0.003398 | 1.000000 |
| pre_break | 48 | cumulative_erpt | 0.000718 | -0.001931 | 0.003623 | 0.899898 |
| post_break_selected | 3 | merpt | 0.004043 | 0.002198 | 0.007485 | 1.000000 |
| post_break_selected | 3 | cumulative_erpt | 0.004436 | 0.002482 | 0.007554 | 0.899586 |
| post_break_selected | 6 | merpt | 0.005211 | 0.002711 | 0.009505 | 1.000000 |
| post_break_selected | 6 | cumulative_erpt | 0.005562 | 0.002963 | 0.009456 | 0.899586 |
| post_break_selected | 12 | merpt | 0.005120 | 0.002583 | 0.009679 | 1.000000 |
| post_break_selected | 12 | cumulative_erpt | 0.005546 | 0.002747 | 0.009534 | 0.899586 |
| post_break_selected | 24 | merpt | 0.004118 | 0.001196 | 0.008738 | 1.000000 |
| post_break_selected | 24 | cumulative_erpt | 0.004295 | 0.001271 | 0.008941 | 0.899586 |
| post_break_selected | 48 | merpt | 0.003254 | -0.000000 | 0.007720 | 1.000000 |
| post_break_selected | 48 | cumulative_erpt | 0.003383 | -0.000131 | 0.008308 | 0.899586 |

## Warning Log
| warning_code | regime | horizon | affected_draws | total_draws | threshold_value | valid_draws_share |
|---|---|---:|---:|---:|---:|---:|
| WARN_ERPT_DENOM_SMALL | pre_break | 3 | 197 | 1968 | 13.780855 | 0.899898 |
| WARN_ERPT_DENOM_SMALL | pre_break | 6 | 197 | 1968 | 15.160476 | 0.899898 |
| WARN_ERPT_DENOM_SMALL | pre_break | 12 | 197 | 1968 | 15.326046 | 0.899898 |
| WARN_ERPT_DENOM_SMALL | pre_break | 24 | 197 | 1968 | 15.299864 | 0.899898 |
| WARN_ERPT_DENOM_SMALL | pre_break | 48 | 197 | 1968 | 15.194939 | 0.899898 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 3 | 197 | 1968 | 13.780855 | 0.899898 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 6 | 197 | 1968 | 15.160476 | 0.899898 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 12 | 197 | 1968 | 15.326046 | 0.899898 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 24 | 197 | 1968 | 15.299864 | 0.899898 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 48 | 197 | 1968 | 15.194939 | 0.899898 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 3 | 97 | 966 | 12.237594 | 0.899586 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 6 | 97 | 966 | 12.788233 | 0.899586 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 12 | 97 | 966 | 13.134355 | 0.899586 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 24 | 97 | 966 | 11.212591 | 0.899586 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 48 | 97 | 966 | 10.533325 | 0.899586 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 3 | 97 | 966 | 12.237594 | 0.899586 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 6 | 97 | 966 | 12.788233 | 0.899586 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 12 | 97 | 966 | 13.134355 | 0.899586 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 24 | 97 | 966 | 11.212591 | 0.899586 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 48 | 97 | 966 | 10.533325 | 0.899586 |

## Notes
- No upstream warnings or additional Phase 6 notes recorded.
