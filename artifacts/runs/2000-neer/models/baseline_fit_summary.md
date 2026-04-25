# Phase 3 Baseline Fit Summary

This summary is rendered from the machine-readable Phase 3 workflow artifacts.

## Run Surface
- Phase: `phase3_baseline_bvar`
- Break date: `2022-03`
- Lag order: `2`
- Variable order: `pi, i, y, ex`
- Seed: `20260308`
- Exchange-rate variant: `baseline`
- Exchange-rate source: `NEER_BIS_2000`
- Exchange-rate formula: `-100 * Delta log(NEER_BIS_2000)`
- Positive-`ex` interpretation: Positive ex means RUB depreciation; NEER appreciation is inverted by construction.

## Phase 2 Input Panel
- Coverage: `2015-02-28` to `2025-12-31`
- Rows: `131`

## Pre-Break Calibration
- Coverage: `2015-02-28` to `2022-02-28`
- Raw rows: `85`
- Effective rows after lags: `83`
- Selected overall tightness: `0.400000`
- Selected log marginal likelihood: `-401.503953`
- Calibration grid points evaluated: `40`
- Prior variance assumption provenance: `.agent/references/Phase3_Minnesota_Prior_Assumption_2026-03-14.md`

## Transition-Window Candidates
- Candidate adequacy provenance: `.agent/references/Transition_Window_Hard_Ranking_Filter_2026-03-14.md`

| d | start | end | raw_rows | effective_rows | adequacy_status | excluded_from_ranking | feasible | failure_reason |
|---|---|---|---:|---:|---|---:|---:|---|
| 0 | 2022-03-31 | 2025-12-31 | 46 | 44 | OK | false | true |  |
| 1 | 2022-04-30 | 2025-12-31 | 45 | 43 | OK | false | true |  |
| 2 | 2022-05-31 | 2025-12-31 | 44 | 42 | OK | false | true |  |
| 3 | 2022-06-30 | 2025-12-31 | 43 | 41 | OK | false | true |  |
| 6 | 2022-09-30 | 2025-12-31 | 40 | 38 | OK | false | true |  |
| 9 | 2022-12-31 | 2025-12-31 | 37 | 35 | OK | false | true |  |
| 12 | 2023-03-31 | 2025-12-31 | 34 | 32 | OK | false | true |  |

## Notes
- No Phase 3 notes recorded.
