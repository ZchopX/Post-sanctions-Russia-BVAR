# Phase 9 Extension Summary

This summary is rendered from the machine-readable Phase 9 extension artifacts.

## Phase Status
- Phase: `phase9_rolling_persistence_and_anchor_erpt`
- Status: `COMPLETED_PARTIAL_OUTPUTS`
- Exchange-rate variant: `baseline`
- Exchange-rate source: `NEER_BIS_2000`
- Exchange-rate formula: `-100 * Delta log(NEER_BIS_2000)`
- Positive-`ex` interpretation: Positive ex means RUB depreciation; NEER appreciation is inverted by construction.
- Failure reason: none
- Rolling completed windows: `180`
- Rolling incomplete windows: `82`
- Anchor ERPT completed windows: `4`
- Anchor ERPT incomplete windows: `0`

## Rolling Persistence
- CSV: `rolling_persistence_series.csv`
- Incomplete rolling windows: `82`

## Anchor-Window ERPT
- Summary CSV: `anchor_window_erpt_summary_tables.csv`
- Warning log CSV: `anchor_window_erpt_warning_log.csv`
- Draw payload: `anchor_window_erpt_draws.npz`
- Incomplete anchors: `0`

## Notes
- Some configured rolling windows were skipped or failed and/or some anchor-window ERPT surfaces were skipped or failed, but remaining completed extension outputs are still usable for descriptive Phase 10 reporting.
