"""Phase 7 contract helpers for LP status, warnings, regime slicing, and seeds."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from aibvar._config import parse_month_end, read_required


PHASE7_PHASE_NAME = "phase7_persistence_estimation"
PHASE7_ASSUMPTION_REFERENCE = (
    ".agent/references/Phase7_Half_Life_And_Warning_Assumption_2026-03-16.md"
)
PHASE7_METHOD_ASSUMPTION_REFERENCE = (
    ".agent/references/Phase7_Persistence_Method_Assumption_2026-03-16.md"
)
LP_LINKED_ISSUE_PATH = ".agent/reviews/phase-7-persistence-lp-integration-issue.md"
PHASE7_REQUIRED_INPUT_ARTIFACTS: tuple[str, ...] = (
    "data/transformed_panel.csv",
    "models/transition_window_selection.json",
)
PHASE7_OPTIONAL_CONTINUITY_ARTIFACTS: tuple[str, ...] = ("erpt/erpt_results.json",)
SELECTION_STATUS_SELECTED = "SELECTED"
PHASE7_STATUS_COMPLETED = "COMPLETED"
PHASE7_STATUS_FAILED_REQUIRED_REGIME_INFEASIBLE = "FAILED_REQUIRED_REGIME_INFEASIBLE"
LP_VALIDATION_STATUS_UNRESOLVED_METHODOLOGY = "UNRESOLVED_METHODOLOGY"
REGIME_PRE_BREAK = "pre_break"
REGIME_POST_BREAK_SELECTED = "post_break_selected"
REGIME_CODE_BY_NAME: dict[str, int] = {
    REGIME_PRE_BREAK: 1,
    REGIME_POST_BREAK_SELECTED: 2,
}
METRIC_TYPE_HALF_LIFE = "half_life"
WARNING_CODE_PERSISTENCE_HALF_LIFE_UNDEFINED = "WARN_PERSISTENCE_HALF_LIFE_UNDEFINED"
WARNING_CODE_PERSISTENCE_LP_UNRESOLVED = "WARN_PERSISTENCE_LP_UNRESOLVED"
ALLOWED_PERSISTENCE_WARNING_CODES: tuple[str, ...] = (
    WARNING_CODE_PERSISTENCE_HALF_LIFE_UNDEFINED,
    WARNING_CODE_PERSISTENCE_LP_UNRESOLVED,
)
PERSISTENCE_WARNING_ROW_FIELDS: tuple[str, ...] = (
    "warning_code",
    "regime",
    "metric_type",
    "affected_draws",
    "total_draws",
    "affected_share",
    "valid_draws",
    "valid_draws_share",
    "detail",
    "timestamp",
)
LP_UNRESOLVED_MISSING_INPUTS: tuple[str, ...] = (
    "persisted_structural_shock_series",
    "time_varying_persistence_target",
    "sign_restriction_draw_collapse_rule",
)
LP_UNRESOLVED_REASON = (
    "LP validation remains unresolved because the current repo does not yet provide a "
    "locked persistence target, a persisted structural shock series, and a sign-restriction "
    "draw-collapse rule."
)
MINIMUM_ROWS_FOR_AR1 = 2


@dataclass(frozen=True)
class Phase7RegimeSlice:
    """Locked Phase 7 regime metadata for later estimator and workflow stages."""

    regime: str
    start_date: pd.Timestamp | None
    end_date: pd.Timestamp | None
    row_count: int
    minimum_rows_for_ar1: int
    ar1_feasible: bool
    lower_bound_inclusive: pd.Timestamp | None
    upper_bound_exclusive: pd.Timestamp | None
    selected_transition_window: int | None


def validate_phase7_selection_payload(selection_payload: Mapping[str, Any]) -> int:
    """Validate the persisted Phase 5 selection contract for Phase 7 use."""
    selection_status = selection_payload.get("selection_status")
    if selection_status != SELECTION_STATUS_SELECTED:
        raise ValueError(
            "Phase 7 requires transition_window_selection.json with "
            f"selection_status={SELECTION_STATUS_SELECTED}."
        )
    selected_transition_window = selection_payload.get("selected_transition_window")
    if not isinstance(selected_transition_window, int):
        raise ValueError(
            "Phase 7 requires an integer selected_transition_window in "
            "transition_window_selection.json."
        )
    if selected_transition_window < 0:
        raise ValueError("Phase 7 requires selected_transition_window >= 0.")
    return selected_transition_window


def validate_phase7_input_contract(*, run_dir: Path) -> dict[str, Any]:
    """Validate the locked Phase 7 upstream artifact/input contract."""
    data_path = run_dir / PHASE7_REQUIRED_INPUT_ARTIFACTS[0]
    selection_path = run_dir / PHASE7_REQUIRED_INPUT_ARTIFACTS[1]
    missing_required_artifacts = [
        artifact_path
        for artifact_path, exists in (
            (PHASE7_REQUIRED_INPUT_ARTIFACTS[0], data_path.exists()),
            (PHASE7_REQUIRED_INPUT_ARTIFACTS[1], selection_path.exists()),
        )
        if not exists
    ]
    if missing_required_artifacts:
        raise FileNotFoundError(
            "Phase 7 requires persisted upstream artifacts: "
            f"{missing_required_artifacts}"
        )

    parsed_selection = json.loads(selection_path.read_text(encoding="utf-8"))
    if not isinstance(parsed_selection, dict):
        raise ValueError(
            "Phase 7 requires transition_window_selection.json to contain a JSON object."
        )
    selected_transition_window = validate_phase7_selection_payload(parsed_selection)

    return {
        "required_input_artifacts": list(PHASE7_REQUIRED_INPUT_ARTIFACTS),
        "optional_continuity_artifacts_present": [
            artifact_path
            for artifact_path in PHASE7_OPTIONAL_CONTINUITY_ARTIFACTS
            if (run_dir / artifact_path).exists()
        ],
        "selected_transition_window": selected_transition_window,
    }


def slice_phase7_regimes(
    *, final_panel: pd.DataFrame, config: Mapping[str, Any], selected_transition_window: int
) -> tuple[Phase7RegimeSlice, Phase7RegimeSlice]:
    """Apply the locked Phase 7 regime definitions to the transformed panel."""
    if selected_transition_window < 0:
        raise ValueError("selected_transition_window must be >= 0.")
    required_columns = {"date", "pi"}
    missing_columns = sorted(required_columns.difference(final_panel.columns))
    if missing_columns:
        raise ValueError(
            "Phase 7 regime slicing requires transformed panel columns "
            f"{sorted(required_columns)}. Missing: {missing_columns}"
        )
    if not pd.api.types.is_datetime64_any_dtype(final_panel["date"]):
        raise ValueError("Phase 7 regime slicing requires a datetime64-like 'date' column.")

    break_date = parse_month_end(
        value=str(read_required(config, "model.break_date")),
        config_key="model.break_date",
    )
    post_break_start = break_date + pd.offsets.MonthEnd(selected_transition_window)
    pre_break_panel = final_panel.loc[final_panel["date"] < break_date, ["date", "pi"]].copy()
    post_break_panel = final_panel.loc[
        final_panel["date"] >= post_break_start, ["date", "pi"]
    ].copy()

    return (
        Phase7RegimeSlice(
            regime=REGIME_PRE_BREAK,
            start_date=(
                None if pre_break_panel.empty else pd.Timestamp(pre_break_panel["date"].min())
            ),
            end_date=(
                None if pre_break_panel.empty else pd.Timestamp(pre_break_panel["date"].max())
            ),
            row_count=int(pre_break_panel.shape[0]),
            minimum_rows_for_ar1=MINIMUM_ROWS_FOR_AR1,
            ar1_feasible=int(pre_break_panel.shape[0]) >= MINIMUM_ROWS_FOR_AR1,
            lower_bound_inclusive=None,
            upper_bound_exclusive=break_date,
            selected_transition_window=None,
        ),
        Phase7RegimeSlice(
            regime=REGIME_POST_BREAK_SELECTED,
            start_date=(
                None
                if post_break_panel.empty
                else pd.Timestamp(post_break_panel["date"].min())
            ),
            end_date=(
                None
                if post_break_panel.empty
                else pd.Timestamp(post_break_panel["date"].max())
            ),
            row_count=int(post_break_panel.shape[0]),
            minimum_rows_for_ar1=MINIMUM_ROWS_FOR_AR1,
            ar1_feasible=int(post_break_panel.shape[0]) >= MINIMUM_ROWS_FOR_AR1,
            lower_bound_inclusive=post_break_start,
            upper_bound_exclusive=None,
            selected_transition_window=selected_transition_window,
        ),
    )


def build_required_regime_failure_reason(regime: str) -> str:
    """Build the locked Phase 7 required-regime failure-reason string."""
    if regime not in REGIME_CODE_BY_NAME:
        raise ValueError(f"Unsupported Phase 7 regime: {regime}")
    return (
        "INSUFFICIENT_ROWS_FOR_AR1: regime "
        f"{regime} cannot support AR(1) after applying the selected regime definition."
    )


def build_phase7_regime_status(regime_slice: Phase7RegimeSlice) -> dict[str, Any]:
    """Build the persisted per-regime status contract for Phase 7."""
    return {
        "regime": regime_slice.regime,
        "sample_start_date": (
            None if regime_slice.start_date is None else regime_slice.start_date.date().isoformat()
        ),
        "sample_end_date": (
            None if regime_slice.end_date is None else regime_slice.end_date.date().isoformat()
        ),
        "row_count": regime_slice.row_count,
        "minimum_rows_for_ar1": regime_slice.minimum_rows_for_ar1,
        "ar1_feasible": regime_slice.ar1_feasible,
        "lower_bound_inclusive": (
            None
            if regime_slice.lower_bound_inclusive is None
            else regime_slice.lower_bound_inclusive.date().isoformat()
        ),
        "upper_bound_exclusive": (
            None
            if regime_slice.upper_bound_exclusive is None
            else regime_slice.upper_bound_exclusive.date().isoformat()
        ),
        "selected_transition_window": regime_slice.selected_transition_window,
        "failure_reason": (
            None
            if regime_slice.ar1_feasible
            else build_required_regime_failure_reason(regime_slice.regime)
        ),
    }


def build_phase7_status(
    regime_slices: Sequence[Phase7RegimeSlice],
) -> tuple[str, str | None, list[dict[str, Any]]]:
    """Build the top-level Phase 7 status and persisted per-regime status entries."""
    regime_statuses = [build_phase7_regime_status(regime_slice) for regime_slice in regime_slices]
    failure_reasons = [
        str(regime_status["failure_reason"])
        for regime_status in regime_statuses
        if regime_status["failure_reason"] is not None
    ]
    if not failure_reasons:
        return PHASE7_STATUS_COMPLETED, None, regime_statuses
    return (
        PHASE7_STATUS_FAILED_REQUIRED_REGIME_INFEASIBLE,
        " | ".join(failure_reasons),
        regime_statuses,
    )


def derive_persistence_bootstrap_seed(
    *, base_seed: int, regime: str, replication_index: int
) -> int:
    """Derive the locked deterministic Phase 7 bootstrap seed."""
    if regime not in REGIME_CODE_BY_NAME:
        raise ValueError(f"Unsupported Phase 7 regime: {regime}")
    if replication_index < 0:
        raise ValueError("replication_index must be >= 0.")
    seed_sequence = np.random.SeedSequence(
        [int(base_seed), REGIME_CODE_BY_NAME[regime], int(replication_index)]
    )
    return int(seed_sequence.generate_state(1, dtype=np.uint32)[0])


def build_persistence_warning_row(
    *,
    warning_code: str,
    regime: str | None,
    metric_type: str | None,
    affected_draws: int | None,
    total_draws: int | None,
    valid_draws: int | None,
    detail: str,
    timestamp: str,
) -> dict[str, Any]:
    """Build the locked Phase 7 warning-row schema."""
    if not isinstance(detail, str) or not detail.strip():
        raise ValueError("Phase 7 warning rows require a non-empty detail string.")
    if not isinstance(timestamp, str) or not timestamp.strip():
        raise ValueError("Phase 7 warning rows require a non-empty timestamp string.")
    if warning_code not in ALLOWED_PERSISTENCE_WARNING_CODES:
        raise ValueError(
            "Phase 7 warning rows require a locked warning code. "
            f"Received: {warning_code}"
        )

    if warning_code == WARNING_CODE_PERSISTENCE_LP_UNRESOLVED:
        if any(
            value is not None
            for value in (
                regime,
                metric_type,
                affected_draws,
                total_draws,
                valid_draws,
            )
        ):
            raise ValueError(
                "WARN_PERSISTENCE_LP_UNRESOLVED requires null regime, metric, and draw counts."
            )
        return {
            "warning_code": warning_code,
            "regime": None,
            "metric_type": None,
            "affected_draws": None,
            "total_draws": None,
            "affected_share": None,
            "valid_draws": None,
            "valid_draws_share": None,
            "detail": detail,
            "timestamp": timestamp,
        }

    if regime not in REGIME_CODE_BY_NAME:
        raise ValueError(f"Unsupported Phase 7 regime: {regime}")
    if metric_type is None:
        raise ValueError("Phase 7 warning rows require metric_type for draw-level warnings.")
    if (
        affected_draws is None
        or total_draws is None
        or valid_draws is None
        or affected_draws < 0
        or total_draws < 0
        or valid_draws < 0
        or affected_draws > total_draws
        or valid_draws > total_draws
        or affected_draws + valid_draws != total_draws
    ):
        raise ValueError("Phase 7 draw-level warning rows require consistent non-negative counts.")

    affected_share = 0.0 if total_draws == 0 else affected_draws / total_draws
    valid_draws_share = 0.0 if total_draws == 0 else valid_draws / total_draws
    return {
        "warning_code": warning_code,
        "regime": regime,
        "metric_type": metric_type,
        "affected_draws": int(affected_draws),
        "total_draws": int(total_draws),
        "affected_share": float(affected_share),
        "valid_draws": int(valid_draws),
        "valid_draws_share": float(valid_draws_share),
        "detail": detail,
        "timestamp": timestamp,
    }


def build_lp_validation_unresolved_payload(
    *,
    run_id: str,
    selected_transition_window: int | None,
    missing_inputs: Sequence[str] = LP_UNRESOLVED_MISSING_INPUTS,
) -> dict[str, Any]:
    """Build the locked unresolved `lp_validation.json` payload."""
    if not isinstance(run_id, str) or not run_id.strip():
        raise ValueError("run_id must be a non-empty string.")
    normalized_missing_inputs = [str(value) for value in missing_inputs]
    if any(not value.strip() for value in normalized_missing_inputs):
        raise ValueError("missing_inputs must contain non-empty strings only.")
    if selected_transition_window is not None and selected_transition_window < 0:
        raise ValueError("selected_transition_window must be >= 0 when provided.")

    return {
        "phase": PHASE7_PHASE_NAME,
        "run_id": run_id,
        "lp_validation_status": LP_VALIDATION_STATUS_UNRESOLVED_METHODOLOGY,
        "executed": False,
        "reason": LP_UNRESOLVED_REASON,
        "selected_transition_window": selected_transition_window,
        "missing_inputs": normalized_missing_inputs,
        "linked_issue_path": LP_LINKED_ISSUE_PATH,
    }
