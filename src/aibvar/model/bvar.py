"""Pre-break conjugate BVAR engine for Phase 3.1."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd
from scipy.stats import invwishart

from aibvar._config import parse_month_end, read_required
from aibvar.model.priors import (
    ConjugatePrior,
    MinnesotaPrior,
    TightnessCalibrationResult,
    build_minnesota_prior,
    calibrate_overall_tightness,
)


VARIABLE_ORDER: tuple[str, ...] = ("pi", "i", "y", "ex")


@dataclass(frozen=True)
class VARSample:
    """Generic VAR panel sample with fixed variable ordering."""

    panel: pd.DataFrame
    variable_names: tuple[str, ...]


@dataclass(frozen=True)
class PreBreakSample(VARSample):
    """Pre-break sample extracted from the Phase 2 final panel."""

    break_date: pd.Timestamp


@dataclass(frozen=True)
class VARDesignMatrix:
    """Lagged VAR design and response matrices with labels."""

    response_matrix: np.ndarray
    design_matrix: np.ndarray
    response_dates: tuple[pd.Timestamp, ...]
    regressor_labels: tuple[str, ...]
    variable_names: tuple[str, ...]
    lag_order: int


@dataclass(frozen=True)
class BVARPosterior:
    """Posterior parameters for the conjugate matrix-normal inverse-Wishart BVAR."""

    posterior_mean: np.ndarray
    posterior_row_cov: np.ndarray
    inverse_posterior_row_cov: np.ndarray
    posterior_scale_matrix: np.ndarray
    posterior_degrees_of_freedom: int
    prior: ConjugatePrior
    observation_count: int
    response_dates: tuple[pd.Timestamp, ...]
    variable_names: tuple[str, ...]
    regressor_labels: tuple[str, ...]
    lag_order: int


@dataclass(frozen=True)
class PosteriorDraws:
    """Posterior draws with stable array layout for later Phase 3 stages."""

    coefficient_draws: np.ndarray
    covariance_draws: np.ndarray
    variable_names: tuple[str, ...]
    regressor_labels: tuple[str, ...]
    lag_order: int


@dataclass(frozen=True)
class PreBreakFitResult:
    """Pre-break fit surface for later Phase 3.2 and 3.3 reuse."""

    sample: PreBreakSample
    design: VARDesignMatrix
    calibration: TightnessCalibrationResult
    prior: MinnesotaPrior
    posterior: BVARPosterior
    draws: PosteriorDraws


@dataclass(frozen=True)
class FixedSampleFitResult:
    """Fixed-sample fit surface for reusable baseline-style BVAR estimation."""

    sample: VARSample
    design: VARDesignMatrix
    calibration: TightnessCalibrationResult
    prior: MinnesotaPrior
    posterior: BVARPosterior
    draws: PosteriorDraws


def extract_pre_break_sample(
    final_panel: pd.DataFrame, config: Mapping[str, Any]
) -> PreBreakSample:
    """Extract the deterministic pre-break panel using the locked break date."""
    required_columns = ("date",) + VARIABLE_ORDER
    missing_columns = [column for column in required_columns if column not in final_panel]
    if missing_columns:
        raise ValueError(f"final_panel missing required columns: {missing_columns}")
    if not pd.api.types.is_datetime64_any_dtype(final_panel["date"]):
        raise ValueError("final_panel column 'date' must be datetime64-like.")

    break_date = parse_month_end(
        value=str(read_required(config, "model.break_date")),
        config_key="model.break_date",
    )
    panel = final_panel.loc[final_panel["date"] < break_date, list(required_columns)].copy()
    panel = panel.sort_values("date", kind="stable").reset_index(drop=True)
    if panel.empty:
        raise ValueError("Pre-break sample is empty after applying break-date split.")
    return PreBreakSample(panel=panel, break_date=break_date, variable_names=VARIABLE_ORDER)


def build_var_design_matrix(sample: VARSample, lag_order: int) -> VARDesignMatrix:
    """Build the fixed-order VAR(p) design and response matrices."""
    if lag_order <= 0:
        raise ValueError("lag_order must be >= 1.")

    frame = sample.panel.loc[:, list(sample.variable_names)].copy()
    if frame.shape[0] <= lag_order:
        raise ValueError("Pre-break sample does not contain enough rows for lag_order.")
    values = frame.to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("Pre-break sample contains non-finite values.")

    response_matrix = values[lag_order:, :]
    design_rows: list[np.ndarray] = []
    response_dates = tuple(sample.panel["date"].iloc[lag_order:].tolist())
    for row_index in range(lag_order, values.shape[0]):
        regressors: list[float] = [1.0]
        for lag in range(1, lag_order + 1):
            regressors.extend(values[row_index - lag, :].tolist())
        design_rows.append(np.asarray(regressors, dtype=float))

    regressor_labels = ["const"]
    for lag in range(1, lag_order + 1):
        for variable_name in sample.variable_names:
            regressor_labels.append(f"{variable_name}_lag{lag}")

    return VARDesignMatrix(
        response_matrix=response_matrix,
        design_matrix=np.vstack(design_rows),
        response_dates=response_dates,
        regressor_labels=tuple(regressor_labels),
        variable_names=sample.variable_names,
        lag_order=lag_order,
    )


def update_niw_posterior(design: VARDesignMatrix, prior: ConjugatePrior) -> BVARPosterior:
    """Update the conjugate NIW posterior for the pre-break VAR."""
    x = design.design_matrix
    y = design.response_matrix
    if x.shape[1] != prior.prior_mean.shape[0] or y.shape[1] != prior.prior_mean.shape[1]:
        raise ValueError("Prior dimensions do not match design matrices.")

    xtx = x.T @ x
    xty = x.T @ y
    vn_inv = prior.inverse_prior_row_cov + xtx
    vn = np.linalg.inv(vn_inv)
    bn = vn @ (xty + (prior.inverse_prior_row_cov @ prior.prior_mean))
    residuals = y - (x @ bn)
    centered = bn - prior.prior_mean
    sn = prior.scale_matrix + (residuals.T @ residuals) + (
        centered.T @ prior.inverse_prior_row_cov @ centered
    )
    sn = 0.5 * (sn + sn.T)
    nu_n = prior.degrees_of_freedom + x.shape[0]
    return BVARPosterior(
        posterior_mean=bn,
        posterior_row_cov=vn,
        inverse_posterior_row_cov=vn_inv,
        posterior_scale_matrix=sn,
        posterior_degrees_of_freedom=nu_n,
        prior=prior,
        observation_count=x.shape[0],
        response_dates=design.response_dates,
        variable_names=design.variable_names,
        regressor_labels=design.regressor_labels,
        lag_order=design.lag_order,
    )


def draw_posterior_samples(
    posterior: BVARPosterior, *, num_draws: int, seed: int
) -> PosteriorDraws:
    """Draw from the conjugate posterior with stable array layout."""
    if num_draws <= 0:
        raise ValueError("num_draws must be >= 1.")

    rng = np.random.default_rng(seed)
    row_cholesky = np.linalg.cholesky(posterior.posterior_row_cov)
    coefficient_draws = np.empty(
        (num_draws, posterior.posterior_mean.shape[0], posterior.posterior_mean.shape[1]),
        dtype=float,
    )
    covariance_draws = np.empty(
        (
            num_draws,
            posterior.posterior_scale_matrix.shape[0],
            posterior.posterior_scale_matrix.shape[1],
        ),
        dtype=float,
    )

    for draw_index in range(num_draws):
        sigma_draw = np.asarray(
            invwishart.rvs(
                df=posterior.posterior_degrees_of_freedom,
                scale=posterior.posterior_scale_matrix,
                random_state=rng,
            ),
            dtype=float,
        )
        sigma_draw = 0.5 * (sigma_draw + sigma_draw.T)
        sigma_cholesky = np.linalg.cholesky(sigma_draw)
        noise = rng.standard_normal(size=posterior.posterior_mean.shape)
        beta_draw = posterior.posterior_mean + (row_cholesky @ noise @ sigma_cholesky.T)
        coefficient_draws[draw_index] = beta_draw
        covariance_draws[draw_index] = sigma_draw

    return PosteriorDraws(
        coefficient_draws=coefficient_draws,
        covariance_draws=covariance_draws,
        variable_names=posterior.variable_names,
        regressor_labels=posterior.regressor_labels,
        lag_order=posterior.lag_order,
    )


def fit_pre_break_bvar(
    *,
    final_panel: pd.DataFrame,
    config: Mapping[str, Any],
    tightness_grid: Iterable[float] | None = None,
    num_draws: int,
) -> PreBreakFitResult:
    """Run the complete Phase 3.1 pre-break engine only."""
    lag_order = int(read_required(config, "model.baseline_lag"))
    seed = int(read_required(config, "random.seed"))
    sample = extract_pre_break_sample(final_panel=final_panel, config=config)
    fit_result = fit_fixed_sample_bvar(
        sample=sample,
        lag_order=lag_order,
        seed=seed,
        tightness_grid=tightness_grid,
        num_draws=num_draws,
    )
    return PreBreakFitResult(
        sample=sample,
        design=fit_result.design,
        calibration=fit_result.calibration,
        prior=fit_result.prior,
        posterior=fit_result.posterior,
        draws=fit_result.draws,
    )


def fit_fixed_sample_bvar(
    *,
    sample: VARSample,
    lag_order: int,
    seed: int,
    tightness_grid: Iterable[float] | None = None,
    num_draws: int,
) -> FixedSampleFitResult:
    """Fit the baseline conjugate BVAR on an arbitrary sorted fixed sample."""
    design = build_var_design_matrix(sample=sample, lag_order=lag_order)
    calibration = calibrate_overall_tightness(
        design_matrix=design.design_matrix,
        response_matrix=design.response_matrix,
        variable_names=design.variable_names,
        regressor_labels=design.regressor_labels,
        lag_order=design.lag_order,
        tightness_grid=tightness_grid,
    )
    prior = build_minnesota_prior(
        variable_names=design.variable_names,
        regressor_labels=design.regressor_labels,
        lag_order=design.lag_order,
        overall_tightness=calibration.selected_tightness,
        innovation_scales=calibration.innovation_scales,
        lambda_cross=calibration.lambda_cross,
        alpha=calibration.alpha,
        intercept_variance=calibration.intercept_variance,
    )
    posterior = update_niw_posterior(design=design, prior=prior)
    draws = draw_posterior_samples(posterior=posterior, num_draws=num_draws, seed=seed)
    return FixedSampleFitResult(
        sample=sample,
        design=design,
        calibration=calibration,
        prior=prior,
        posterior=posterior,
        draws=draws,
    )
