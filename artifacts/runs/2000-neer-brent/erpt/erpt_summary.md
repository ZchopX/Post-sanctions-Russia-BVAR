# Phase 6 ERPT Summary

This summary is rendered from the machine-readable Phase 6 ERPT artifacts.

## Run Surface
- Phase: `phase6_erpt_engine`
- Break date: `2022-03`
- Selection status: `SELECTED`
- Selected transition window: `1`
- Phase 6 status: `COMPLETED`
- Exchange-rate variant: `baseline`
- Exchange-rate source: `NEER_BIS_2000`
- Exchange-rate formula: `-100 * Delta log(NEER_BIS_2000)`
- Positive-`ex` interpretation: Positive ex means RUB depreciation; NEER appreciation is inverted by construction.
- ERPT assumption provenance: `.agent/references/Phase6_ERPT_Mechanics_Assumption_2026-03-15.md`

## Regime Status
| regime | selected_d | accepted_draw_count | zero_acceptance_flag | failure_reason |
|---|---:|---:|---:|---|
| pre_break | -1 | 1965 | false |  |
| post_break_selected | 1 | 886 | false |  |

## Summary Records
| regime | horizon | metric_type | point_estimate | interval_lower | interval_upper | valid_draws_share |
|---|---:|---|---:|---:|---:|---:|
| pre_break | 3 | merpt | 0.043817 | 0.026244 | 0.077979 | 1.000000 |
| pre_break | 3 | cumulative_erpt | 0.045370 | 0.027361 | 0.076198 | 0.899746 |
| pre_break | 6 | merpt | 0.048345 | 0.026345 | 0.086439 | 1.000000 |
| pre_break | 6 | cumulative_erpt | 0.053556 | 0.028527 | 0.092091 | 0.899746 |
| pre_break | 12 | merpt | 0.043872 | 0.020276 | 0.081172 | 1.000000 |
| pre_break | 12 | cumulative_erpt | 0.049091 | 0.022529 | 0.088012 | 0.899746 |
| pre_break | 24 | merpt | 0.037306 | 0.011239 | 0.073231 | 1.000000 |
| pre_break | 24 | cumulative_erpt | 0.041609 | 0.013300 | 0.080492 | 0.899746 |
| pre_break | 48 | merpt | 0.033437 | 0.006539 | 0.069504 | 1.000000 |
| pre_break | 48 | cumulative_erpt | 0.037507 | 0.008726 | 0.077442 | 0.899746 |
| post_break_selected | 3 | merpt | 0.052020 | 0.035829 | 0.086291 | 1.000000 |
| post_break_selected | 3 | cumulative_erpt | 0.052056 | 0.036337 | 0.078684 | 0.899549 |
| post_break_selected | 6 | merpt | 0.068157 | 0.046483 | 0.108936 | 1.000000 |
| post_break_selected | 6 | cumulative_erpt | 0.077374 | 0.051806 | 0.126346 | 0.899549 |
| post_break_selected | 12 | merpt | 0.068534 | 0.045225 | 0.115037 | 1.000000 |
| post_break_selected | 12 | cumulative_erpt | 0.087708 | 0.052791 | 0.161084 | 0.899549 |
| post_break_selected | 24 | merpt | 0.060456 | 0.031447 | 0.104589 | 1.000000 |
| post_break_selected | 24 | cumulative_erpt | 0.080371 | 0.023650 | 0.173618 | 0.899549 |
| post_break_selected | 48 | merpt | 0.053281 | 0.019714 | 0.101872 | 1.000000 |
| post_break_selected | 48 | cumulative_erpt | 0.064764 | -0.049897 | 0.165588 | 0.899549 |

## Warning Log
| warning_code | regime | horizon | affected_draws | total_draws | threshold_value | valid_draws_share |
|---|---|---:|---:|---:|---:|---:|
| WARN_ERPT_DENOM_SMALL | pre_break | 3 | 197 | 1965 | 0.972889 | 0.899746 |
| WARN_ERPT_DENOM_SMALL | pre_break | 6 | 197 | 1965 | 0.860254 | 0.899746 |
| WARN_ERPT_DENOM_SMALL | pre_break | 12 | 197 | 1965 | 0.896548 | 0.899746 |
| WARN_ERPT_DENOM_SMALL | pre_break | 24 | 197 | 1965 | 0.938929 | 0.899746 |
| WARN_ERPT_DENOM_SMALL | pre_break | 48 | 197 | 1965 | 0.922742 | 0.899746 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 3 | 197 | 1965 | 0.972889 | 0.899746 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 6 | 197 | 1965 | 0.860254 | 0.899746 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 12 | 197 | 1965 | 0.896548 | 0.899746 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 24 | 197 | 1965 | 0.938929 | 0.899746 |
| WARN_ERPT_EFFECTIVE_SAMPLE | pre_break | 48 | 197 | 1965 | 0.922742 | 0.899746 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 3 | 89 | 886 | 1.578462 | 0.899549 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 6 | 89 | 886 | 1.011702 | 0.899549 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 12 | 89 | 886 | 0.678366 | 0.899549 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 24 | 89 | 886 | 0.515604 | 0.899549 |
| WARN_ERPT_DENOM_SMALL | post_break_selected | 48 | 89 | 886 | 0.438059 | 0.899549 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 3 | 89 | 886 | 1.578462 | 0.899549 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 6 | 89 | 886 | 1.011702 | 0.899549 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 12 | 89 | 886 | 0.678366 | 0.899549 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 24 | 89 | 886 | 0.515604 | 0.899549 |
| WARN_ERPT_EFFECTIVE_SAMPLE | post_break_selected | 48 | 89 | 886 | 0.438059 | 0.899549 |

## Notes
- No upstream warnings or additional Phase 6 notes recorded.
