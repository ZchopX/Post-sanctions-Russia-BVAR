# Phase 5 Transition Window Selection

This summary is rendered from the machine-readable Phase 5 selection artifact.

## Run Surface
- Phase: `phase5_transition_window_selection`
- Break date: `2022-03`
- Lag order: `2`
- Candidate set: `0, 1, 2, 3, 6, 9, 12`
- Selection status: `SELECTED`
- Selected transition window: `9`
- Exchange-rate variant: `cnyrub`
- Exchange-rate source: `RUBCNY`
- Exchange-rate formula: `+100 * Delta log(RUBCNY)`
- Positive-`ex` interpretation: Positive ex means RUB depreciation; a higher RUBCNY level is a weaker RUB.
- Scoring assumption provenance: `.agent/references/Phase5_Transition_Scoring_Assumption_2026-03-15.md`
- Candidate adequacy provenance: `.agent/references/Transition_Window_Hard_Ranking_Filter_2026-03-14.md`

## Ranked Candidates
| d | feasible | adequacy_status | excluded_from_ranking | rank_eligible | fit_proxy | sign_rate | stability_rate | z_pred | z_sign | z_stab | composite_score | rank | selected | failure_reason | selection_note |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| 0 | true | OK | false | true | -6.677188 | 0.999500 | 0.487744 | -0.457137 | -1.154701 | -0.155794 | -0.589211 | 7 | false |  |  |
| 1 | true | OK | false | true | -6.721119 | 1.000000 | 0.568000 | -0.914529 | 0.866025 | 2.379662 | 0.777053 | 2 | false |  |  |
| 2 | true | OK | false | true | -6.675356 | 1.000000 | 0.463500 | -0.438064 | 0.866025 | -0.921708 | -0.164582 | 4 | false |  |  |
| 3 | true | OK | false | true | -6.637425 | 0.999500 | 0.479240 | -0.043152 | -1.154701 | -0.424461 | -0.540771 | 6 | false |  |  |
| 6 | true | OK | false | true | -6.738720 | 1.000000 | 0.480000 | -1.097776 | 0.866025 | -0.400439 | -0.210730 | 5 | false |  |  |
| 9 | true | OK | false | true | -6.461007 | 1.000000 | 0.483000 | 1.793604 | 0.866025 | -0.305663 | 0.784655 | 1 | true |  |  |
| 12 | true | OK | false | true | -6.522147 | 0.999500 | 0.487244 | 1.157054 | -1.154701 | -0.171598 | -0.056415 | 3 | false |  |  |

## Supplementary Identification Context
- This section is non-authoritative and cannot change the official selected `d`.
| d | rank_eligible | mean_admissible_candidates | shadow_score | shadow_rank | fx_to_ex_mean | demand_to_y_mean | fx_to_y_mean | demand_to_ex_mean | note |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 0 | true | 7.843422 | 0.374806 | 2 | 0.456030 | 0.163263 | 0.221885 | 0.331622 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |
| 1 | true | 7.864500 | 0.355636 | 6 | 0.453863 | 0.162365 | 0.217049 | 0.328692 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |
| 2 | true | 7.848500 | 0.359267 | 5 | 0.463373 | 0.158758 | 0.221163 | 0.327273 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |
| 3 | true | 7.901451 | 0.381357 | 1 | 0.465672 | 0.170238 | 0.217999 | 0.324788 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |
| 6 | true | 7.894000 | 0.366676 | 3 | 0.466054 | 0.163556 | 0.216638 | 0.320205 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |
| 9 | true | 7.896500 | 0.363751 | 4 | 0.453959 | 0.169585 | 0.220079 | 0.339027 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |
| 12 | true | 7.901951 | 0.353116 | 7 | 0.457542 | 0.168022 | 0.236989 | 0.332649 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |

## Notes
- No additional selection notes recorded.
