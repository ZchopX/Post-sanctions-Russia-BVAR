# Phase 2 Data QC Report

## Source Snapshot
- Workbook: `D:\PythonProjects\AI_BVAR\Data\all_data.xlsx`
- Sheet: `alldata`
- SHA256: `e635dd5e9a75f36d90c82d1991586d551e320c6dce396d74c52f6d8c76bf507a`
- Source rows: `468`
- Source columns: `20`

## Transformation Summary
- Sample window: `2015-01-31` to `2025-12-31`
- Rows after sample filter: `132`
- Rows after transform: `132`
- Exchange-rate variant: `cnyrub` via `RUBCNY`
- Exchange-rate formula: `+100 * Delta log(RUBCNY)`
- Positive-direction interpretation: Positive ex means RUB depreciation; a higher RUBCNY level is a weaker RUB.
- Strict missing policy: No interpolation, no forward-fill, no backward-fill.
- Supplementary Brent exogenous artifact: `100 * Delta log(Brent)` with readiness `READY`.

## Supplementary Exogenous Series
- Formula: `100 * Delta log(Brent)`
- Coverage: `2015-01-31` to `2025-12-31`
- Missing rows after transform: `4`
- Non-positive Brent values set to `NA` before log: `0`

## Raw Seasonality Policy Exclusions
| series | status | reason |
|---|---|---|
| ruonia_raw | policy_excluded | Financial/raw-rate input is excluded from seasonal adjustment policy. |
| neer_raw | policy_excluded | Financial/raw-rate input is excluded from seasonal adjustment policy. |

## Raw Seasonality Diagnostics
| series | status | backend | adjusted | diagnostic | p_value |
|---|---|---|---:|---|---:|
| cpi_raw | seasonality_detected | tramoseats_rjdemetra | true | combined_seasonality_test | NA |
| activity_raw | seasonality_detected | tramoseats_rjdemetra | true | combined_seasonality_test | NA |

## Residual Seasonality Diagnostics
| series | status | backend | diagnostic | p_value |
|---|---|---|---|---:|
| cpi_raw | no_residual_seasonality_detected | tramoseats_rjdemetra | residual_seasonality_test | 0.3204 |
| activity_raw | no_residual_seasonality_detected | tramoseats_rjdemetra | residual_seasonality_test | 0.9677 |

## Missingness
| variable | missing_count | missing_share |
|---|---:|---:|
| pi | 0 | 0.0000 |
| i | 0 | 0.0000 |
| y | 0 | 0.0000 |
| ex | 1 | 0.0076 |

## Outlier Flags (Detect-Only)
- Method: `zscore`
| variable | date | value | zscore |
|---|---|---:|---:|
| ex | 2015-08-31 | -159.017233 | -3.4906 |
| ex | 2015-10-31 | 186.200820 | 4.0997 |
| ex | 2015-11-30 | -150.802734 | -3.3100 |
| ex | 2022-05-31 | 179.818797 | 3.9593 |
| ex | 2023-01-31 | -203.692404 | -4.4729 |
| pi | 2015-01-31 | 3.460100 | 3.9080 |
| pi | 2022-03-31 | 7.574300 | 9.4450 |
| y | 2020-03-31 | -3.161900 | -4.1226 |
| y | 2020-04-30 | -3.386200 | -4.3785 |

## Stationarity Diagnostics
| series | combined_status | adf_p_value | kpss_p_value | warning |
|---|---|---:|---:|---|
| pi | stationary_supported | 0.0000 | 0.1000 | The test statistic is outside of the range of p-values available in the
look-up table. The actual p-value is greater than the p-value returned.
 |
| i | nonstationary_supported | 0.4401 | 0.0150 |  |
| y | stationary_supported | 0.0006 | 0.1000 | The test statistic is outside of the range of p-values available in the
look-up table. The actual p-value is greater than the p-value returned.
 |
| ex | stationary_supported | 0.0000 | 0.1000 | The test statistic is outside of the range of p-values available in the
look-up table. The actual p-value is greater than the p-value returned.
 |

## Coverage
- Working transformed rows: `132`
- Complete-case contiguous rows: `131`
- Effective contiguous coverage: `2015-02-28` to `2025-12-31`

## Warnings
- No QC warnings triggered.
