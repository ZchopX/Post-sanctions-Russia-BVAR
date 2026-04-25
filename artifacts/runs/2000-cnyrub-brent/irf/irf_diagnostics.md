# Phase 4 IRF Diagnostics

This summary is rendered from the machine-readable Phase 4 workflow artifacts.

## Run Surface
- Phase: `phase4_identification_irfs`
- Break date: `2022-03`
- Lag order: `2`
- Variable order: `pi, i, y, ex`
- Shock order: `supply, monetary, demand, fx`
- IRF horizon: `48`
- Exchange-rate variant: `cnyrub`
- Exchange-rate source: `RUBCNY`
- Exchange-rate formula: `+100 * Delta log(RUBCNY)`
- Positive-`ex` interpretation: Positive ex means RUB depreciation; a higher RUBCNY level is a weaker RUB.
- Sign-search assumption provenance: `.agent/references/Phase4_Search_Refinement_Assumption_2026-04-14.md`
- Candidate adequacy provenance: `.agent/references/Transition_Window_Hard_Ranking_Filter_2026-03-14.md`

## Structural Surface Diagnostics
| surface_id | d | reduced_form_draws | sign_accepted | sign_rate | stability_pass | stability_rate | fully_accepted | adequacy_status | excluded_from_ranking | zero_acceptance |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| pre_break | -1 | 2000 | 1988 | 0.9940 | 1968 | 0.9840 | 1968 | NA | NA | false |
| post_break_candidate | 0 | 2000 | 1999 | 0.9995 | 975 | 0.4875 | 975 | OK | false | false |
| post_break_candidate | 1 | 2000 | 2000 | 1.0000 | 1136 | 0.5680 | 1136 | OK | false | false |
| post_break_candidate | 2 | 2000 | 2000 | 1.0000 | 927 | 0.4635 | 927 | OK | false | false |
| post_break_candidate | 3 | 2000 | 1999 | 0.9995 | 958 | 0.4790 | 958 | OK | false | false |
| post_break_candidate | 6 | 2000 | 2000 | 1.0000 | 960 | 0.4800 | 960 | OK | false | false |
| post_break_candidate | 9 | 2000 | 2000 | 1.0000 | 966 | 0.4830 | 966 | OK | false | false |
| post_break_candidate | 12 | 2000 | 1999 | 0.9995 | 974 | 0.4870 | 974 | OK | false | false |

## Supplementary Identification Quality
| surface_id | d | mean_attempts | mean_admissible_candidates | mean_stable_candidates | selected_score_mean | fx_to_ex_mean | demand_to_y_mean | fx_to_y_mean | demand_to_ex_mean |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| pre_break | -1 | 595.6865 | 7.5508 | 7.4728 | 0.4036 | 0.4720 | 0.1206 | 0.2481 | 0.3351 |
| post_break_candidate | 0 | 526.3595 | 7.8434 | 3.7399 | 0.3748 | 0.4560 | 0.1633 | 0.2219 | 0.3316 |
| post_break_candidate | 1 | 518.0440 | 7.8645 | 4.3625 | 0.3556 | 0.4539 | 0.1624 | 0.2170 | 0.3287 |
| post_break_candidate | 2 | 524.6575 | 7.8485 | 3.5210 | 0.3593 | 0.4634 | 0.1588 | 0.2212 | 0.3273 |
| post_break_candidate | 3 | 487.1580 | 7.9015 | 3.6808 | 0.3814 | 0.4657 | 0.1702 | 0.2180 | 0.3248 |
| post_break_candidate | 6 | 479.8915 | 7.8940 | 3.6385 | 0.3667 | 0.4661 | 0.1636 | 0.2166 | 0.3202 |
| post_break_candidate | 9 | 476.8175 | 7.8965 | 3.6820 | 0.3638 | 0.4540 | 0.1696 | 0.2201 | 0.3390 |
| post_break_candidate | 12 | 479.6245 | 7.9020 | 3.7174 | 0.3531 | 0.4575 | 0.1680 | 0.2370 | 0.3326 |

## Notes
- No upstream warnings or notes recorded.
