"""Phase 7.2 persistence estimator core for the baseline ex-post workflow."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

from aibvar.metrics.lp_validation import (
    METRIC_TYPE_HALF_LIFE,
    PHASE7_METHOD_ASSUMPTION_REFERENCE,
    Phase7RegimeSlice,
    build_required_regime_failure_reason,
    derive_persistence_bootstrap_seed,
)
from aibvar.reporting.intervals import summarize_draw_vector


METRIC_TYPE_AR1_COEFFICIENT = "ar1_coefficient"
METRIC_TYPE_SUM_AR_COEFFICIENTS = "sum_ar_coefficients"
PERSISTENCE_SUMMARY_PERCENTILES: tuple[float, float, float] = (50.0, 16.0, 84.0)
@dataclass(frozen=True)
class AutoregressiveFitResult:
    """Observed-sample or bootstrap AR(p) fit with stable metadata."""

    lag_order: int
    intercept: float
    coefficients: np.ndarray
    fitted_values: np.ndarray
    residuals: np.ndarray
    sample_size: int
    effective_observations: int
    bic: float


@dataclass(frozen=True)
class ObservedRegimePersistence:
    """Observed-sample persistence metrics for one locked regime."""

    regime: str
    row_count: int
    ar1_fit: AutoregressiveFitResult
    selected_ar_fit: AutoregressiveFitResult
    ar1_coefficient: float
    sum_ar_coefficients: float
    half_life: float | None
    selected_lag_order: int


@dataclass(frozen=True)
class PersistenceBootstrapDraws:
    """Bootstrap draw arrays for one locked regime."""

    regime: str
    replication_count: int
    base_seed: int
    ar1_coefficient_draws: np.ndarray
    sum_ar_coefficients_draws: np.ndarray
    half_life_draws: np.ndarray
    selected_lag_order_draws: np.ndarray


@dataclass(frozen=True)
class RegimePersistenceResult:
    """Complete Phase 7.2 pure-metrics surface for one regime."""

    regime: str
    observed_sample: ObservedRegimePersistence
    bootstrap_draws: PersistenceBootstrapDraws
    summary_records: list[dict[str, Any]]


def _coerce_series(inflation_series: Sequence[float] | np.ndarray) -> np.ndarray:
    values = np.asarray(inflation_series, dtype=float)
    if values.ndim != 1:
        raise ValueError("inflation_series must be one-dimensional.")
    if values.size < 2:
        raise ValueError("inflation_series must contain at least two observations.")
    if not np.isfinite(values).all():
        raise ValueError("inflation_series must contain finite values only.")
    return values


def _build_autoregression_design(
    inflation_series: np.ndarray, lag_order: int
) -> tuple[np.ndarray, np.ndarray]:
    if lag_order <= 0:
        raise ValueError("lag_order must be >= 1.")
    if inflation_series.size <= lag_order:
        raise ValueError("inflation_series does not contain enough rows for lag_order.")

    response = inflation_series[lag_order:]
    design = np.ones((response.shape[0], lag_order + 1), dtype=float)
    for lag in range(1, lag_order + 1):
        design[:, lag] = inflation_series[lag_order - lag : inflation_series.size - lag]
    return response, design


def fit_autoregression(
    inflation_series: Sequence[float] | np.ndarray, lag_order: int
) -> AutoregressiveFitResult:
    """Fit AR(p) with intercept by least squares."""
    values = _coerce_series(inflation_series)
    response, design = _build_autoregression_design(values, lag_order)
    coefficients, _, _, _ = np.linalg.lstsq(design, response, rcond=None)
    fitted_values = design @ coefficients
    residuals = response - fitted_values
    innovation_variance = float(np.mean(residuals**2))
    if not np.isfinite(innovation_variance) or innovation_variance <= 0.0:
        innovation_variance = float(np.finfo(float).tiny)

    effective_observations = int(response.shape[0])
    bic = float(
        effective_observations * np.log(innovation_variance)
        + (lag_order + 1) * np.log(effective_observations)
    )
    return AutoregressiveFitResult(
        lag_order=lag_order,
        intercept=float(coefficients[0]),
        coefficients=np.asarray(coefficients[1:], dtype=float),
        fitted_values=np.asarray(fitted_values, dtype=float),
        residuals=np.asarray(residuals, dtype=float),
        sample_size=int(values.shape[0]),
        effective_observations=effective_observations,
        bic=bic,
    )


def select_bic_autoregression(
    inflation_series: Sequence[float] | np.ndarray, p_max: int
) -> AutoregressiveFitResult:
    """Select the feasible AR(p) lag by BIC, breaking exact ties toward the smaller lag."""
    values = _coerce_series(inflation_series)
    if p_max <= 0:
        raise ValueError("p_max must be >= 1.")

    max_feasible_lag = min(int(p_max), int(values.shape[0] - 1))
    if max_feasible_lag < 1:
        raise ValueError("No feasible AR(p) lag exists for the provided inflation series.")

    best_fit: AutoregressiveFitResult | None = None
    for lag_order in range(1, max_feasible_lag + 1):
        fit = fit_autoregression(values, lag_order)
        if best_fit is None:
            best_fit = fit
            continue
        if fit.bic < best_fit.bic or (
            fit.bic == best_fit.bic and fit.lag_order < best_fit.lag_order
        ):
            best_fit = fit

    if best_fit is None:
        raise RuntimeError("BIC lag selection did not evaluate any feasible lags.")
    return best_fit


def compute_half_life(ar1_coefficient: float) -> float | None:
    """Compute the locked Phase 7 half-life from a fixed AR(1) coefficient."""
    rho = float(ar1_coefficient)
    if not np.isfinite(rho):
        return None
    if rho <= 0.0 or rho >= 1.0:
        return None
    return float(np.log(0.5) / np.log(rho))


def _build_summary_record(
    *,
    regime: str,
    metric_type: str,
    draw_values: np.ndarray,
) -> dict[str, Any]:
    summary = summarize_draw_vector(np.asarray(draw_values, dtype=float))

    return {
        "regime": regime,
        "metric_type": metric_type,
        "point_estimate": summary["point_estimate"],
        "interval_lower": summary["interval_lower"],
        "interval_upper": summary["interval_upper"],
        "valid_draws_share": float(summary["valid_draws_share"]),
    }


def build_persistence_summary_records(
    *,
    regime: str,
    bootstrap_draws: PersistenceBootstrapDraws,
) -> list[dict[str, Any]]:
    """Build Phase 7.2 summary rows from bootstrap draws only."""
    return [
        _build_summary_record(
            regime=regime,
            metric_type=METRIC_TYPE_AR1_COEFFICIENT,
            draw_values=bootstrap_draws.ar1_coefficient_draws,
        ),
        _build_summary_record(
            regime=regime,
            metric_type=METRIC_TYPE_SUM_AR_COEFFICIENTS,
            draw_values=bootstrap_draws.sum_ar_coefficients_draws,
        ),
        _build_summary_record(
            regime=regime,
            metric_type=METRIC_TYPE_HALF_LIFE,
            draw_values=bootstrap_draws.half_life_draws,
        ),
    ]


def simulate_recursive_wild_bootstrap_series(
    *,
    observed_series: np.ndarray,
    selected_fit: AutoregressiveFitResult,
    seed: int,
) -> np.ndarray:
    lag_order = int(selected_fit.lag_order)
    bootstrap_series = np.array(observed_series, dtype=float, copy=True)
    rng = np.random.default_rng(seed)
    multipliers = rng.integers(0, 2, size=selected_fit.residuals.shape[0], dtype=int)
    multipliers = (2 * multipliers) - 1
    bootstrap_residuals = selected_fit.residuals * multipliers

    for index in range(lag_order, bootstrap_series.shape[0]):
        lagged_values = bootstrap_series[index - lag_order : index][::-1]
        bootstrap_series[index] = (
            selected_fit.intercept
            + float(np.dot(selected_fit.coefficients, lagged_values))
            + bootstrap_residuals[index - lag_order]
        )
    return bootstrap_series


def estimate_regime_persistence(
    *,
    regime_slice: Phase7RegimeSlice,
    inflation_series: Sequence[float] | np.ndarray,
    p_max: int,
    bootstrap_replications: int,
    base_seed: int,
) -> RegimePersistenceResult:
    """Estimate the locked observed-sample and bootstrap persistence surface for one regime."""
    values = _coerce_series(inflation_series)
    if regime_slice.row_count != int(values.shape[0]):
        raise ValueError(
            "regime_slice.row_count must match the provided inflation_series length."
        )
    if not regime_slice.ar1_feasible:
        raise ValueError(build_required_regime_failure_reason(regime_slice.regime))
    if p_max <= 0:
        raise ValueError("p_max must be >= 1.")
    if bootstrap_replications <= 0:
        raise ValueError("bootstrap_replications must be >= 1.")

    observed_ar1_fit = fit_autoregression(values, lag_order=1)
    observed_selected_fit = select_bic_autoregression(values, p_max=p_max)
    observed_ar1_coefficient = float(observed_ar1_fit.coefficients[0])
    observed_half_life = compute_half_life(observed_ar1_coefficient)
    observed_sample = ObservedRegimePersistence(
        regime=regime_slice.regime,
        row_count=regime_slice.row_count,
        ar1_fit=observed_ar1_fit,
        selected_ar_fit=observed_selected_fit,
        ar1_coefficient=observed_ar1_coefficient,
        sum_ar_coefficients=float(np.sum(observed_selected_fit.coefficients)),
        half_life=observed_half_life,
        selected_lag_order=observed_selected_fit.lag_order,
    )

    ar1_draws = np.empty(bootstrap_replications, dtype=float)
    lag_sum_draws = np.empty(bootstrap_replications, dtype=float)
    half_life_draws = np.empty(bootstrap_replications, dtype=float)
    selected_lag_draws = np.empty(bootstrap_replications, dtype=int)

    for replication_index in range(bootstrap_replications):
        replication_seed = derive_persistence_bootstrap_seed(
            base_seed=base_seed,
            regime=regime_slice.regime,
            replication_index=replication_index,
        )
        bootstrap_series = simulate_recursive_wild_bootstrap_series(
            observed_series=values,
            selected_fit=observed_selected_fit,
            seed=replication_seed,
        )
        bootstrap_selected_fit = select_bic_autoregression(bootstrap_series, p_max=p_max)
        bootstrap_ar1_fit = fit_autoregression(bootstrap_series, lag_order=1)
        bootstrap_ar1_coefficient = float(bootstrap_ar1_fit.coefficients[0])
        bootstrap_half_life = compute_half_life(bootstrap_ar1_coefficient)

        ar1_draws[replication_index] = bootstrap_ar1_coefficient
        lag_sum_draws[replication_index] = float(np.sum(bootstrap_selected_fit.coefficients))
        half_life_draws[replication_index] = (
            np.nan if bootstrap_half_life is None else bootstrap_half_life
        )
        selected_lag_draws[replication_index] = int(bootstrap_selected_fit.lag_order)

    bootstrap_draws = PersistenceBootstrapDraws(
        regime=regime_slice.regime,
        replication_count=bootstrap_replications,
        base_seed=int(base_seed),
        ar1_coefficient_draws=ar1_draws,
        sum_ar_coefficients_draws=lag_sum_draws,
        half_life_draws=half_life_draws,
        selected_lag_order_draws=selected_lag_draws,
    )
    return RegimePersistenceResult(
        regime=regime_slice.regime,
        observed_sample=observed_sample,
        bootstrap_draws=bootstrap_draws,
        summary_records=build_persistence_summary_records(
            regime=regime_slice.regime,
            bootstrap_draws=bootstrap_draws,
        ),
    )


__all__ = [
    "AutoregressiveFitResult",
    "METRIC_TYPE_AR1_COEFFICIENT",
    "METRIC_TYPE_HALF_LIFE",
    "METRIC_TYPE_SUM_AR_COEFFICIENTS",
    "ObservedRegimePersistence",
    "PERSISTENCE_SUMMARY_PERCENTILES",
    "PHASE7_METHOD_ASSUMPTION_REFERENCE",
    "PersistenceBootstrapDraws",
    "RegimePersistenceResult",
    "build_persistence_summary_records",
    "compute_half_life",
    "estimate_regime_persistence",
    "fit_autoregression",
    "select_bic_autoregression",
    "simulate_recursive_wild_bootstrap_series",
]
