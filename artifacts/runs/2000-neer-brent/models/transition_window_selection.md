# Phase 5 Transition Window Selection

This summary is rendered from the machine-readable Phase 5 selection artifact.

## Run Surface
- Phase: `phase5_transition_window_selection`
- Break date: `2022-03`
- Lag order: `2`
- Candidate set: `0, 1, 2, 3, 6, 9, 12`
- Selection status: `SELECTED`
- Selected transition window: `1`
- Exchange-rate variant: `baseline`
- Exchange-rate source: `NEER_BIS_2000`
- Exchange-rate formula: `-100 * Delta log(NEER_BIS_2000)`
- Positive-`ex` interpretation: Positive ex means RUB depreciation; NEER appreciation is inverted by construction.
- Scoring assumption provenance: `.agent/references/Phase5_Transition_Scoring_Assumption_2026-03-15.md`
- Candidate adequacy provenance: `.agent/references/Transition_Window_Hard_Ranking_Filter_2026-03-14.md`

## Ranked Candidates
| d | feasible | adequacy_status | excluded_from_ranking | rank_eligible | fit_proxy | sign_rate | stability_rate | z_pred | z_sign | z_stab | composite_score | rank | selected | failure_reason | selection_note |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| 0 | true | OK | false | true | -4.359667 | 1.000000 | 0.391500 | 0.923932 | 0.000000 | -1.276119 | -0.117396 | 4 | false |  |  |
| 1 | true | OK | false | true | -4.400292 | 1.000000 | 0.443000 | -0.294422 | 0.000000 | 2.094144 | 0.599907 | 1 | true |  |  |
| 2 | true | OK | false | true | -4.365561 | 1.000000 | 0.397000 | 0.747158 | 0.000000 | -0.916188 | -0.056343 | 3 | false |  |  |
| 3 | true | OK | false | true | -4.339493 | 1.000000 | 0.415000 | 1.528926 | 0.000000 | 0.261768 | 0.596898 | 2 | false |  |  |
| 6 | true | OK | false | true | -4.407350 | 1.000000 | 0.407000 | -0.506075 | 0.000000 | -0.261768 | -0.255948 | 5 | false |  |  |
| 9 | true | OK | false | true | -4.434485 | 1.000000 | 0.411000 | -1.319860 | 0.000000 | -0.000000 | -0.439953 | 7 | false |  |  |
| 12 | true | OK | false | true | -4.426476 | 1.000000 | 0.412500 | -1.079659 | 0.000000 | 0.098163 | -0.327165 | 6 | false |  |  |

## Supplementary Identification Context
- This section is non-authoritative and cannot change the official selected `d`.
| d | rank_eligible | mean_admissible_candidates | shadow_score | shadow_rank | fx_to_ex_mean | demand_to_y_mean | fx_to_y_mean | demand_to_ex_mean | note |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 0 | true | 8.000000 | 0.935114 | 5 | 0.533299 | 0.383766 | 0.127070 | 0.211200 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |
| 1 | true | 8.000000 | 0.949812 | 3 | 0.538044 | 0.390140 | 0.126244 | 0.211390 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |
| 2 | true | 8.000000 | 0.906544 | 6 | 0.512018 | 0.377925 | 0.132243 | 0.221558 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |
| 3 | true | 8.000000 | 0.964815 | 2 | 0.519859 | 0.398759 | 0.118887 | 0.214523 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |
| 6 | true | 8.000000 | 0.970641 | 1 | 0.527504 | 0.398784 | 0.120727 | 0.213352 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |
| 9 | true | 8.000000 | 0.889184 | 7 | 0.509311 | 0.380176 | 0.124532 | 0.230004 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |
| 12 | true | 8.000000 | 0.948140 | 4 | 0.505250 | 0.424988 | 0.123739 | 0.241865 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |

## Notes
- Zero-variance z-score fallback applied to: z_sign
