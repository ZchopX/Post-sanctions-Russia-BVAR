# Phase 6 ERPT Summary

This summary is rendered from the machine-readable Phase 6 ERPT artifacts.

## Run Surface
- Phase: `phase6_erpt_engine`
- Break date: `2022-03`
- Selection status: `SELECTED`
- Selected transition window: `1`
- Phase 6 status: `COMPLETED`
- Exchange-rate variant: `usdrub`
- Exchange-rate source: `RUBUSD`
- Exchange-rate formula: `+100 * Delta log(RUBUSD)`
- Positive-`ex` interpretation: Positive ex means RUB depreciation; a higher RUBUSD level is a weaker RUB.
- ERPT assumption provenance: `.agent/references/Phase6_ERPT_Mechanics_Assumption_2026-03-15.md`

## Regime Status
| regime | selected_d | accepted_draw_count | zero_acceptance_flag | failure_reason |
|---|---:|---:|---:|---|
| pre_break | -1 | 1967 | false |  |
| post_break_selected | 1 | 900 | false |  |

## Summary Records
| regime | horizon | metric_type | point_estimate | interval_lower | interval_upper | valid_draws_share |
|---|---:|---|---:|---:|---:|---:|
| pre_break | 3 | merpt | 0.040781 | 0.024460 | 0.070441 | 1.000000 |
| pre_break | 3 | cumulative_erpt | 0.041983 | 0.025318 | 0.070135 | 0.899847 |
| pre_break | 6 | merpt | 0.044162 | 0.023628 | 0.075601 | 1.000000 |
| pre_break | 6 | cumulative_erpt | 0.049411 | 0.025987 | 0.083782 | 0.899847 |
| pre_break | 12 | merpt | 0.039594 | 0.018015 | 0.070745 | 1.000000 |
| pre_break | 12 | cumulative_erpt | 0.044312 | 0.019879 | 0.079478 | 0.899847 |
| pre_break | 24 | merpt | 0.031788 | 0.007735 | 0.062528 | 1.000000 |
| pre_break | 24 | cumulative_erpt | 0.036402 | 0.010157 | 0.070997 | 0.899847 |
| pre_break | 48 | merpt | 0.028418 | 0.002111 | 0.060367 | 1.000000 |
| pre_break | 48 | cumulative_erpt | 0.031982 | 0.004006 | 0.067516 | 0.899847 |
| post_break_selected | 3 | merpt | 0.053430 | 0.037319 | 0.089939 | 1.000000 |
| post_break_selected | 3 | cumulative_erpt | 0.053551 | 0.037553 | 0.082667 | 0.900000 |
| post_break_selected | 6 | merpt | 0.068725 | 0.047610 | 0.115359 | 1.000000 |
| post_break_selected | 6 | cumulative_erpt | 0.080917 | 0.055146 | 0.135911 | 0.900000 |
| post_break_selected | 12 | merpt | 0.068304 | 0.045565 | 0.120275 | 1.000000 |
| post_break_selected | 12 | cumulative_erpt | 0.092365 | 0.051364 | 0.176712 | 0.900000 |
| post_break_selected | 24 | merpt | 0.060806 | 0.032498 | 0.108277 | 1.000000 |
| post_break_selected | 24 | cumulative_erpt | 0.083089 | 0.003672 | 0.187742 | 0.900000 |
| post_break_selected | 48 | merpt | 0.053596 | 0.020462 | 0.100778 | 1.000000 |
| post_break_selected | 48 | cumulative_erpt | 0.059862 | -0.107248 | 0.167615 | 0.900000 |

## Warning Log
| warning_code | regime | horizon | affected_draws | total_draws | threshold_value | valid_draws_share |
|---|---|---:|---:|---:|---:|---:|
| WARN_ERPT_DENOM_SMALL | pre_break | 3 | 197 | 1967 | 1.187483 | 0.899847 |
| WARN_ERPT_DENOM_SMALL | pre_break | 6 | 197 | 1967 | 1.049088 | 0.899847 |
| WARN_ERPT_DENOM_SMALL | pre_break | 12 | 197 | 1967 | 1.066251 | 0.899847 |
| WARN_ERPT_DENOM_SMALL | pre_break | 24 | 197 | 1967 | 1.046343 | 0.899847 |
| WARN_ERPT_DENOM_SMALL | pre_break | 48 | 197 | 1967 | 1.013351 | 0.899847 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 3 | 197 | 1967 | 1.187483 | 0.899847 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 6 | 197 | 1967 | 1.049088 | 0.899847 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 12 | 197 | 1967 | 1.066251 | 0.899847 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 24 | 197 | 1967 | 1.046343 | 0.899847 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 48 | 197 | 1967 | 1.013351 | 0.899847 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 3 | 90 | 900 | 1.300322 | 0.900000 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 6 | 90 | 900 | 0.806595 | 0.900000 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 12 | 90 | 900 | 0.598059 | 0.900000 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 24 | 90 | 900 | 0.460723 | 0.900000 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 48 | 90 | 900 | 0.413813 | 0.900000 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 3 | 90 | 900 | 1.300322 | 0.900000 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 6 | 90 | 900 | 0.806595 | 0.900000 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 12 | 90 | 900 | 0.598059 | 0.900000 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 24 | 90 | 900 | 0.460723 | 0.900000 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 48 | 90 | 900 | 0.413813 | 0.900000 |

## Notes
- No upstream warnings or additional Phase 6 notes recorded.
