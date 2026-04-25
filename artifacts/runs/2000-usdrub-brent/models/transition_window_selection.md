# Phase 5 Transition Window Selection

This summary is rendered from the machine-readable Phase 5 selection artifact.

## Run Surface
- Phase: `phase5_transition_window_selection`
- Break date: `2022-03`
- Lag order: `2`
- Candidate set: `0, 1, 2, 3, 6, 9, 12`
- Selection status: `SELECTED`
- Selected transition window: `1`
- Exchange-rate variant: `usdrub`
- Exchange-rate source: `RUBUSD`
- Exchange-rate formula: `+100 * Delta log(RUBUSD)`
- Positive-`ex` interpretation: Positive ex means RUB depreciation; a higher RUBUSD level is a weaker RUB.
- Scoring assumption provenance: `.agent/references/Phase5_Transition_Scoring_Assumption_2026-03-15.md`
- Candidate adequacy provenance: `.agent/references/Transition_Window_Hard_Ranking_Filter_2026-03-14.md`

## Ranked Candidates
| d | feasible | adequacy_status | excluded_from_ranking | rank_eligible | fit_proxy | sign_rate | stability_rate | z_pred | z_sign | z_stab | composite_score | rank | selected | failure_reason | selection_note |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| 0 | true | OK | false | true | -4.322652 | 1.000000 | 0.400500 | 0.680158 | 0.000000 | -0.623594 | 0.018855 | 3 | false |  |  |
| 1 | true | OK | false | true | -4.354386 | 1.000000 | 0.450000 | 0.058334 | 0.000000 | 2.257411 | 0.771915 | 1 | true |  |  |
| 2 | true | OK | false | true | -4.318843 | 1.000000 | 0.392000 | 0.754798 | 0.000000 | -1.118312 | -0.121171 | 4 | false |  |  |
| 3 | true | OK | false | true | -4.281862 | 1.000000 | 0.415000 | 1.479436 | 0.000000 | 0.220337 | 0.566591 | 2 | false |  |  |
| 6 | true | OK | false | true | -4.369976 | 1.000000 | 0.404500 | -0.247152 | 0.000000 | -0.390786 | -0.212646 | 5 | false |  |  |
| 9 | true | OK | false | true | -4.427219 | 1.000000 | 0.409000 | -1.368826 | 0.000000 | -0.128876 | -0.499234 | 6 | false |  |  |
| 12 | true | OK | false | true | -4.426603 | 1.000000 | 0.407500 | -1.356748 | 0.000000 | -0.216179 | -0.524309 | 7 | false |  |  |

## Supplementary Identification Context
- This section is non-authoritative and cannot change the official selected `d`.
| d | rank_eligible | mean_admissible_candidates | shadow_score | shadow_rank | fx_to_ex_mean | demand_to_y_mean | fx_to_y_mean | demand_to_ex_mean | note |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 0 | true | 8.000000 | 0.910927 | 5 | 0.526122 | 0.388702 | 0.124810 | 0.223316 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |
| 1 | true | 8.000000 | 0.934963 | 4 | 0.518546 | 0.403006 | 0.120797 | 0.218930 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |
| 2 | true | 8.000000 | 0.898720 | 6 | 0.509051 | 0.385472 | 0.126924 | 0.229373 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |
| 3 | true | 8.000000 | 0.961060 | 2 | 0.502834 | 0.415252 | 0.114628 | 0.220008 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |
| 6 | true | 8.000000 | 0.981784 | 1 | 0.519348 | 0.418571 | 0.119401 | 0.221146 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |
| 9 | true | 8.000000 | 0.880646 | 7 | 0.504709 | 0.389006 | 0.122941 | 0.234593 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |
| 12 | true | 8.000000 | 0.946518 | 3 | 0.501550 | 0.434344 | 0.118667 | 0.244891 | NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY |

## Notes
- Zero-variance z-score fallback applied to: z_sign
