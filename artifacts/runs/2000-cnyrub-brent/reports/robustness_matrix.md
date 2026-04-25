# Phase 8 Robustness Matrix

This summary is rendered from the authoritative machine-readable Phase 8 matrix.

## Run Surface
- Phase: `phase8_robustness_suite`
- Run id: `2000-cnyrub-brent`
- Phase 8 status: `FAILED_REQUIRED_BRANCHES`
- Selected transition window: `9`

## Branch Results
| branch_id | status | failure_reason | artifact_path |
|---|---|---|---|
| lag_p3 | PASSED |  | reports/robustness/lag_p3.json |
| lag_p4 | PASSED |  | reports/robustness/lag_p4.json |
| lag_p6 | PASSED |  | reports/robustness/lag_p6.json |
| fevd_dominance | FAILED | FEVD_DOMINANCE_THRESHOLD_NOT_MET: posterior median FEVD shares fell below 0.25 for monetary->i, demand->y. | reports/robustness/fevd_dominance.json |
| ruonia_first_difference | PASSED |  | reports/robustness/ruonia_first_difference.json |
| nonlinear_exchange_rate_lags | PASSED |  | reports/robustness/nonlinear_exchange_rate_lags.json |
| nonlinear_all_lags | PASSED |  | reports/robustness/nonlinear_all_lags.json |
| brent_exogenous_varx | PASSED |  | reports/robustness/brent_exogenous_varx.json |
| stan_bvar_robustness | FAILED_RUNTIME_BACKEND | STAN_BACKEND_EXECUTION_FAILURE: Argument "refresh" must be a positive integer value, found 0. | reports/robustness/stan_bvar_robustness.json |

## Failure Summary
- Failure reason: fevd_dominance: FEVD_DOMINANCE_THRESHOLD_NOT_MET: posterior median FEVD shares fell below 0.25 for monetary->i, demand->y. | stan_bvar_robustness: STAN_BACKEND_EXECUTION_FAILURE: Argument "refresh" must be a positive integer value, found 0.
- Required branch failures: fevd_dominance, stan_bvar_robustness
