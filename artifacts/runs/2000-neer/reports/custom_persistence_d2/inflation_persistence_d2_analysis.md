# 2000-neer Inflation Persistence Re-Analysis (d=2)

- Official Phase 5 selected transition window: `d=1`.
- Custom persistence-analysis transition window: `d=2`.
- Official post-break window start: `2022-04-30`.
- Custom d=2 post-break window start: `2022-05-31`.

## Direct AR(1)
- Pre-break AR(1): `0.5888`.
- Official d=1 post-break AR(1): `0.5909`.
- Custom d=2 post-break AR(1): `0.7935`.
- d=2 minus pre-break: `0.2047`.
- d=2 minus official d=1: `0.2026`.

## BVAR Own-Lag Proxies
- `pi_lag1` median: pre-break `0.5741`, d=2 `0.5997`.
- `pi_lag1 + pi_lag2` median: pre-break `0.5962`, d=2 `0.6104`.

## Interpretation
- Under the custom d=2 window, inflation persistence is materially higher than both the pre-break value and the current official d=1 split.
- The practical difference comes from excluding `2022-04`, which pulls the direct post-break AR(1) estimate down when it is included.

## Outputs
- Figure: `artifacts/runs/2000-neer/reports/figures/inflation_persistence_d2_analysis.png`.
- JSON summary: `artifacts/runs/2000-neer/reports/custom_persistence_d2/inflation_persistence_d2_analysis.json`.
