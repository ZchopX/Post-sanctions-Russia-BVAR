"""FEVD-dominance branch execution helpers for Phase 8.3."""

from __future__ import annotations

from typing import Sequence

import numpy as np

from aibvar.robustness.core import Phase8BranchComputationResult
from aibvar.robustness.results import (
    build_phase8_failed_branch_result,
    build_phase8_failed_required_inputs_branch_result,
    build_phase8_passed_branch_result,
    build_phase8_skipped_disabled_branch_result,
)
from aibvar.structural.fevd import (
    FEVD_DOMINANCE_HORIZON,
    FEVD_DOMINANCE_THRESHOLD,
    LOCKED_FEVD_DOMINANCE_MAPPING,
    evaluate_locked_fevd_dominance,
)
from aibvar.structural.sign_restrictions import REQUIRED_VARIABLE_ORDER, SHOCK_ORDER


FEVD_DOMINANCE_BRANCH_ID = "fevd_dominance"


def run_fevd_dominance_branch(
    *,
    accepted_irfs: np.ndarray | None,
    selected_transition_window: int,
    enabled: bool = True,
    variable_names: Sequence[str] = REQUIRED_VARIABLE_ORDER,
    shock_names: Sequence[str] = SHOCK_ORDER,
    horizon: int = FEVD_DOMINANCE_HORIZON,
    threshold: float = FEVD_DOMINANCE_THRESHOLD,
) -> Phase8BranchComputationResult:
    """Evaluate the locked FEVD-dominance branch using the Phase 8.2 FEVD surface."""
    if selected_transition_window < 0:
        raise ValueError("selected_transition_window must be >= 0.")
    if not enabled:
        branch_result = build_phase8_skipped_disabled_branch_result(
            branch_id=FEVD_DOMINANCE_BRANCH_ID,
            selected_transition_window=selected_transition_window,
            diagnostic_summary={"toggle": "robustness.fevd.enabled"},
        )
        return Phase8BranchComputationResult(
            branch_result=branch_result,
            detail_payload={
                "branch_id": FEVD_DOMINANCE_BRANCH_ID,
                "selected_transition_window": selected_transition_window,
                "branch_result": branch_result,
                "mapping_records": [],
                "decision_rule": {
                    "decision_statistic": "median_share",
                    "horizon": int(horizon),
                    "threshold": float(threshold),
                },
            },
        )

    if accepted_irfs is None:
        branch_result = build_phase8_failed_required_inputs_branch_result(
            branch_id=FEVD_DOMINANCE_BRANCH_ID,
            failure_reason="MISSING_FEVD_INPUTS: accepted structural IRFs were not provided.",
            selected_transition_window=selected_transition_window,
            diagnostic_summary={"accepted_structural_draw_count": 0},
        )
        return Phase8BranchComputationResult(
            branch_result=branch_result,
            detail_payload={
                "branch_id": FEVD_DOMINANCE_BRANCH_ID,
                "selected_transition_window": selected_transition_window,
                "branch_result": branch_result,
                "mapping_records": [],
                "decision_rule": {
                    "decision_statistic": "median_share",
                    "horizon": int(horizon),
                    "threshold": float(threshold),
                },
            },
        )

    accepted_irf_surface = np.asarray(accepted_irfs, dtype=float)
    accepted_structural_draw_count = int(accepted_irf_surface.shape[0])
    if accepted_structural_draw_count == 0:
        branch_result = build_phase8_failed_required_inputs_branch_result(
            branch_id=FEVD_DOMINANCE_BRANCH_ID,
            failure_reason=(
                "ZERO_ACCEPTED_STRUCTURAL_DRAWS: FEVD dominance requires one or more "
                "accepted structural draws."
            ),
            selected_transition_window=selected_transition_window,
            diagnostic_summary={"accepted_structural_draw_count": 0},
        )
        return Phase8BranchComputationResult(
            branch_result=branch_result,
            detail_payload={
                "branch_id": FEVD_DOMINANCE_BRANCH_ID,
                "selected_transition_window": selected_transition_window,
                "branch_result": branch_result,
                "mapping_records": [],
                "decision_rule": {
                    "decision_statistic": "median_share",
                    "horizon": int(horizon),
                    "threshold": float(threshold),
                },
            },
        )

    try:
        mapping_records = evaluate_locked_fevd_dominance(
            accepted_irfs=accepted_irf_surface,
            variable_names=variable_names,
            shock_names=shock_names,
            horizon=horizon,
            threshold=threshold,
        )
    except ValueError as exc:
        branch_result = build_phase8_failed_required_inputs_branch_result(
            branch_id=FEVD_DOMINANCE_BRANCH_ID,
            failure_reason=f"INVALID_FEVD_INPUTS: {exc}",
            selected_transition_window=selected_transition_window,
            diagnostic_summary={"accepted_structural_draw_count": accepted_structural_draw_count},
        )
        return Phase8BranchComputationResult(
            branch_result=branch_result,
            detail_payload={
                "branch_id": FEVD_DOMINANCE_BRANCH_ID,
                "selected_transition_window": selected_transition_window,
                "branch_result": branch_result,
                "mapping_records": [],
                "decision_rule": {
                    "decision_statistic": "median_share",
                    "horizon": int(horizon),
                    "threshold": float(threshold),
                },
            },
        )

    failing_records = [
        record
        for record in mapping_records
        if record["median_share"] is None or float(record["median_share"]) < threshold
    ]
    diagnostic_summary = {
        "accepted_structural_draw_count": accepted_structural_draw_count,
        "checked_mapping_count": len(mapping_records),
        "failing_mapping_count": len(failing_records),
        "minimum_median_share": None
        if not mapping_records
        else float(min(record["median_share"] for record in mapping_records)),
        "decision_statistic": "median_share",
        "threshold": float(threshold),
        "horizon": int(horizon),
    }
    if failing_records:
        failing_mapping_labels = ", ".join(
            f"{record['shock_name']}->{record['variable_name']}" for record in failing_records
        )
        branch_result = build_phase8_failed_branch_result(
            branch_id=FEVD_DOMINANCE_BRANCH_ID,
            failure_reason=(
                "FEVD_DOMINANCE_THRESHOLD_NOT_MET: posterior median FEVD shares fell below "
                f"{threshold:.2f} for {failing_mapping_labels}."
            ),
            selected_transition_window=selected_transition_window,
            diagnostic_summary=diagnostic_summary,
        )
    else:
        branch_result = build_phase8_passed_branch_result(
            branch_id=FEVD_DOMINANCE_BRANCH_ID,
            selected_transition_window=selected_transition_window,
            diagnostic_summary=diagnostic_summary,
        )

    return Phase8BranchComputationResult(
        branch_result=branch_result,
        detail_payload={
            "branch_id": FEVD_DOMINANCE_BRANCH_ID,
            "selected_transition_window": selected_transition_window,
            "branch_result": branch_result,
            "decision_rule": {
                "decision_statistic": "median_share",
                "horizon": int(horizon),
                "threshold": float(threshold),
                "locked_mapping": [
                    {"shock_name": shock_name, "variable_name": variable_name}
                    for shock_name, variable_name in LOCKED_FEVD_DOMINANCE_MAPPING
                ],
            },
            "mapping_records": mapping_records,
        },
    )
