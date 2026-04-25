# Phase 4 IRF Diagnostics

This summary is rendered from the machine-readable Phase 4 workflow artifacts.

## Run Surface
- Phase: `phase4_identification_irfs`
- Break date: `2022-03`
- Lag order: `2`
- Variable order: `pi, i, y, ex`
- Shock order: `supply, monetary, demand, fx`
- IRF horizon: `48`
- Exchange-rate variant: `usdrub`
- Exchange-rate source: `RUBUSD`
- Exchange-rate formula: `+100 * Delta log(RUBUSD)`
- Positive-`ex` interpretation: Positive ex means RUB depreciation; a higher RUBUSD level is a weaker RUB.
- Sign-search assumption provenance: `.agent/references/Phase4_Search_Refinement_Assumption_2026-04-14.md`
- Candidate adequacy provenance: `.agent/references/Transition_Window_Hard_Ranking_Filter_2026-03-14.md`

## Structural Surface Diagnostics
| surface_id | d | reduced_form_draws | sign_accepted | sign_rate | stability_pass | stability_rate | fully_accepted | adequacy_status | excluded_from_ranking | zero_acceptance |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| pre_break | -1 | 2000 | 2000 | 1.0000 | 1967 | 0.9835 | 1967 | NA | NA | false |
| post_break_candidate | 0 | 2000 | 2000 | 1.0000 | 801 | 0.4005 | 801 | OK | false | false |
| post_break_candidate | 1 | 2000 | 2000 | 1.0000 | 900 | 0.4500 | 900 | OK | false | false |
| post_break_candidate | 2 | 2000 | 2000 | 1.0000 | 784 | 0.3920 | 784 | OK | false | false |
| post_break_candidate | 3 | 2000 | 2000 | 1.0000 | 830 | 0.4150 | 830 | OK | false | false |
| post_break_candidate | 6 | 2000 | 2000 | 1.0000 | 809 | 0.4045 | 809 | OK | false | false |
| post_break_candidate | 9 | 2000 | 2000 | 1.0000 | 818 | 0.4090 | 818 | OK | false | false |
| post_break_candidate | 12 | 2000 | 2000 | 1.0000 | 815 | 0.4075 | 815 | OK | false | false |

## Supplementary Identification Quality
| surface_id | d | mean_attempts | mean_admissible_candidates | mean_stable_candidates | selected_score_mean | fx_to_ex_mean | demand_to_y_mean | fx_to_y_mean | demand_to_ex_mean |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| pre_break | -1 | 202.3940 | 8.0000 | 7.8555 | 1.0197 | 0.4757 | 0.4123 | 0.1070 | 0.2636 |
| post_break_candidate | 0 | 216.3005 | 8.0000 | 3.1170 | 0.9109 | 0.5261 | 0.3887 | 0.1248 | 0.2233 |
| post_break_candidate | 1 | 209.1830 | 8.0000 | 3.4810 | 0.9350 | 0.5185 | 0.4030 | 0.1208 | 0.2189 |
| post_break_candidate | 2 | 209.6170 | 8.0000 | 3.0120 | 0.8987 | 0.5091 | 0.3855 | 0.1269 | 0.2294 |
| post_break_candidate | 3 | 202.1560 | 8.0000 | 3.2255 | 0.9611 | 0.5028 | 0.4153 | 0.1146 | 0.2200 |
| post_break_candidate | 6 | 196.6620 | 8.0000 | 3.1495 | 0.9818 | 0.5193 | 0.4186 | 0.1194 | 0.2211 |
| post_break_candidate | 9 | 204.7880 | 8.0000 | 3.2065 | 0.8806 | 0.5047 | 0.3890 | 0.1229 | 0.2346 |
| post_break_candidate | 12 | 186.2485 | 8.0000 | 3.1805 | 0.9465 | 0.5015 | 0.4343 | 0.1187 | 0.2449 |

## Notes
- No upstream warnings or notes recorded.
