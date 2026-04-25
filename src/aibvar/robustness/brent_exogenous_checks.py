"""Brent exogenous robustness branch helpers for Phase 8."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping

import pandas as pd

from aibvar._config import read_required
from aibvar.robustness.core import Phase8BranchComputationResult, run_structural_robustness_branch
from aibvar.robustness.results import (
    build_phase8_failed_required_inputs_branch_result,
    build_phase8_skipped_disabled_branch_result,
)
from aibvar.structural import REQUIRED_VARIABLE_ORDER, SHOCK_ORDER


BRENT_EXOGENOUS_VARX_BRANCH_ID = "brent_exogenous_varx"
EXPECTED_EXOGENOUS_SERIES_COLUMNS: tuple[str, ...] = ("date", "brent_exog")


def _build_exogenous_series_summary(
    *,
    exogenous_frame: pd.DataFrame | None,
    config: Mapping[str, Any],
) -> dict[str, Any]:
    if exogenous_frame is None or exogenous_frame.empty:
        return {
            "series_name": "brent_exog",
            "source_column": str(read_required(config, "data.columns.brent")),
            "transform": str(read_required(config, "robustness.brent_exogenous.transform")),
            "row_count": 0,
            "non_missing_row_count": 0,
            "sample_start_date": None,
            "sample_end_date": None,
        }

    return {
        "series_name": "brent_exog",
        "source_column": str(read_required(config, "data.columns.brent")),
        "transform": str(read_required(config, "robustness.brent_exogenous.transform")),
        "row_count": int(exogenous_frame.shape[0]),
        "non_missing_row_count": int(exogenous_frame["brent_exog"].notna().sum()),
        "sample_start_date": exogenous_frame["date"].min().date().isoformat(),
        "sample_end_date": exogenous_frame["date"].max().date().isoformat(),
    }


def _failed_required_inputs_result(
    *,
    config: Mapping[str, Any],
    selected_transition_window: int,
    failure_reason: str,
    exogenous_frame: pd.DataFrame | None,
) -> Phase8BranchComputationResult:
    branch_result = build_phase8_failed_required_inputs_branch_result(
        branch_id=BRENT_EXOGENOUS_VARX_BRANCH_ID,
        failure_reason=failure_reason,
        selected_transition_window=selected_transition_window,
        diagnostic_summary={
            "toggle": "robustness.brent_exogenous.enabled",
            "exogenous_series_available": exogenous_frame is not None,
        },
    )
    return Phase8BranchComputationResult(
        branch_result=branch_result,
        detail_payload={
            "branch_id": BRENT_EXOGENOUS_VARX_BRANCH_ID,
            "selected_transition_window": selected_transition_window,
            "branch_result": branch_result,
            "specification": {
                "lag_order": int(read_required(config, "model.baseline_lag")),
                "exogenous_transform": str(
                    read_required(config, "robustness.brent_exogenous.transform")
                ),
                "exogenous_variable_name": "brent_exog",
                "exogenous_lag_labels": [
                    f"brent_exog_lag{lag}"
                    for lag in range(
                        1, int(read_required(config, "model.baseline_lag")) + 1
                    )
                ],
                "exogenous_tightness_multiplier": float(
                    read_required(
                        config,
                        "robustness.brent_exogenous.exogenous_tightness_multiplier",
                    )
                ),
                "ruonia_first_difference": False,
                "nonlinear_mode": "none",
            },
            "variable_order": list(REQUIRED_VARIABLE_ORDER),
            "shock_order": list(SHOCK_ORDER),
            "exogenous_series": _build_exogenous_series_summary(
                exogenous_frame=exogenous_frame,
                config=config,
            ),
        },
    )


def run_brent_exogenous_branch(
    *,
    final_panel: pd.DataFrame,
    exogenous_frame: pd.DataFrame | None,
    config: Mapping[str, Any],
    selected_transition_window: int,
    num_draws: int = 100,
    exogenous_load_failure_reason: str | None = None,
) -> Phase8BranchComputationResult:
    """Run the Brent exogenous BVARX-style robustness branch when enabled."""
    enabled = bool(read_required(config, "robustness.brent_exogenous.enabled"))
    if not enabled:
        branch_result = build_phase8_skipped_disabled_branch_result(
            branch_id=BRENT_EXOGENOUS_VARX_BRANCH_ID,
            selected_transition_window=selected_transition_window,
            diagnostic_summary={"toggle": "robustness.brent_exogenous.enabled"},
        )
        return Phase8BranchComputationResult(
            branch_result=branch_result,
            detail_payload={
                "branch_id": BRENT_EXOGENOUS_VARX_BRANCH_ID,
                "selected_transition_window": selected_transition_window,
                "branch_result": branch_result,
            },
        )

    if exogenous_load_failure_reason is not None:
        return _failed_required_inputs_result(
            config=config,
            selected_transition_window=selected_transition_window,
            failure_reason=exogenous_load_failure_reason,
            exogenous_frame=exogenous_frame,
        )
    if exogenous_frame is None:
        return _failed_required_inputs_result(
            config=config,
            selected_transition_window=selected_transition_window,
            failure_reason=(
                "MISSING_EXOGENOUS_SERIES_ARTIFACT: Phase 8 Brent exogenous branch "
                "requires data/exogenous_series.csv."
            ),
            exogenous_frame=None,
        )
    if list(exogenous_frame.columns) != list(EXPECTED_EXOGENOUS_SERIES_COLUMNS):
        return _failed_required_inputs_result(
            config=config,
            selected_transition_window=selected_transition_window,
            failure_reason=(
                "INVALID_EXOGENOUS_SERIES_ARTIFACT: expected columns "
                f"{list(EXPECTED_EXOGENOUS_SERIES_COLUMNS)}."
            ),
            exogenous_frame=exogenous_frame,
        )
    if not pd.api.types.is_datetime64_any_dtype(exogenous_frame["date"]):
        return _failed_required_inputs_result(
            config=config,
            selected_transition_window=selected_transition_window,
            failure_reason=(
                "INVALID_EXOGENOUS_SERIES_ARTIFACT: column 'date' must be "
                "datetime64-like."
            ),
            exogenous_frame=exogenous_frame,
        )
    if exogenous_frame["date"].duplicated(keep=False).any():
        return _failed_required_inputs_result(
            config=config,
            selected_transition_window=selected_transition_window,
            failure_reason=(
                "INVALID_EXOGENOUS_SERIES_ARTIFACT: duplicate dates detected in "
                "data/exogenous_series.csv."
            ),
            exogenous_frame=exogenous_frame,
        )
    if int(exogenous_frame["brent_exog"].notna().sum()) == 0:
        return _failed_required_inputs_result(
            config=config,
            selected_transition_window=selected_transition_window,
            failure_reason=(
                "UNUSABLE_EXOGENOUS_SERIES_ARTIFACT: Brent exogenous series does not "
                "contain any non-missing transformed observations."
            ),
            exogenous_frame=exogenous_frame,
        )

    result = run_structural_robustness_branch(
        final_panel=final_panel,
        config=config,
        selected_transition_window=selected_transition_window,
        branch_id=BRENT_EXOGENOUS_VARX_BRANCH_ID,
        lag_order=int(read_required(config, "model.baseline_lag")),
        num_draws=num_draws,
        exogenous_frame=exogenous_frame,
        exogenous_variable_name="brent_exog",
        exogenous_tightness_multiplier=float(
            read_required(
                config,
                "robustness.brent_exogenous.exogenous_tightness_multiplier",
            )
        ),
        extra_specification_metadata={
            "exogenous_transform": str(
                read_required(config, "robustness.brent_exogenous.transform")
            )
        },
    )
    return replace(
        result,
        detail_payload={
            **result.detail_payload,
            "exogenous_series": _build_exogenous_series_summary(
                exogenous_frame=exogenous_frame,
                config=config,
            ),
        },
    )
