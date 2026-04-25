"""Phase 3.2 break-link candidate estimation contracts and helpers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd

from aibvar._config import parse_month_end, read_required
from aibvar.model.bvar import (
    BVARPosterior,
    PosteriorDraws,
    PreBreakFitResult,
    VARDesignMatrix,
    VARSample,
    build_var_design_matrix,
    draw_posterior_samples,
    update_niw_posterior,
)
from aibvar.model.priors import ConjugatePrior


LOCKED_TRANSITION_WINDOW_CANDIDATES: tuple[int, ...] = (0, 1, 2, 3, 6, 9, 12)
ADEQUACY_THRESHOLD_RULE = "effective_rows_after_lags < regressors_per_equation"


@dataclass(frozen=True)
class PostBreakCandidateSample(VARSample):
    """One post-break candidate panel after applying the transition window."""

    break_date: pd.Timestamp
    transition_window: int


@dataclass(frozen=True)
class CandidateDiagnostics:
    """Machine-readable candidate adequacy and feasibility diagnostics."""

    transition_window: int
    candidate_start_date: pd.Timestamp | None
    candidate_end_date: pd.Timestamp | None
    raw_post_break_rows: int
    effective_rows_after_lags: int
    regressors_per_equation: int
    adequacy_status: str
    adequacy_threshold_rule: str
    excluded_from_ranking: bool
    feasible: bool
    failure_reason: str | None


@dataclass(frozen=True)
class CandidateEstimationResult:
    """One post-break candidate estimation result."""

    sample: PostBreakCandidateSample
    design: VARDesignMatrix | None
    transferred_prior: ConjugatePrior
    posterior: BVARPosterior | None
    draws: PosteriorDraws | None
    diagnostics: CandidateDiagnostics
    reused_overall_tightness: float
    draw_seed: int


def get_transition_window_candidates(config: Mapping[str, Any]) -> tuple[int, ...]:
    """Return the locked transition-window candidate set from config."""
    configured = read_required(config, "model.transition_window_candidates")
    if not isinstance(configured, list) or any(not isinstance(item, int) for item in configured):
        raise ValueError(
            "Config key 'model.transition_window_candidates' must be a list of integers."
        )
    candidates = tuple(int(item) for item in configured)
    if candidates != LOCKED_TRANSITION_WINDOW_CANDIDATES:
        raise ValueError(
            "Phase 3.2 requires model.transition_window_candidates to equal "
            f"{list(LOCKED_TRANSITION_WINDOW_CANDIDATES)}."
        )
    return candidates


def transfer_posterior_as_prior(pre_break_posterior: BVARPosterior) -> ConjugatePrior:
    """Transfer the pre-break posterior matrices into the post-break prior surface."""
    return ConjugatePrior(
        prior_mean=pre_break_posterior.posterior_mean.copy(),
        prior_row_cov=pre_break_posterior.posterior_row_cov.copy(),
        inverse_prior_row_cov=pre_break_posterior.inverse_posterior_row_cov.copy(),
        scale_matrix=pre_break_posterior.posterior_scale_matrix.copy(),
        degrees_of_freedom=int(pre_break_posterior.posterior_degrees_of_freedom),
        variable_names=pre_break_posterior.variable_names,
        regressor_labels=pre_break_posterior.regressor_labels,
    )


def slice_post_break_candidate(
    *, final_panel: pd.DataFrame, config: Mapping[str, Any], transition_window: int
) -> PostBreakCandidateSample:
    """Slice the deterministic post-break sample for one transition-window candidate."""
    if transition_window < 0:
        raise ValueError("transition_window must be >= 0.")

    required_columns = ("date", "pi", "i", "y", "ex")
    missing_columns = [column for column in required_columns if column not in final_panel]
    if missing_columns:
        raise ValueError(f"final_panel missing required columns: {missing_columns}")
    if not pd.api.types.is_datetime64_any_dtype(final_panel["date"]):
        raise ValueError("final_panel column 'date' must be datetime64-like.")

    break_date = parse_month_end(
        value=str(read_required(config, "model.break_date")),
        config_key="model.break_date",
    )
    candidate_start = break_date + pd.DateOffset(months=int(transition_window))
    panel = final_panel.loc[
        final_panel["date"] >= candidate_start, list(required_columns)
    ].copy()
    panel = panel.sort_values("date", kind="stable").reset_index(drop=True)
    return PostBreakCandidateSample(
        panel=panel,
        break_date=break_date,
        transition_window=int(transition_window),
        variable_names=("pi", "i", "y", "ex"),
    )


def estimate_post_break_candidate(
    *,
    final_panel: pd.DataFrame,
    config: Mapping[str, Any],
    pre_break_fit: PreBreakFitResult,
    transition_window: int,
    num_draws: int,
) -> CandidateEstimationResult:
    """Estimate one post-break candidate using posterior-as-prior transfer."""
    lag_order = int(read_required(config, "model.baseline_lag"))
    if lag_order != pre_break_fit.posterior.lag_order:
        raise ValueError(
            "Configured baseline lag does not match the supplied pre-break fit lag order."
        )
    seed = int(read_required(config, "random.seed"))

    sample = slice_post_break_candidate(
        final_panel=final_panel,
        config=config,
        transition_window=transition_window,
    )
    raw_rows = int(sample.panel.shape[0])
    effective_rows = max(raw_rows - lag_order, 0)
    regressors_per_equation = 1 + (len(sample.variable_names) * lag_order)
    adequacy_status = "THIN_SAMPLE" if effective_rows < regressors_per_equation else "OK"
    excluded_from_ranking = adequacy_status == "THIN_SAMPLE"

    transferred_prior = transfer_posterior_as_prior(pre_break_fit.posterior)
    candidate_start_date = (
        pd.Timestamp(sample.panel["date"].min()) if not sample.panel.empty else None
    )
    candidate_end_date = (
        pd.Timestamp(sample.panel["date"].max()) if not sample.panel.empty else None
    )

    if raw_rows <= lag_order:
        diagnostics = CandidateDiagnostics(
            transition_window=int(transition_window),
            candidate_start_date=candidate_start_date,
            candidate_end_date=candidate_end_date,
            raw_post_break_rows=raw_rows,
            effective_rows_after_lags=effective_rows,
            regressors_per_equation=regressors_per_equation,
            adequacy_status=adequacy_status,
            adequacy_threshold_rule=ADEQUACY_THRESHOLD_RULE,
            excluded_from_ranking=excluded_from_ranking,
            feasible=False,
            failure_reason=(
                "INSUFFICIENT_ROWS_FOR_LAGS: candidate sample does not contain enough "
                "rows to build the lagged design matrix."
            ),
        )
        return CandidateEstimationResult(
            sample=sample,
            design=None,
            transferred_prior=transferred_prior,
            posterior=None,
            draws=None,
            diagnostics=diagnostics,
            reused_overall_tightness=float(pre_break_fit.calibration.selected_tightness),
            draw_seed=seed,
        )

    try:
        design = build_var_design_matrix(sample=sample, lag_order=lag_order)
        posterior = update_niw_posterior(design=design, prior=transferred_prior)
        draws = draw_posterior_samples(posterior=posterior, num_draws=num_draws, seed=seed)
    except (np.linalg.LinAlgError, ValueError) as exc:
        diagnostics = CandidateDiagnostics(
            transition_window=int(transition_window),
            candidate_start_date=candidate_start_date,
            candidate_end_date=candidate_end_date,
            raw_post_break_rows=raw_rows,
            effective_rows_after_lags=effective_rows,
            regressors_per_equation=regressors_per_equation,
            adequacy_status=adequacy_status,
            adequacy_threshold_rule=ADEQUACY_THRESHOLD_RULE,
            excluded_from_ranking=excluded_from_ranking,
            feasible=False,
            failure_reason=f"NUMERICAL_ESTIMATION_FAILURE: {exc}",
        )
        return CandidateEstimationResult(
            sample=sample,
            design=None,
            transferred_prior=transferred_prior,
            posterior=None,
            draws=None,
            diagnostics=diagnostics,
            reused_overall_tightness=float(pre_break_fit.calibration.selected_tightness),
            draw_seed=seed,
        )

    diagnostics = CandidateDiagnostics(
        transition_window=int(transition_window),
        candidate_start_date=candidate_start_date,
        candidate_end_date=candidate_end_date,
        raw_post_break_rows=raw_rows,
        effective_rows_after_lags=effective_rows,
        regressors_per_equation=regressors_per_equation,
        adequacy_status=adequacy_status,
        adequacy_threshold_rule=ADEQUACY_THRESHOLD_RULE,
        excluded_from_ranking=excluded_from_ranking,
        feasible=True,
        failure_reason=None,
    )
    return CandidateEstimationResult(
        sample=sample,
        design=design,
        transferred_prior=transferred_prior,
        posterior=posterior,
        draws=draws,
        diagnostics=diagnostics,
        reused_overall_tightness=float(pre_break_fit.calibration.selected_tightness),
        draw_seed=seed,
    )


def estimate_post_break_candidates(
    *,
    final_panel: pd.DataFrame,
    config: Mapping[str, Any],
    pre_break_fit: PreBreakFitResult,
    num_draws: int,
) -> tuple[CandidateEstimationResult, ...]:
    """Estimate all locked post-break transition-window candidates in order."""
    candidates = get_transition_window_candidates(config)
    return tuple(
        estimate_post_break_candidate(
            final_panel=final_panel,
            config=config,
            pre_break_fit=pre_break_fit,
            transition_window=transition_window,
            num_draws=num_draws,
        )
        for transition_window in candidates
    )


def build_candidate_summary_records(
    results: Iterable[CandidateEstimationResult],
) -> list[dict[str, Any]]:
    """Build machine-readable summary records for candidate estimation outputs."""
    records: list[dict[str, Any]] = []
    for result in results:
        records.append(
            {
                "transition_window": result.diagnostics.transition_window,
                "candidate_start_date": None
                if result.diagnostics.candidate_start_date is None
                else result.diagnostics.candidate_start_date.date().isoformat(),
                "candidate_end_date": None
                if result.diagnostics.candidate_end_date is None
                else result.diagnostics.candidate_end_date.date().isoformat(),
                "raw_post_break_rows": result.diagnostics.raw_post_break_rows,
                "effective_rows_after_lags": result.diagnostics.effective_rows_after_lags,
                "regressors_per_equation": result.diagnostics.regressors_per_equation,
                "adequacy_status": result.diagnostics.adequacy_status,
                "adequacy_threshold_rule": result.diagnostics.adequacy_threshold_rule,
                "excluded_from_ranking": result.diagnostics.excluded_from_ranking,
                "feasible": result.diagnostics.feasible,
                "failure_reason": result.diagnostics.failure_reason,
                "prior_source": "pre_break_posterior",
                "reused_overall_tightness": result.reused_overall_tightness,
                "draw_seed": result.draw_seed,
                "draw_count": 0
                if result.draws is None
                else int(result.draws.coefficient_draws.shape[0]),
            }
        )
    return records


def write_candidate_draw_payloads(
    results: Iterable[CandidateEstimationResult], output_dir: Path
) -> dict[int, Path]:
    """Write feasible candidate draw payloads only."""
    output_dir.mkdir(parents=True, exist_ok=True)
    written_paths: dict[int, Path] = {}
    for result in results:
        if not result.diagnostics.feasible or result.draws is None or result.posterior is None:
            continue
        path = output_dir / f"d_{result.diagnostics.transition_window}.npz"
        np.savez_compressed(
            path,
            coefficient_draws=result.draws.coefficient_draws,
            covariance_draws=result.draws.covariance_draws,
            posterior_mean=result.posterior.posterior_mean,
            posterior_row_cov=result.posterior.posterior_row_cov,
            posterior_scale_matrix=result.posterior.posterior_scale_matrix,
            posterior_degrees_of_freedom=np.asarray(
                [result.posterior.posterior_degrees_of_freedom], dtype=int
            ),
            variable_names=np.asarray(result.draws.variable_names),
            regressor_labels=np.asarray(result.draws.regressor_labels),
            metadata_json=np.asarray(
                [
                    json.dumps(
                        build_candidate_summary_records([result])[0],
                        ensure_ascii=True,
                    )
                ]
            ),
        )
        written_paths[result.diagnostics.transition_window] = path
    return written_paths
