"""Shared pure branch-core helpers for Phase 8 non-Stan robustness checks."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

import numpy as np
import pandas as pd

from aibvar._config import read_required
from aibvar.model.bvar import (
    BVARPosterior,
    PosteriorDraws,
    VARDesignMatrix,
    VARSample,
    build_var_design_matrix,
    draw_posterior_samples,
    extract_pre_break_sample,
    update_niw_posterior,
)
from aibvar.model.break_link import slice_post_break_candidate, transfer_posterior_as_prior
from aibvar.model.priors import (
    DEFAULT_ALPHA,
    DEFAULT_INTERCEPT_VARIANCE,
    DEFAULT_LAMBDA_CROSS,
    DEFAULT_TIGHTNESS_GRID,
    MinnesotaPrior,
    TightnessCalibrationResult,
    TightnessGridPoint,
    estimate_innovation_scales,
    evaluate_log_marginal_likelihood,
)
from aibvar.robustness.results import (
    build_phase8_failed_branch_result,
    build_phase8_failed_required_inputs_branch_result,
    build_phase8_passed_branch_result,
)
from aibvar.structural.irf import generate_structural_irfs
from aibvar.structural.rotation_selection import select_structural_rotation_for_draw
from aibvar.structural.sign_restrictions import (
    REQUIRED_VARIABLE_ORDER,
    SHOCK_ORDER,
    identify_structural_impact,
)
from aibvar.structural.stability import evaluate_irf_stability


NONLINEAR_MODE_NONE = "none"
NONLINEAR_MODE_EXCHANGE_RATE_ONLY = "exchange_rate_only"
NONLINEAR_MODE_ALL_LAGS = "all_lags"
ALLOWED_NONLINEAR_MODES: tuple[str, ...] = (
    NONLINEAR_MODE_NONE,
    NONLINEAR_MODE_EXCHANGE_RATE_ONLY,
    NONLINEAR_MODE_ALL_LAGS,
)
ADEQUACY_STATUS_OK = "OK"
ADEQUACY_STATUS_THIN_SAMPLE = "THIN_SAMPLE"


@dataclass(frozen=True)
class Phase8BranchComputationResult:
    """Pure Phase 8 branch-core output for later workflow consumption."""

    branch_result: dict[str, Any]
    detail_payload: dict[str, Any]
    structural_surfaces: dict[str, "BranchStructuralSurfaceResult"] = field(
        default_factory=dict
    )


@dataclass(frozen=True)
class RobustnessFitResult:
    """Reduced-form fit surface for one robustness specification and regime."""

    design: VARDesignMatrix
    calibration: TightnessCalibrationResult
    prior: MinnesotaPrior
    posterior: BVARPosterior
    draws: PosteriorDraws


@dataclass(frozen=True)
class BranchStructuralSurfaceResult:
    """Accepted structural IRFs and diagnostics for one Phase 8 regime surface."""

    summary: dict[str, Any]
    accepted_irfs: np.ndarray
    variable_names: tuple[str, ...]
    shock_names: tuple[str, ...]
    metadata: dict[str, Any]


def _sorted_required_panel(final_panel: pd.DataFrame) -> pd.DataFrame:
    required_columns = ("date",) + REQUIRED_VARIABLE_ORDER
    missing_columns = [column for column in required_columns if column not in final_panel]
    if missing_columns:
        raise ValueError(f"final_panel missing required columns: {missing_columns}")
    if not pd.api.types.is_datetime64_any_dtype(final_panel["date"]):
        raise ValueError("final_panel column 'date' must be datetime64-like.")
    panel = final_panel.loc[:, list(required_columns)].copy()
    panel = panel.sort_values("date", kind="stable").reset_index(drop=True)
    if panel.empty:
        raise ValueError("final_panel must contain at least one row.")
    return panel


def _prepare_branch_panel(
    *, final_panel: pd.DataFrame, ruonia_first_difference: bool
) -> pd.DataFrame:
    panel = _sorted_required_panel(final_panel)
    if not ruonia_first_difference:
        return panel

    panel["i"] = panel["i"].diff()
    panel = panel.loc[panel["i"].notna()].reset_index(drop=True)
    if panel.empty:
        raise ValueError(
            "RUONIA first-difference branch produced an empty panel after differencing."
        )
    return panel


def _nonlinear_regressor_specs(
    *, variable_names: tuple[str, ...], lag_order: int, nonlinear_mode: str
) -> tuple[tuple[str, int, int], ...]:
    if nonlinear_mode == NONLINEAR_MODE_NONE:
        return tuple()
    if nonlinear_mode == NONLINEAR_MODE_EXCHANGE_RATE_ONLY:
        exchange_rate_index = variable_names.index("ex")
        return tuple(
            (f"ex_lag{lag}_sq", exchange_rate_index, lag) for lag in range(1, lag_order + 1)
        )
    if nonlinear_mode == NONLINEAR_MODE_ALL_LAGS:
        return tuple(
            (f"{variable_name}_lag{lag}_sq", source_index, lag)
            for lag in range(1, lag_order + 1)
            for source_index, variable_name in enumerate(variable_names)
        )
    raise ValueError(
        "nonlinear_mode must be one of "
        f"{list(ALLOWED_NONLINEAR_MODES)}. Received: {nonlinear_mode}"
    )


def _expected_regressor_count(
    *,
    variable_names: tuple[str, ...],
    lag_order: int,
    nonlinear_mode: str,
    exogenous_variable_name: str | None = None,
) -> int:
    return int(
        1
        + (len(variable_names) * lag_order)
        + (lag_order if exogenous_variable_name is not None else 0)
        + len(
            _nonlinear_regressor_specs(
                variable_names=variable_names,
                lag_order=lag_order,
                nonlinear_mode=nonlinear_mode,
            )
        )
    )


def _build_branch_design_matrix(
    *,
    sample: VARSample,
    lag_order: int,
    nonlinear_mode: str,
    exogenous_frame: pd.DataFrame | None = None,
    exogenous_variable_name: str | None = None,
) -> VARDesignMatrix:
    if (exogenous_frame is None) != (exogenous_variable_name is None):
        raise ValueError(
            "exogenous_frame and exogenous_variable_name must be provided together."
        )
    if nonlinear_mode == NONLINEAR_MODE_NONE:
        if exogenous_frame is None:
            return build_var_design_matrix(sample=sample, lag_order=lag_order)

    if lag_order <= 0:
        raise ValueError("lag_order must be >= 1.")
    values = sample.panel.loc[:, list(sample.variable_names)].to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("Branch sample contains non-finite values.")
    if values.shape[0] <= lag_order:
        raise ValueError("Branch sample does not contain enough rows for lag_order.")

    aligned_exogenous: np.ndarray | None = None
    if exogenous_frame is not None and exogenous_variable_name is not None:
        required_columns = ("date", exogenous_variable_name)
        missing_exogenous_columns = [
            column for column in required_columns if column not in exogenous_frame
        ]
        if missing_exogenous_columns:
            raise ValueError(
                "exogenous_frame missing required columns: "
                f"{missing_exogenous_columns}"
            )
        if not pd.api.types.is_datetime64_any_dtype(exogenous_frame["date"]):
            raise ValueError("exogenous_frame column 'date' must be datetime64-like.")
        exogenous_duplicates = exogenous_frame["date"].duplicated(keep=False)
        if exogenous_duplicates.any():
            duplicate_dates = (
                exogenous_frame.loc[exogenous_duplicates, "date"]
                .dt.date.astype(str)
                .drop_duplicates()
                .tolist()
            )
            raise ValueError(
                "exogenous_frame contains duplicate dates: "
                f"{duplicate_dates}"
            )
        aligned_frame = sample.panel.loc[:, ["date"]].merge(
            exogenous_frame.loc[:, ["date", exogenous_variable_name]],
            on="date",
            how="left",
            sort=False,
            validate="one_to_one",
        )
        aligned_exogenous = aligned_frame[exogenous_variable_name].to_numpy(dtype=float)

    nonlinear_specs = _nonlinear_regressor_specs(
        variable_names=sample.variable_names,
        lag_order=lag_order,
        nonlinear_mode=nonlinear_mode,
    )
    response_rows: list[np.ndarray] = []
    response_dates: list[pd.Timestamp] = []
    design_rows: list[np.ndarray] = []
    for row_index in range(lag_order, values.shape[0]):
        regressors: list[float] = [1.0]
        for lag in range(1, lag_order + 1):
            regressors.extend(values[row_index - lag, :].tolist())
        if aligned_exogenous is not None and exogenous_variable_name is not None:
            exogenous_lag_values = np.asarray(
                [aligned_exogenous[row_index - lag] for lag in range(1, lag_order + 1)],
                dtype=float,
            )
            if not np.isfinite(exogenous_lag_values).all():
                continue
            regressors.extend(exogenous_lag_values.tolist())
        for _, source_index, lag in nonlinear_specs:
            lag_value = float(values[row_index - lag, source_index])
            regressors.append(lag_value * lag_value)
        response_rows.append(values[row_index, :].copy())
        response_dates.append(pd.Timestamp(sample.panel["date"].iloc[row_index]))
        design_rows.append(np.asarray(regressors, dtype=float))
    if not design_rows:
        raise ValueError(
            "Branch sample does not contain enough finite rows after applying "
            "lagged exogenous regressors."
        )

    regressor_labels = ["const"]
    for lag in range(1, lag_order + 1):
        for variable_name in sample.variable_names:
            regressor_labels.append(f"{variable_name}_lag{lag}")
    if exogenous_variable_name is not None:
        for lag in range(1, lag_order + 1):
            regressor_labels.append(f"{exogenous_variable_name}_lag{lag}")
    regressor_labels.extend(label for label, _, _ in nonlinear_specs)
    return VARDesignMatrix(
        response_matrix=np.vstack(response_rows),
        design_matrix=np.vstack(design_rows),
        response_dates=tuple(response_dates),
        regressor_labels=tuple(regressor_labels),
        variable_names=sample.variable_names,
        lag_order=lag_order,
    )


def _linear_row_variance(
    *,
    variable_count: int,
    overall_tightness: float,
    innovation_scales: np.ndarray,
    source_index: int,
    lag: int,
    lambda_cross: float,
    alpha: float,
) -> float:
    cross_lag_multiplier = (1.0 + ((variable_count - 1) * (lambda_cross**2))) / variable_count
    return float(
        (overall_tightness**2)
        * cross_lag_multiplier
        / ((lag ** (2.0 * alpha)) * (innovation_scales[source_index] ** 2))
    )


def _build_branch_prior(
    *,
    variable_names: tuple[str, ...],
    regressor_labels: tuple[str, ...],
    lag_order: int,
    overall_tightness: float,
    innovation_scales: np.ndarray,
    ruonia_own_first_lag_prior_mean: float,
    nonlinear_mode: str,
    exogenous_variable_name: str | None = None,
    exogenous_innovation_scale: float | None = None,
    exogenous_tightness_multiplier: float = 1.0,
    lambda_cross: float = DEFAULT_LAMBDA_CROSS,
    alpha: float = DEFAULT_ALPHA,
    intercept_variance: float = DEFAULT_INTERCEPT_VARIANCE,
) -> MinnesotaPrior:
    if overall_tightness <= 0.0:
        raise ValueError("overall_tightness must be > 0.")
    if lag_order <= 0:
        raise ValueError("lag_order must be >= 1.")
    if lambda_cross <= 0.0:
        raise ValueError("lambda_cross must be > 0.")
    if alpha <= 0.0:
        raise ValueError("alpha must be > 0.")
    if intercept_variance <= 0.0:
        raise ValueError("intercept_variance must be > 0.")
    if np.any(~np.isfinite(innovation_scales)) or np.any(innovation_scales <= 0.0):
        raise ValueError("innovation_scales must contain finite positive values only.")
    if exogenous_tightness_multiplier <= 0.0:
        raise ValueError("exogenous_tightness_multiplier must be > 0.")
    if (exogenous_variable_name is None) != (exogenous_innovation_scale is None):
        raise ValueError(
            "exogenous_variable_name and exogenous_innovation_scale must be provided together."
        )
    if exogenous_innovation_scale is not None and (
        not np.isfinite(exogenous_innovation_scale) or exogenous_innovation_scale <= 0.0
    ):
        raise ValueError("exogenous_innovation_scale must be finite and > 0.")

    nonlinear_specs = _nonlinear_regressor_specs(
        variable_names=variable_names,
        lag_order=lag_order,
        nonlinear_mode=nonlinear_mode,
    )
    variable_count = len(variable_names)
    expected_linear_regressor_count = 1 + (variable_count * lag_order)
    expected_exogenous_regressor_count = lag_order if exogenous_variable_name is not None else 0
    expected_regressor_count = (
        expected_linear_regressor_count
        + expected_exogenous_regressor_count
        + len(nonlinear_specs)
    )
    if len(regressor_labels) != expected_regressor_count:
        raise ValueError("regressor_labels length does not match the branch specification.")

    prior_mean = np.zeros((len(regressor_labels), variable_count), dtype=float)
    row_variances = np.empty(len(regressor_labels), dtype=float)
    row_variances[0] = intercept_variance

    for lag in range(1, lag_order + 1):
        for source_index in range(variable_count):
            row_index = 1 + ((lag - 1) * variable_count) + source_index
            row_variances[row_index] = _linear_row_variance(
                variable_count=variable_count,
                overall_tightness=overall_tightness,
                innovation_scales=innovation_scales,
                source_index=source_index,
                lag=lag,
                lambda_cross=lambda_cross,
                alpha=alpha,
            )

    exogenous_row_offset = expected_linear_regressor_count
    if exogenous_variable_name is not None and exogenous_innovation_scale is not None:
        exogenous_overall_tightness = overall_tightness * exogenous_tightness_multiplier
        for lag in range(1, lag_order + 1):
            row_variances[exogenous_row_offset + lag - 1] = (
                (exogenous_overall_tightness**2)
                / ((lag ** (2.0 * alpha)) * (exogenous_innovation_scale**2))
            )

    nonlinear_row_offset = expected_linear_regressor_count + expected_exogenous_regressor_count
    for nonlinear_index, (_, source_index, lag) in enumerate(nonlinear_specs):
        row_variances[nonlinear_row_offset + nonlinear_index] = _linear_row_variance(
            variable_count=variable_count,
            overall_tightness=overall_tightness,
            innovation_scales=innovation_scales,
            source_index=source_index,
            lag=lag,
            lambda_cross=lambda_cross,
            alpha=alpha,
        )

    ruonia_index = variable_names.index("i")
    prior_mean[1 + ruonia_index, ruonia_index] = ruonia_own_first_lag_prior_mean

    prior_row_cov = np.diag(row_variances)
    inverse_prior_row_cov = np.diag(1.0 / row_variances)
    scale_matrix = np.diag(innovation_scales**2)
    return MinnesotaPrior(
        prior_mean=prior_mean,
        prior_row_cov=prior_row_cov,
        inverse_prior_row_cov=inverse_prior_row_cov,
        scale_matrix=scale_matrix,
        degrees_of_freedom=variable_count + 2,
        innovation_scales=np.asarray(innovation_scales, dtype=float),
        overall_tightness=float(overall_tightness),
        lambda_cross=float(lambda_cross),
        alpha=float(alpha),
        intercept_variance=float(intercept_variance),
        variable_names=variable_names,
        regressor_labels=regressor_labels,
    )


def _calibrate_branch_overall_tightness(
    *,
    design: VARDesignMatrix,
    ruonia_own_first_lag_prior_mean: float,
    nonlinear_mode: str,
    exogenous_series: np.ndarray | None = None,
    exogenous_variable_name: str | None = None,
    exogenous_tightness_multiplier: float = 1.0,
    tightness_grid: tuple[float, ...] = DEFAULT_TIGHTNESS_GRID,
    lambda_cross: float = DEFAULT_LAMBDA_CROSS,
    alpha: float = DEFAULT_ALPHA,
    intercept_variance: float = DEFAULT_INTERCEPT_VARIANCE,
) -> TightnessCalibrationResult:
    if len(tightness_grid) == 0:
        raise ValueError("tightness_grid must contain at least one value.")

    innovation_scales = estimate_innovation_scales(design.response_matrix)
    if (exogenous_series is None) != (exogenous_variable_name is None):
        raise ValueError(
            "exogenous_series and exogenous_variable_name must be provided together."
        )
    exogenous_innovation_scale: float | None = None
    if exogenous_series is not None:
        normalized_exogenous_series = np.asarray(exogenous_series, dtype=float)
        finite_exogenous_series = normalized_exogenous_series[
            np.isfinite(normalized_exogenous_series)
        ]
        if finite_exogenous_series.size == 0:
            raise ValueError("exogenous_series must contain at least one finite value.")
        exogenous_innovation_scale = float(
            estimate_innovation_scales(finite_exogenous_series.reshape(-1, 1))[0]
        )

    grid_points: list[TightnessGridPoint] = []
    for tightness_value in tightness_grid:
        prior = _build_branch_prior(
            variable_names=design.variable_names,
            regressor_labels=design.regressor_labels,
            lag_order=design.lag_order,
            overall_tightness=float(tightness_value),
            innovation_scales=innovation_scales,
            ruonia_own_first_lag_prior_mean=ruonia_own_first_lag_prior_mean,
            nonlinear_mode=nonlinear_mode,
            exogenous_variable_name=exogenous_variable_name,
            exogenous_innovation_scale=exogenous_innovation_scale,
            exogenous_tightness_multiplier=exogenous_tightness_multiplier,
            lambda_cross=lambda_cross,
            alpha=alpha,
            intercept_variance=intercept_variance,
        )
        grid_points.append(
            TightnessGridPoint(
                overall_tightness=float(tightness_value),
                log_marginal_likelihood=evaluate_log_marginal_likelihood(
                    design_matrix=design.design_matrix,
                    response_matrix=design.response_matrix,
                    prior=prior,
                ),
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


def _fit_branch_surface(
    *,
    sample: VARSample,
    lag_order: int,
    draw_seed: int,
    num_draws: int,
    ruonia_own_first_lag_prior_mean: float,
    nonlinear_mode: str,
    exogenous_frame: pd.DataFrame | None = None,
    exogenous_variable_name: str | None = None,
    exogenous_tightness_multiplier: float = 1.0,
) -> RobustnessFitResult:
    design = _build_branch_design_matrix(
        sample=sample,
        lag_order=lag_order,
        nonlinear_mode=nonlinear_mode,
        exogenous_frame=exogenous_frame,
        exogenous_variable_name=exogenous_variable_name,
    )
    exogenous_series: np.ndarray | None = None
    if exogenous_frame is not None and exogenous_variable_name is not None:
        exogenous_series = sample.panel.loc[:, ["date"]].merge(
            exogenous_frame.loc[:, ["date", exogenous_variable_name]],
            on="date",
            how="left",
            sort=False,
            validate="one_to_one",
        )[exogenous_variable_name].to_numpy(dtype=float)
    calibration = _calibrate_branch_overall_tightness(
        design=design,
        ruonia_own_first_lag_prior_mean=ruonia_own_first_lag_prior_mean,
        nonlinear_mode=nonlinear_mode,
        exogenous_series=exogenous_series,
        exogenous_variable_name=exogenous_variable_name,
        exogenous_tightness_multiplier=exogenous_tightness_multiplier,
    )
    prior = _build_branch_prior(
        variable_names=design.variable_names,
        regressor_labels=design.regressor_labels,
        lag_order=design.lag_order,
        overall_tightness=calibration.selected_tightness,
        innovation_scales=calibration.innovation_scales,
        ruonia_own_first_lag_prior_mean=ruonia_own_first_lag_prior_mean,
        nonlinear_mode=nonlinear_mode,
        exogenous_variable_name=exogenous_variable_name,
        exogenous_innovation_scale=(
            None
            if exogenous_series is None
            else float(
                estimate_innovation_scales(
                    exogenous_series[np.isfinite(exogenous_series)].reshape(-1, 1)
                )[0]
            )
        ),
        exogenous_tightness_multiplier=exogenous_tightness_multiplier,
        lambda_cross=calibration.lambda_cross,
        alpha=calibration.alpha,
        intercept_variance=calibration.intercept_variance,
    )
    posterior = update_niw_posterior(design=design, prior=prior)
    draws = draw_posterior_samples(
        posterior=posterior,
        num_draws=num_draws,
        seed=draw_seed,
    )
    return RobustnessFitResult(
        design=design,
        calibration=calibration,
        prior=prior,
        posterior=posterior,
        draws=draws,
    )


def _stable_seed(*, base_seed: int, branch_id: str, surface_code: int) -> int:
    branch_code = sum(ord(character) for character in branch_id)
    seed_sequence = np.random.SeedSequence([base_seed, branch_code, surface_code])
    return int(seed_sequence.generate_state(1, dtype=np.uint32)[0])


def _stable_draw_seed(
    *,
    base_seed: int,
    branch_id: str,
    surface_code: int,
    draw_index: int,
    selected_transition_window: int | None,
) -> int:
    branch_code = sum(ord(character) for character in branch_id)
    transition_window_code = 0 if selected_transition_window is None else selected_transition_window + 1
    seed_sequence = np.random.SeedSequence(
        [base_seed, branch_code, surface_code, transition_window_code, draw_index]
    )
    return int(seed_sequence.generate_state(1, dtype=np.uint32)[0])


def _sample_summary(
    *,
    sample: VARSample,
    design: VARDesignMatrix | None,
    lag_order: int | None = None,
    regressor_count: int | None = None,
) -> dict[str, Any]:
    row_count = int(sample.panel.shape[0])
    if design is not None:
        derived_lag_order = int(design.lag_order)
        derived_regressor_count = int(design.design_matrix.shape[1])
        effective_rows = int(design.response_matrix.shape[0])
    else:
        derived_lag_order = 0 if lag_order is None else int(lag_order)
        derived_regressor_count = 0 if regressor_count is None else int(regressor_count)
        effective_rows = max(row_count - derived_lag_order, 0)
    adequacy_status = (
        ADEQUACY_STATUS_OK
        if effective_rows >= derived_regressor_count
        else ADEQUACY_STATUS_THIN_SAMPLE
    )
    return {
        "sample_start_date": sample.panel["date"].min().date().isoformat()
        if not sample.panel.empty
        else None,
        "sample_end_date": sample.panel["date"].max().date().isoformat()
        if not sample.panel.empty
        else None,
        "row_count": row_count,
        "effective_rows_after_lags": effective_rows,
        "regressor_count": derived_regressor_count,
        "adequacy_status": adequacy_status,
    }


def _surface_fit_summary(
    *,
    sample: VARSample,
    fit_result: RobustnessFitResult,
    structural_summary: dict[str, Any],
    ruonia_own_first_lag_prior_mean: float,
) -> dict[str, Any]:
    summary = _sample_summary(sample=sample, design=fit_result.design)
    summary.update(
        {
            "draw_count": int(fit_result.draws.coefficient_draws.shape[0]),
            "regressor_labels": list(fit_result.design.regressor_labels),
            "selected_tightness": float(fit_result.calibration.selected_tightness),
            "selected_log_marginal_likelihood": float(
                fit_result.calibration.selected_log_marginal_likelihood
            ),
            "innovation_scales": {
                variable_name: float(scale_value)
                for variable_name, scale_value in zip(
                    fit_result.design.variable_names,
                    fit_result.calibration.innovation_scales,
                    strict=True,
                )
            },
            "ruonia_own_first_lag_prior_mean": float(ruonia_own_first_lag_prior_mean),
            "structural_summary": structural_summary,
        }
    )
    return summary


def _build_structural_surface_result(
    *,
    draws: PosteriorDraws,
    lag_order: int,
    branch_id: str,
    selected_transition_window: int | None,
    base_seed: int,
    surface_code: int,
    irf_horizon: int,
    max_rotation_attempts_per_draw: int,
) -> BranchStructuralSurfaceResult:
    reduced_form_draw_count = int(draws.coefficient_draws.shape[0])
    linear_regressor_count = 1 + (len(draws.variable_names) * lag_order)
    sign_accepted_draw_count = 0
    sign_rejected_draw_count = 0
    stability_pass_draw_count = 0
    stability_rejected_draw_count = 0
    accepted_irf_paths: list[np.ndarray] = []
    admissible_candidate_counts: list[float] = []
    stable_candidate_counts: list[float] = []
    attempts_used_values: list[float] = []
    selected_candidate_scores: list[float] = []
    selected_candidate_fx_to_ex_shares: list[float] = []
    selected_candidate_demand_to_y_shares: list[float] = []
    selected_candidate_fx_to_y_shares: list[float] = []
    selected_candidate_demand_to_ex_shares: list[float] = []
    refinement_attempted_draw_count = 0

    for draw_index in range(reduced_form_draw_count):
        search_result = identify_structural_impact(
            covariance_matrix=draws.covariance_draws[draw_index],
            variable_names=draws.variable_names,
            seed=_stable_draw_seed(
                base_seed=base_seed,
                branch_id=branch_id,
                surface_code=surface_code,
                draw_index=draw_index,
                selected_transition_window=selected_transition_window,
            ),
            max_attempts=max_rotation_attempts_per_draw,
        )
        attempts_used_values.append(float(search_result.attempts_used))
        admissible_candidate_counts.append(float(search_result.admissible_candidate_count))
        if search_result.refinement_attempted:
            refinement_attempted_draw_count += 1
        if not search_result.accepted or (
            search_result.impact_matrix is None
            and len(search_result.admissible_candidates) == 0
        ):
            sign_rejected_draw_count += 1
            continue

        sign_accepted_draw_count += 1
        # Nonlinear robustness branches append extra regressor rows after the locked
        # linear VAR block. The structural IRF engine remains defined on that linear
        # lag block only, so Phase 8 diagnostics consume the leading companion-compatible
        # coefficient rows and ignore branch-local nonlinear rows for candidate scoring
        # and IRF generation.
        selection_result = select_structural_rotation_for_draw(
            coefficient_matrix=draws.coefficient_draws[
                draw_index, :linear_regressor_count, :
            ],
            lag_order=lag_order,
            horizon=irf_horizon,
            search_result=search_result,
            generate_irfs_fn=generate_structural_irfs,
            evaluate_stability_fn=evaluate_irf_stability,
        )
        stable_candidate_counts.append(float(selection_result.stable_candidate_count))
        if selection_result.selected_irfs is None:
            stability_rejected_draw_count += 1
            continue

        stability_pass_draw_count += 1
        accepted_irf_paths.append(selection_result.selected_irfs)
        if selection_result.selected_candidate is not None:
            selected_score = selection_result.selected_candidate.score
            if selected_score is not None:
                selected_candidate_scores.append(float(selected_score.score))
                selected_candidate_fx_to_ex_shares.append(
                    float(selected_score.target_shares["fx_to_ex"])
                )
                selected_candidate_demand_to_y_shares.append(
                    float(selected_score.target_shares["demand_to_y"])
                )
                selected_candidate_fx_to_y_shares.append(
                    float(selected_score.penalty_shares["fx_to_y"])
                )
                selected_candidate_demand_to_ex_shares.append(
                    float(selected_score.penalty_shares["demand_to_ex"])
                )

    accepted_irfs: np.ndarray
    if accepted_irf_paths:
        accepted_irfs = np.stack(accepted_irf_paths, axis=0)
    else:
        accepted_irfs = np.empty(
            (0, irf_horizon + 1, len(REQUIRED_VARIABLE_ORDER), len(SHOCK_ORDER)),
            dtype=float,
        )

    summary = {
        "reduced_form_draw_count": reduced_form_draw_count,
        "sign_accepted_draw_count": sign_accepted_draw_count,
        "sign_rejected_draw_count": sign_rejected_draw_count,
        "stability_pass_draw_count": stability_pass_draw_count,
        "stability_rejected_draw_count": stability_rejected_draw_count,
        "sign_acceptance_rate": (
            float(sign_accepted_draw_count / reduced_form_draw_count)
            if reduced_form_draw_count
            else 0.0
        ),
        "stability_pass_rate": (
            float(stability_pass_draw_count / reduced_form_draw_count)
            if reduced_form_draw_count
            else 0.0
        ),
        "conditional_stability_pass_rate_given_sign_acceptance": (
            float(stability_pass_draw_count / sign_accepted_draw_count)
            if sign_accepted_draw_count
            else 0.0
        ),
        "zero_acceptance_flag": stability_pass_draw_count == 0,
        "rotation_search_summary": {
            "mean_attempts_used": float(np.mean(attempts_used_values))
            if attempts_used_values
            else 0.0,
            "admissible_candidate_total": int(sum(admissible_candidate_counts)),
            "stable_candidate_total": int(sum(stable_candidate_counts)),
            "mean_admissible_candidates_per_sign_accepted_draw": (
                float(sum(admissible_candidate_counts) / sign_accepted_draw_count)
                if sign_accepted_draw_count
                else 0.0
            ),
            "mean_stable_candidates_per_sign_accepted_draw": (
                float(sum(stable_candidate_counts) / sign_accepted_draw_count)
                if sign_accepted_draw_count
                else 0.0
            ),
            "refinement_attempted_draw_count": refinement_attempted_draw_count,
        },
        "selected_candidate_quality_summary": (
            None
            if not selected_candidate_scores
            else {
                "selection_score_mean": float(np.mean(selected_candidate_scores)),
                "fx_to_ex_share_mean": float(np.mean(selected_candidate_fx_to_ex_shares)),
                "demand_to_y_share_mean": float(
                    np.mean(selected_candidate_demand_to_y_shares)
                ),
                "fx_to_y_share_mean": float(np.mean(selected_candidate_fx_to_y_shares)),
                "demand_to_ex_share_mean": float(
                    np.mean(selected_candidate_demand_to_ex_shares)
                ),
            }
        ),
    }
    metadata = {
        "phase": "phase8_robustness_suite",
        "branch_id": branch_id,
        "surface_id": "pre_break"
        if selected_transition_window is None
        else "post_break_selected",
        "transition_window": selected_transition_window,
        "lag_order": lag_order,
        "variable_order": list(draws.variable_names),
        "shock_order": list(SHOCK_ORDER),
        "seed": base_seed,
        "irf_horizon": irf_horizon,
        "max_rotation_attempts_per_draw": max_rotation_attempts_per_draw,
        "reduced_form_draw_count": reduced_form_draw_count,
        "fully_accepted_structural_draw_count": stability_pass_draw_count,
        "rotation_selection_rule": (
            "Best admissible-and-stable candidate by Phase 4 FEVD-based selection."
        ),
    }
    return BranchStructuralSurfaceResult(
        summary=summary,
        accepted_irfs=accepted_irfs,
        variable_names=tuple(draws.variable_names),
        shock_names=tuple(SHOCK_ORDER),
        metadata=metadata,
    )


def run_structural_robustness_branch(
    *,
    final_panel: pd.DataFrame,
    config: Mapping[str, Any],
    selected_transition_window: int,
    branch_id: str,
    lag_order: int,
    num_draws: int,
    ruonia_first_difference: bool = False,
    ruonia_own_first_lag_prior_mean: float = 1.0,
    nonlinear_mode: str = NONLINEAR_MODE_NONE,
    exogenous_frame: pd.DataFrame | None = None,
    exogenous_variable_name: str | None = None,
    exogenous_tightness_multiplier: float = 1.0,
    extra_specification_metadata: Mapping[str, Any] | None = None,
) -> Phase8BranchComputationResult:
    """Run one non-Stan robustness branch and return pure result payloads only."""
    if selected_transition_window < 0:
        raise ValueError("selected_transition_window must be >= 0.")
    if num_draws <= 0:
        raise ValueError("num_draws must be >= 1.")
    if nonlinear_mode not in ALLOWED_NONLINEAR_MODES:
        raise ValueError(
            "nonlinear_mode must be one of "
            f"{list(ALLOWED_NONLINEAR_MODES)}. Received: {nonlinear_mode}"
        )
    if (exogenous_frame is None) != (exogenous_variable_name is None):
        raise ValueError(
            "exogenous_frame and exogenous_variable_name must be provided together."
        )
    if exogenous_tightness_multiplier <= 0.0:
        raise ValueError("exogenous_tightness_multiplier must be > 0.")

    branch_panel = _prepare_branch_panel(
        final_panel=final_panel,
        ruonia_first_difference=ruonia_first_difference,
    )
    pre_break_sample = extract_pre_break_sample(final_panel=branch_panel, config=config)
    post_break_sample = slice_post_break_candidate(
        final_panel=branch_panel,
        config=config,
        transition_window=selected_transition_window,
    )

    specification = {
        "lag_order": int(lag_order),
        "ruonia_first_difference": bool(ruonia_first_difference),
        "ruonia_own_first_lag_prior_mean": float(ruonia_own_first_lag_prior_mean),
        "nonlinear_mode": nonlinear_mode,
        "nonlinear_regressor_labels": [
            label
            for label, _, _ in _nonlinear_regressor_specs(
                variable_names=pre_break_sample.variable_names,
                lag_order=lag_order,
                nonlinear_mode=nonlinear_mode,
            )
        ],
    }
    if exogenous_variable_name is not None:
        specification.update(
            {
                "exogenous_variable_name": exogenous_variable_name,
                "exogenous_lag_labels": [
                    f"{exogenous_variable_name}_lag{lag}" for lag in range(1, lag_order + 1)
                ],
                "exogenous_tightness_multiplier": float(exogenous_tightness_multiplier),
            }
        )
    if extra_specification_metadata is not None:
        specification.update(dict(extra_specification_metadata))

    implied_regressor_count = _expected_regressor_count(
        variable_names=pre_break_sample.variable_names,
        lag_order=lag_order,
        nonlinear_mode=nonlinear_mode,
        exogenous_variable_name=exogenous_variable_name,
    )
    pre_break_summary = _sample_summary(
        sample=pre_break_sample,
        design=None,
        lag_order=lag_order,
        regressor_count=implied_regressor_count,
    )
    post_break_summary = _sample_summary(
        sample=post_break_sample,
        design=None,
        lag_order=lag_order,
        regressor_count=implied_regressor_count,
    )
    diagnostic_summary = {
        "lag_order": int(lag_order),
        "ruonia_first_difference": bool(ruonia_first_difference),
        "nonlinear_mode": nonlinear_mode,
        "pre_break_row_count": pre_break_summary["row_count"],
        "post_break_row_count": post_break_summary["row_count"],
        "selected_transition_window": int(selected_transition_window),
    }
    if pre_break_sample.panel.shape[0] <= lag_order:
        branch_result = build_phase8_failed_required_inputs_branch_result(
            branch_id=branch_id,
            failure_reason=(
                "INSUFFICIENT_PRE_BREAK_ROWS_FOR_LAGS: branch sample does not contain "
                "enough rows to build the lagged pre-break design matrix."
            ),
            selected_transition_window=selected_transition_window,
            diagnostic_summary=diagnostic_summary,
        )
        return Phase8BranchComputationResult(
            branch_result=branch_result,
            detail_payload={
                "branch_id": branch_id,
                "selected_transition_window": selected_transition_window,
                "branch_result": branch_result,
                "specification": specification,
                "pre_break": pre_break_summary,
                "post_break_selected": post_break_summary,
            },
        )
    if post_break_sample.panel.shape[0] <= lag_order:
        branch_result = build_phase8_failed_required_inputs_branch_result(
            branch_id=branch_id,
            failure_reason=(
                "INSUFFICIENT_POST_BREAK_ROWS_FOR_LAGS: branch sample does not contain "
                "enough rows to build the lagged post-break design matrix."
            ),
            selected_transition_window=selected_transition_window,
            diagnostic_summary=diagnostic_summary,
        )
        return Phase8BranchComputationResult(
            branch_result=branch_result,
            detail_payload={
                "branch_id": branch_id,
                "selected_transition_window": selected_transition_window,
                "branch_result": branch_result,
                "specification": specification,
                "pre_break": pre_break_summary,
                "post_break_selected": post_break_summary,
            },
        )

    base_seed = int(read_required(config, "random.seed"))
    irf_horizon = int(read_required(config, "structural.irf_horizon"))
    max_rotation_attempts_per_draw = int(
        read_required(config, "structural.max_rotation_attempts_per_draw")
    )
    if irf_horizon < 48:
        raise ValueError("Config key 'structural.irf_horizon' must be >= 48.")

    try:
        pre_break_fit = _fit_branch_surface(
            sample=pre_break_sample,
            lag_order=lag_order,
            draw_seed=_stable_seed(base_seed=base_seed, branch_id=branch_id, surface_code=1),
            num_draws=num_draws,
            ruonia_own_first_lag_prior_mean=ruonia_own_first_lag_prior_mean,
            nonlinear_mode=nonlinear_mode,
            exogenous_frame=exogenous_frame,
            exogenous_variable_name=exogenous_variable_name,
            exogenous_tightness_multiplier=exogenous_tightness_multiplier,
        )
        post_break_design = _build_branch_design_matrix(
            sample=post_break_sample,
            lag_order=lag_order,
            nonlinear_mode=nonlinear_mode,
            exogenous_frame=exogenous_frame,
            exogenous_variable_name=exogenous_variable_name,
        )
        transferred_prior = transfer_posterior_as_prior(pre_break_fit.posterior)
        post_break_posterior = update_niw_posterior(
            design=post_break_design,
            prior=transferred_prior,
        )
        post_break_draws = draw_posterior_samples(
            posterior=post_break_posterior,
            num_draws=num_draws,
            seed=_stable_seed(base_seed=base_seed, branch_id=branch_id, surface_code=2),
        )
    except (ValueError, np.linalg.LinAlgError) as exc:
        branch_result = build_phase8_failed_branch_result(
            branch_id=branch_id,
            failure_reason=f"ROBUSTNESS_BRANCH_ESTIMATION_FAILURE: {exc}",
            selected_transition_window=selected_transition_window,
            diagnostic_summary=diagnostic_summary,
        )
        return Phase8BranchComputationResult(
            branch_result=branch_result,
            detail_payload={
                "branch_id": branch_id,
                "selected_transition_window": selected_transition_window,
                "branch_result": branch_result,
                "specification": specification,
                "pre_break": pre_break_summary,
                "post_break_selected": post_break_summary,
            },
        )

    post_break_fit = RobustnessFitResult(
        design=post_break_design,
        calibration=pre_break_fit.calibration,
        prior=transferred_prior,
        posterior=post_break_posterior,
        draws=post_break_draws,
    )
    pre_break_structural_result = _build_structural_surface_result(
        draws=pre_break_fit.draws,
        lag_order=lag_order,
        branch_id=branch_id,
        selected_transition_window=None,
        base_seed=base_seed,
        surface_code=1,
        irf_horizon=irf_horizon,
        max_rotation_attempts_per_draw=max_rotation_attempts_per_draw,
    )
    post_break_structural_result = _build_structural_surface_result(
        draws=post_break_fit.draws,
        lag_order=lag_order,
        branch_id=branch_id,
        selected_transition_window=selected_transition_window,
        base_seed=base_seed,
        surface_code=2,
        irf_horizon=irf_horizon,
        max_rotation_attempts_per_draw=max_rotation_attempts_per_draw,
    )

    diagnostic_summary.update(
        {
            "pre_break_structural_draw_count": pre_break_structural_result.summary[
                "stability_pass_draw_count"
            ],
            "post_break_structural_draw_count": post_break_structural_result.summary[
                "stability_pass_draw_count"
            ],
            "selected_tightness": float(pre_break_fit.calibration.selected_tightness),
        }
    )
    if pre_break_structural_result.summary["zero_acceptance_flag"]:
        branch_result = build_phase8_failed_required_inputs_branch_result(
            branch_id=branch_id,
            failure_reason=(
                "ZERO_ACCEPTED_PRE_BREAK_STRUCTURAL_DRAWS: branch did not produce any "
                "structural draws that passed sign restrictions and stability checks."
            ),
            selected_transition_window=selected_transition_window,
            diagnostic_summary=diagnostic_summary,
        )
    elif post_break_structural_result.summary["zero_acceptance_flag"]:
        branch_result = build_phase8_failed_required_inputs_branch_result(
            branch_id=branch_id,
            failure_reason=(
                "ZERO_ACCEPTED_POST_BREAK_STRUCTURAL_DRAWS: branch did not produce any "
                "selected post-break structural draws that passed sign restrictions and "
                "stability checks."
            ),
            selected_transition_window=selected_transition_window,
            diagnostic_summary=diagnostic_summary,
        )
    else:
        branch_result = build_phase8_passed_branch_result(
            branch_id=branch_id,
            selected_transition_window=selected_transition_window,
            diagnostic_summary=diagnostic_summary,
        )

    return Phase8BranchComputationResult(
        branch_result=branch_result,
        detail_payload={
            "branch_id": branch_id,
            "selected_transition_window": selected_transition_window,
            "branch_result": branch_result,
            "specification": specification,
            "pre_break": _surface_fit_summary(
                sample=pre_break_sample,
                fit_result=pre_break_fit,
                structural_summary=pre_break_structural_result.summary,
                ruonia_own_first_lag_prior_mean=ruonia_own_first_lag_prior_mean,
            ),
            "post_break_selected": _surface_fit_summary(
                sample=post_break_sample,
                fit_result=post_break_fit,
                structural_summary=post_break_structural_result.summary,
                ruonia_own_first_lag_prior_mean=ruonia_own_first_lag_prior_mean,
            ),
            "variable_order": list(REQUIRED_VARIABLE_ORDER),
            "shock_order": list(SHOCK_ORDER),
        },
        structural_surfaces={
            "pre_break": pre_break_structural_result,
            "post_break_selected": post_break_structural_result,
        },
    )
