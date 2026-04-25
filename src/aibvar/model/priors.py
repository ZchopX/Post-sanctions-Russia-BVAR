"""Minnesota prior construction and pre-break tightness calibration."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite, pi
from typing import Iterable

import numpy as np
from scipy.special import multigammaln


DEFAULT_LAMBDA_CROSS = 0.5
DEFAULT_ALPHA = 2.0
DEFAULT_INTERCEPT_VARIANCE = 1_000_000.0
DEFAULT_TIGHTNESS_GRID: tuple[float, ...] = tuple(
    float(value) for value in np.linspace(0.05, 2.00, 40)
)


@dataclass(frozen=True)
class ConjugatePrior:
    """Generic conjugate matrix-normal inverse-Wishart prior surface."""

    prior_mean: np.ndarray
    prior_row_cov: np.ndarray
    inverse_prior_row_cov: np.ndarray
    scale_matrix: np.ndarray
    degrees_of_freedom: int
    variable_names: tuple[str, ...]
    regressor_labels: tuple[str, ...]


@dataclass(frozen=True)
class MinnesotaPrior(ConjugatePrior):
    """Minnesota-style conjugate prior with calibration metadata."""

    innovation_scales: np.ndarray
    overall_tightness: float
    lambda_cross: float
    alpha: float
    intercept_variance: float
    variable_names: tuple[str, ...]
    regressor_labels: tuple[str, ...]


@dataclass(frozen=True)
class TightnessGridPoint:
    """One marginal-likelihood evaluation from the tightness grid."""

    overall_tightness: float
    log_marginal_likelihood: float


@dataclass(frozen=True)
class TightnessCalibrationResult:
    """Dense-grid empirical-Bayes calibration result."""

    selected_tightness: float
    selected_log_marginal_likelihood: float
    grid_points: tuple[TightnessGridPoint, ...]
    innovation_scales: np.ndarray
    lambda_cross: float
    alpha: float
    intercept_variance: float


def estimate_innovation_scales(response_matrix: np.ndarray) -> np.ndarray:
    """Estimate positive per-series innovation scales for Minnesota shrinkage."""
    array = np.asarray(response_matrix, dtype=float)
    if array.ndim != 2 or array.shape[1] == 0:
        raise ValueError("response_matrix must be a two-dimensional array with columns.")

    scales = np.empty(array.shape[1], dtype=float)
    for column_index in range(array.shape[1]):
        series = array[:, column_index]
        if series.shape[0] < 3:
            scale = float(np.std(series, ddof=0))
        else:
            y = series[1:]
            x = np.column_stack([np.ones(series.shape[0] - 1), series[:-1]])
            coefficients, _, _, _ = np.linalg.lstsq(x, y, rcond=None)
            residuals = y - (x @ coefficients)
            scale = float(np.std(residuals, ddof=x.shape[1]))

        if not isfinite(scale) or scale <= 0.0:
            scale = float(np.std(series, ddof=0))
        if not isfinite(scale) or scale <= 0.0:
            scale = 1.0
        scales[column_index] = scale
    return scales


def build_minnesota_prior(
    *,
    variable_names: tuple[str, ...],
    regressor_labels: tuple[str, ...],
    lag_order: int,
    overall_tightness: float,
    innovation_scales: np.ndarray,
    lambda_cross: float = DEFAULT_LAMBDA_CROSS,
    alpha: float = DEFAULT_ALPHA,
    intercept_variance: float = DEFAULT_INTERCEPT_VARIANCE,
) -> MinnesotaPrior:
    """Build the locked Minnesota-style conjugate prior for the pre-break VAR."""
    if overall_tightness <= 0.0:
        raise ValueError("overall_tightness must be > 0.")
    if lag_order <= 0:
        raise ValueError("lag_order must be >= 1.")
    if len(variable_names) == 0:
        raise ValueError("variable_names must be non-empty.")
    if regressor_labels[0] != "const":
        raise ValueError("regressor_labels must start with 'const'.")
    if len(regressor_labels) != 1 + (len(variable_names) * lag_order):
        raise ValueError("regressor_labels length does not match lag_order and variables.")

    scales = np.asarray(innovation_scales, dtype=float)
    if scales.shape != (len(variable_names),):
        raise ValueError("innovation_scales shape does not match variable count.")
    if np.any(~np.isfinite(scales)) or np.any(scales <= 0.0):
        raise ValueError("innovation_scales must contain finite positive values only.")
    if lambda_cross <= 0.0:
        raise ValueError("lambda_cross must be > 0.")
    if alpha <= 0.0:
        raise ValueError("alpha must be > 0.")
    if intercept_variance <= 0.0:
        raise ValueError("intercept_variance must be > 0.")

    variable_count = len(variable_names)
    regressor_count = len(regressor_labels)
    prior_mean = np.zeros((regressor_count, variable_count), dtype=float)
    row_variances = np.empty(regressor_count, dtype=float)
    row_variances[0] = intercept_variance
    # The conjugate matrix-normal form shares row covariance across equations, so the
    # locked cross-lag shrinkage enters as a common lag-row multiplier rather than an
    # equation-specific own-vs-cross variance split.
    cross_lag_multiplier = (1.0 + ((variable_count - 1) * (lambda_cross**2))) / variable_count

    for lag in range(1, lag_order + 1):
        for source_index in range(variable_count):
            row_index = 1 + ((lag - 1) * variable_count) + source_index
            row_variances[row_index] = (
                (overall_tightness**2)
                * cross_lag_multiplier
                / ((lag ** (2.0 * alpha)) * (scales[source_index] ** 2))
            )

    ruonia_index = variable_names.index("i")
    prior_mean[1 + ruonia_index, ruonia_index] = 1.0

    prior_row_cov = np.diag(row_variances)
    inverse_prior_row_cov = np.diag(1.0 / row_variances)
    degrees_of_freedom = variable_count + 2
    scale_matrix = np.diag(scales**2)
    return MinnesotaPrior(
        prior_mean=prior_mean,
        prior_row_cov=prior_row_cov,
        inverse_prior_row_cov=inverse_prior_row_cov,
        scale_matrix=scale_matrix,
        degrees_of_freedom=degrees_of_freedom,
        innovation_scales=scales,
        overall_tightness=float(overall_tightness),
        lambda_cross=float(lambda_cross),
        alpha=float(alpha),
        intercept_variance=float(intercept_variance),
        variable_names=variable_names,
        regressor_labels=regressor_labels,
    )


def evaluate_log_marginal_likelihood(
    *,
    design_matrix: np.ndarray,
    response_matrix: np.ndarray,
    prior: MinnesotaPrior,
) -> float:
    """Evaluate the closed-form matrix-normal inverse-Wishart marginal likelihood."""
    x = np.asarray(design_matrix, dtype=float)
    y = np.asarray(response_matrix, dtype=float)
    if x.ndim != 2 or y.ndim != 2 or x.shape[0] != y.shape[0]:
        raise ValueError("design_matrix and response_matrix must share row count.")
    if x.shape[1] != prior.prior_mean.shape[0] or y.shape[1] != prior.prior_mean.shape[1]:
        raise ValueError("Prior dimensions do not match design/response matrices.")

    xtx = x.T @ x
    xty = x.T @ y
    v0_inv = prior.inverse_prior_row_cov
    vn_inv = xtx + v0_inv
    vn = np.linalg.inv(vn_inv)
    bn = vn @ (xty + (v0_inv @ prior.prior_mean))
    residuals = y - (x @ bn)
    centered = bn - prior.prior_mean
    sn = prior.scale_matrix + (residuals.T @ residuals) + (centered.T @ v0_inv @ centered)
    sn = 0.5 * (sn + sn.T)
    nu_n = prior.degrees_of_freedom + x.shape[0]

    sign_v0, logdet_v0 = np.linalg.slogdet(prior.prior_row_cov)
    sign_vn, logdet_vn = np.linalg.slogdet(vn)
    sign_s0, logdet_s0 = np.linalg.slogdet(prior.scale_matrix)
    sign_sn, logdet_sn = np.linalg.slogdet(sn)
    if min(sign_v0, sign_vn, sign_s0, sign_sn) <= 0:
        raise ValueError("Marginal-likelihood matrices must be positive definite.")

    variable_count = y.shape[1]
    observation_count = y.shape[0]
    return float(
        -(observation_count * variable_count / 2.0) * np.log(pi)
        + (variable_count / 2.0) * (logdet_vn - logdet_v0)
        + (prior.degrees_of_freedom / 2.0) * logdet_s0
        - (nu_n / 2.0) * logdet_sn
        + multigammaln(nu_n / 2.0, variable_count)
        - multigammaln(prior.degrees_of_freedom / 2.0, variable_count)
    )


def calibrate_overall_tightness(
    *,
    design_matrix: np.ndarray,
    response_matrix: np.ndarray,
    variable_names: tuple[str, ...],
    regressor_labels: tuple[str, ...],
    lag_order: int,
    tightness_grid: Iterable[float] | None = None,
    lambda_cross: float = DEFAULT_LAMBDA_CROSS,
    alpha: float = DEFAULT_ALPHA,
    intercept_variance: float = DEFAULT_INTERCEPT_VARIANCE,
) -> TightnessCalibrationResult:
    """Run dense-grid empirical-Bayes marginal-likelihood calibration."""
    grid_values = tuple(DEFAULT_TIGHTNESS_GRID if tightness_grid is None else tightness_grid)
    if not grid_values:
        raise ValueError("tightness_grid must contain at least one value.")

    innovation_scales = estimate_innovation_scales(response_matrix=response_matrix)
    grid_points: list[TightnessGridPoint] = []
    for value in grid_values:
        tightness = float(value)
        prior = build_minnesota_prior(
            variable_names=variable_names,
            regressor_labels=regressor_labels,
            lag_order=lag_order,
            overall_tightness=tightness,
            innovation_scales=innovation_scales,
            lambda_cross=lambda_cross,
            alpha=alpha,
            intercept_variance=intercept_variance,
        )
        log_ml = evaluate_log_marginal_likelihood(
            design_matrix=design_matrix,
            response_matrix=response_matrix,
            prior=prior,
        )
        grid_points.append(
            TightnessGridPoint(
                overall_tightness=tightness,
                log_marginal_likelihood=log_ml,
            )
        )

    selected_point = max(grid_points, key=lambda point: point.log_marginal_likelihood)
    return TightnessCalibrationResult(
        selected_tightness=selected_point.overall_tightness,
        selected_log_marginal_likelihood=selected_point.log_marginal_likelihood,
        grid_points=tuple(grid_points),
        innovation_scales=innovation_scales,
        lambda_cross=float(lambda_cross),
        alpha=float(alpha),
        intercept_variance=float(intercept_variance),
    )
