"""Shared Phase 8 result helpers built on the locked contract surface."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from aibvar.robustness.contracts import (
    BRANCH_STATUS_FAILED,
    BRANCH_STATUS_FAILED_REQUIRED_INPUTS,
    BRANCH_STATUS_FAILED_RUNTIME_BACKEND,
    BRANCH_STATUS_PASSED,
    BRANCH_STATUS_SKIPPED_DISABLED,
    build_phase8_branch_result,
    build_phase8_matrix_payload,
)


def build_phase8_passed_branch_result(
    *,
    branch_id: str,
    selected_transition_window: int,
    diagnostic_summary: Mapping[str, Any],
    artifact_path: str | None = None,
) -> dict[str, Any]:
    """Build a passed Phase 8 branch row using the locked 8.1 contract."""

    return build_phase8_branch_result(
        branch_id=branch_id,
        status=BRANCH_STATUS_PASSED,
        failure_reason=None,
        selected_transition_window=selected_transition_window,
        artifact_path=artifact_path,
        diagnostic_summary=diagnostic_summary,
    )


def build_phase8_failed_branch_result(
    *,
    branch_id: str,
    failure_reason: str,
    selected_transition_window: int,
    diagnostic_summary: Mapping[str, Any],
    artifact_path: str | None = None,
) -> dict[str, Any]:
    """Build a generic failing Phase 8 branch row using the locked 8.1 contract."""

    return build_phase8_branch_result(
        branch_id=branch_id,
        status=BRANCH_STATUS_FAILED,
        failure_reason=failure_reason,
        selected_transition_window=selected_transition_window,
        artifact_path=artifact_path,
        diagnostic_summary=diagnostic_summary,
    )


def build_phase8_failed_required_inputs_branch_result(
    *,
    branch_id: str,
    failure_reason: str,
    selected_transition_window: int,
    diagnostic_summary: Mapping[str, Any],
    artifact_path: str | None = None,
) -> dict[str, Any]:
    """Build a failed-required-inputs Phase 8 branch row."""

    return build_phase8_branch_result(
        branch_id=branch_id,
        status=BRANCH_STATUS_FAILED_REQUIRED_INPUTS,
        failure_reason=failure_reason,
        selected_transition_window=selected_transition_window,
        artifact_path=artifact_path,
        diagnostic_summary=diagnostic_summary,
    )


def build_phase8_failed_runtime_backend_branch_result(
    *,
    branch_id: str,
    failure_reason: str,
    selected_transition_window: int,
    diagnostic_summary: Mapping[str, Any],
    artifact_path: str | None = None,
) -> dict[str, Any]:
    """Build a failed-runtime-backend Phase 8 branch row."""

    return build_phase8_branch_result(
        branch_id=branch_id,
        status=BRANCH_STATUS_FAILED_RUNTIME_BACKEND,
        failure_reason=failure_reason,
        selected_transition_window=selected_transition_window,
        artifact_path=artifact_path,
        diagnostic_summary=diagnostic_summary,
    )


def build_phase8_skipped_disabled_branch_result(
    *,
    branch_id: str,
    selected_transition_window: int,
    diagnostic_summary: Mapping[str, Any],
    artifact_path: str | None = None,
) -> dict[str, Any]:
    """Build a skipped-disabled Phase 8 branch row."""

    return build_phase8_branch_result(
        branch_id=branch_id,
        status=BRANCH_STATUS_SKIPPED_DISABLED,
        failure_reason=None,
        selected_transition_window=selected_transition_window,
        artifact_path=artifact_path,
        diagnostic_summary=diagnostic_summary,
    )


def build_phase8_result_matrix(
    *,
    run_id: str,
    selected_transition_window: int,
    branch_results: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Build the top-level Phase 8 matrix using the locked 8.1 failure rules."""

    return build_phase8_matrix_payload(
        run_id=run_id,
        selected_transition_window=selected_transition_window,
        branch_results=branch_results,
    )
