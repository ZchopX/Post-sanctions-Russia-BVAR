# Phase 4 IRF Diagnostics

This summary is rendered from the machine-readable Phase 4 workflow artifacts.

## Run Surface
- Phase: `phase4_identification_irfs`
- Break date: `2022-03`
- Lag order: `2`
- Variable order: `pi, i, y, ex`
- Shock order: `supply, monetary, demand, fx`
- IRF horizon: `48`
- Exchange-rate variant: `baseline`
- Exchange-rate source: `NEER_BIS_2000`
- Exchange-rate formula: `-100 * Delta log(NEER_BIS_2000)`
- Positive-`ex` interpretation: Positive ex means RUB depreciation; NEER appreciation is inverted by construction.
- Sign-search assumption provenance: `.agent/references/Phase4_Search_Refinement_Assumption_2026-04-14.md`
- Candidate adequacy provenance: `.agent/references/Transition_Window_Hard_Ranking_Filter_2026-03-14.md`

## Structural Surface Diagnostics
| surface_id | d | reduced_form_draws | sign_accepted | sign_rate | stability_pass | stability_rate | fully_accepted | adequacy_status | excluded_from_ranking | zero_acceptance |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| pre_break | -1 | 2000 | 2000 | 1.0000 | 1965 | 0.9825 | 1965 | NA | NA | false |
| post_break_candidate | 0 | 2000 | 2000 | 1.0000 | 783 | 0.3915 | 783 | OK | false | false |
| post_break_candidate | 1 | 2000 | 2000 | 1.0000 | 886 | 0.4430 | 886 | OK | false | false |
| post_break_candidate | 2 | 2000 | 2000 | 1.0000 | 794 | 0.3970 | 794 | OK | false | false |
| post_break_candidate | 3 | 2000 | 2000 | 1.0000 | 830 | 0.4150 | 830 | OK | false | false |
| post_break_candidate | 6 | 2000 | 2000 | 1.0000 | 814 | 0.4070 | 814 | OK | false | false |
| post_break_candidate | 9 | 2000 | 2000 | 1.0000 | 822 | 0.4110 | 822 | OK | false | false |
| post_break_candidate | 12 | 2000 | 2000 | 1.0000 | 825 | 0.4125 | 825 | OK | false | false |

## Supplementary Identification Quality
| surface_id | d | mean_attempts | mean_admissible_candidates | mean_stable_candidates | selected_score_mean | fx_to_ex_mean | demand_to_y_mean | fx_to_y_mean | demand_to_ex_mean |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| pre_break | -1 | 199.8850 | 7.9990 | 7.8460 | 1.0345 | 0.4760 | 0.4081 | 0.1085 | 0.2528 |
| post_break_candidate | 0 | 216.8245 | 8.0000 | 3.0555 | 0.9351 | 0.5333 | 0.3838 | 0.1271 | 0.2112 |
| post_break_candidate | 1 | 214.4720 | 8.0000 | 3.4345 | 0.9498 | 0.5380 | 0.3901 | 0.1262 | 0.2114 |
| post_break_candidate | 2 | 213.8740 | 8.0000 | 3.0570 | 0.9065 | 0.5120 | 0.3779 | 0.1322 | 0.2216 |
| post_break_candidate | 3 | 208.3785 | 8.0000 | 3.2170 | 0.9648 | 0.5199 | 0.3988 | 0.1189 | 0.2145 |
| post_break_candidate | 6 | 200.4135 | 8.0000 | 3.1685 | 0.9706 | 0.5275 | 0.3988 | 0.1207 | 0.2134 |
| post_break_candidate | 9 | 209.3540 | 8.0000 | 3.2180 | 0.8892 | 0.5093 | 0.3802 | 0.1245 | 0.2300 |
| post_break_candidate | 12 | 187.6010 | 8.0000 | 3.2030 | 0.9481 | 0.5053 | 0.4250 | 0.1237 | 0.2419 |

## Notes
- No upstream warnings or notes recorded.
