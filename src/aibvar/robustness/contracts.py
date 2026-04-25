"""Phase 8 contract constants and schema helpers for robustness scaffolding."""

from __future__ import annotations

from typing import Any, Mapping, Sequence


PHASE8_PHASE_NAME = "phase8_robustness_suite"
PHASE8_WORKFLOW_FLAG = "--phase8-robustness-suite"
PHASE8_MATRIX_JSON_RELATIVE_PATH = "reports/robustness_matrix.json"
PHASE8_MATRIX_MARKDOWN_RELATIVE_PATH = "reports/robustness_matrix.md"
PHASE8_RUONIA_PRIOR_DECISION_REFERENCE = (
    ".agent/references/Phase8_RUONIA_First_Difference_Prior_Decision_2026-03-16.md"
)

PHASE8_STATUS_COMPLETED = "COMPLETED"
PHASE8_STATUS_FAILED_REQUIRED_BRANCHES = "FAILED_REQUIRED_BRANCHES"
ALLOWED_PHASE8_STATUSES: tuple[str, ...] = (
    PHASE8_STATUS_COMPLETED,
    PHASE8_STATUS_FAILED_REQUIRED_BRANCHES,
)

BRANCH_STATUS_PASSED = "PASSED"
BRANCH_STATUS_FAILED = "FAILED"
BRANCH_STATUS_FAILED_REQUIRED_INPUTS = "FAILED_REQUIRED_INPUTS"
BRANCH_STATUS_FAILED_RUNTIME_BACKEND = "FAILED_RUNTIME_BACKEND"
BRANCH_STATUS_SKIPPED_DISABLED = "SKIPPED_DISABLED"
ALLOWED_PHASE8_BRANCH_STATUSES: tuple[str, ...] = (
    BRANCH_STATUS_PASSED,
    BRANCH_STATUS_FAILED,
    BRANCH_STATUS_FAILED_REQUIRED_INPUTS,
    BRANCH_STATUS_FAILED_RUNTIME_BACKEND,
    BRANCH_STATUS_SKIPPED_DISABLED,
)
PHASE8_REQUIRED_FAILURE_BRANCH_STATUSES: tuple[str, ...] = (
    BRANCH_STATUS_FAILED,
    BRANCH_STATUS_FAILED_REQUIRED_INPUTS,
    BRANCH_STATUS_FAILED_RUNTIME_BACKEND,
)
PHASE8_NON_FAILING_BRANCH_STATUSES: tuple[str, ...] = (
    BRANCH_STATUS_PASSED,
    BRANCH_STATUS_SKIPPED_DISABLED,
)
PHASE8_EXECUTED_BRANCH_STATUSES: tuple[str, ...] = (
    BRANCH_STATUS_PASSED,
    BRANCH_STATUS_FAILED,
    BRANCH_STATUS_FAILED_REQUIRED_INPUTS,
    BRANCH_STATUS_FAILED_RUNTIME_BACKEND,
)

PHASE8_REQUIRED_MATRIX_FIELDS: tuple[str, ...] = (
    "phase",
    "run_id",
    "phase8_status",
    "failure_reason",
    "required_branch_failures",
    "selected_transition_window",
    "branch_results",
)
PHASE8_REQUIRED_BRANCH_FIELDS: tuple[str, ...] = (
    "branch_id",
    "status",
    "failure_reason",
    "selected_transition_window",
    "artifact_path",
    "diagnostic_summary",
)


def _require_non_empty_string(*, value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string.")
    return value


def _require_selected_transition_window(
    *, value: int, field_name: str = "selected_transition_window"
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field_name} must be an integer.")
    if value < 0:
        raise ValueError(f"{field_name} must be >= 0.")
    return value


def build_phase8_branch_result(
    *,
    branch_id: str,
    status: str,
    failure_reason: str | None,
    selected_transition_window: int,
    artifact_path: str | None,
    diagnostic_summary: Mapping[str, Any],
) -> dict[str, Any]:
    """Build the locked per-branch Phase 8 result payload.

    `artifact_path` is required as a field by the Phase 8 contract but may remain `None`
    during pre-workflow scaffolding stages that intentionally avoid artifact writing.
    """

    normalized_branch_id = _require_non_empty_string(
        value=branch_id,
        field_name="branch_id",
    )
    if status not in ALLOWED_PHASE8_BRANCH_STATUSES:
        raise ValueError(
            "Phase 8 branch status must be one of the locked status values. "
            f"Received: {status}"
        )
    normalized_selected_transition_window = _require_selected_transition_window(
        value=selected_transition_window
    )
    if artifact_path is not None:
        _require_non_empty_string(value=artifact_path, field_name="artifact_path")
    if not isinstance(diagnostic_summary, Mapping):
        raise ValueError("diagnostic_summary must be a mapping.")

    if status in PHASE8_REQUIRED_FAILURE_BRANCH_STATUSES:
        normalized_failure_reason = _require_non_empty_string(
            value="" if failure_reason is None else failure_reason,
            field_name="failure_reason",
        )
    else:
        if failure_reason is not None:
            raise ValueError(
                "failure_reason must be null for non-failing Phase 8 branch statuses."
            )
        normalized_failure_reason = None

    return {
        "branch_id": normalized_branch_id,
        "status": status,
        "failure_reason": normalized_failure_reason,
        "selected_transition_window": normalized_selected_transition_window,
        "artifact_path": artifact_path,
        "diagnostic_summary": dict(diagnostic_summary),
    }


def build_phase8_matrix_payload(
    *,
    run_id: str,
    selected_transition_window: int,
    branch_results: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Build the top-level Phase 8 robustness matrix payload from branch rows."""

    normalized_run_id = _require_non_empty_string(value=run_id, field_name="run_id")
    normalized_selected_transition_window = _require_selected_transition_window(
        value=selected_transition_window
    )
    if isinstance(branch_results, (str, bytes)) or not isinstance(branch_results, Sequence):
        raise ValueError("branch_results must be a sequence of branch-result mappings.")
    if len(branch_results) == 0:
        raise ValueError("branch_results must contain at least one branch result.")

    normalized_branch_results: list[dict[str, Any]] = []
    required_branch_failures: list[str] = []
    failure_reason_parts: list[str] = []
    seen_branch_ids: set[str] = set()
    for branch_result in branch_results:
        if not isinstance(branch_result, Mapping):
            raise ValueError("Each Phase 8 branch result must be a mapping.")
        missing_branch_fields = [
            field_name
            for field_name in PHASE8_REQUIRED_BRANCH_FIELDS
            if field_name not in branch_result
        ]
        if missing_branch_fields:
            raise ValueError(
                "Phase 8 branch results are missing required fields: "
                f"{missing_branch_fields}"
            )
        normalized_branch_result = build_phase8_branch_result(
            branch_id=branch_result["branch_id"],
            status=branch_result["status"],
            failure_reason=(
                None
                if branch_result["failure_reason"] is None
                else branch_result["failure_reason"]
            ),
            selected_transition_window=branch_result["selected_transition_window"],
            artifact_path=(
                None
                if branch_result["artifact_path"] is None
                else branch_result["artifact_path"]
            ),
            diagnostic_summary=branch_result["diagnostic_summary"],
        )
        if normalized_branch_result["branch_id"] in seen_branch_ids:
            raise ValueError(
                "Phase 8 branch results require unique branch_id values. "
                f"Duplicate: {normalized_branch_result['branch_id']}"
            )
        if (
            normalized_branch_result["selected_transition_window"]
            != normalized_selected_transition_window
        ):
            raise ValueError(
                "Phase 8 branch results must match the top-level "
                "selected_transition_window."
            )
        seen_branch_ids.add(normalized_branch_result["branch_id"])
        normalized_branch_results.append(normalized_branch_result)

        if normalized_branch_result["status"] in PHASE8_REQUIRED_FAILURE_BRANCH_STATUSES:
            required_branch_failures.append(normalized_branch_result["branch_id"])
            failure_reason_parts.append(
                f"{normalized_branch_result['branch_id']}: "
                f"{normalized_branch_result['failure_reason']}"
            )

    phase8_status = (
        PHASE8_STATUS_COMPLETED
        if not required_branch_failures
        else PHASE8_STATUS_FAILED_REQUIRED_BRANCHES
    )
    failure_reason = None if not failure_reason_parts else " | ".join(failure_reason_parts)

    return {
        "phase": PHASE8_PHASE_NAME,
        "run_id": normalized_run_id,
        "phase8_status": phase8_status,
        "failure_reason": failure_reason,
        "required_branch_failures": required_branch_failures,
        "selected_transition_window": normalized_selected_transition_window,
        "branch_results": normalized_branch_results,
    }


def validate_phase8_matrix_contract(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and normalize the locked Phase 8 matrix contract payload."""

    if not isinstance(payload, Mapping):
        raise ValueError("Phase 8 matrix payload must be a mapping.")
    missing_top_level_fields = [
        field_name for field_name in PHASE8_REQUIRED_MATRIX_FIELDS if field_name not in payload
    ]
    if missing_top_level_fields:
        raise ValueError(
            "Phase 8 matrix payload is missing required fields: "
            f"{missing_top_level_fields}"
        )
    if payload["phase"] != PHASE8_PHASE_NAME:
        raise ValueError(
            "Phase 8 matrix payload requires the locked phase name "
            f"{PHASE8_PHASE_NAME}."
        )

    normalized_payload = build_phase8_matrix_payload(
        run_id=payload["run_id"],
        selected_transition_window=payload["selected_transition_window"],
        branch_results=payload["branch_results"],
    )
    if payload["phase8_status"] != normalized_payload["phase8_status"]:
        raise ValueError("phase8_status does not match the locked branch failure counting rule.")
    if payload["failure_reason"] != normalized_payload["failure_reason"]:
        raise ValueError("failure_reason does not match the locked Phase 8 failure summary.")
    if payload["required_branch_failures"] != normalized_payload["required_branch_failures"]:
        raise ValueError(
            "required_branch_failures does not match the locked Phase 8 failure set."
        )
    return normalized_payload


def validate_phase8_materialized_matrix_contract(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate the final Phase 8 matrix contract after branch artifacts are materialized."""

    normalized_payload = validate_phase8_matrix_contract(payload)
    for branch_result in normalized_payload["branch_results"]:
        if (
            branch_result["status"] in PHASE8_EXECUTED_BRANCH_STATUSES
            and branch_result["artifact_path"] is None
        ):
            raise ValueError(
                "Phase 8 materialized matrix rows require artifact_path for executed "
                f"branches. Missing artifact_path for {branch_result['branch_id']}."
            )
    return normalized_payload


# ---------------------------------------------------------------------------
# Stan BVAR robustness branch: artifact paths
# ---------------------------------------------------------------------------

STAN_BVAR_ROBUSTNESS_DETAIL_ARTIFACT_RELATIVE_PATH = (
    "reports/robustness/stan_bvar_robustness.json"
)
STAN_BVAR_ROBUSTNESS_SENSITIVITY_ARTIFACT_RELATIVE_PATH = (
    "reports/robustness/stan_bvar_robustness_sensitivity.json"
)

# ---------------------------------------------------------------------------
# Stan BVAR robustness branch: execution stage
# ---------------------------------------------------------------------------

STAN_EXECUTION_STAGE_INPUT_VALIDATION = "input_validation"
STAN_EXECUTION_STAGE_COMPILE = "compile"
STAN_EXECUTION_STAGE_SAMPLE = "sample"
STAN_EXECUTION_STAGE_DIAGNOSTICS = "diagnostics"
STAN_EXECUTION_STAGE_ARTIFACT_MATERIALIZATION = "artifact_materialization"
STAN_EXECUTION_STAGE_ALLOWED_VALUES: tuple[str, ...] = (
    STAN_EXECUTION_STAGE_INPUT_VALIDATION,
    STAN_EXECUTION_STAGE_COMPILE,
    STAN_EXECUTION_STAGE_SAMPLE,
    STAN_EXECUTION_STAGE_DIAGNOSTICS,
    STAN_EXECUTION_STAGE_ARTIFACT_MATERIALIZATION,
)

# ---------------------------------------------------------------------------
# Stan BVAR robustness branch: regime and parity status
# ---------------------------------------------------------------------------

STAN_REGIME_STATUS_COMPLETED = "COMPLETED"
STAN_REGIME_STATUS_FAILED_RUNTIME_BACKEND = "FAILED_RUNTIME_BACKEND"
STAN_REGIME_STATUS_NOT_EXECUTED_UPSTREAM_FAILURE = "NOT_EXECUTED_UPSTREAM_FAILURE"
STAN_REGIME_STATUS_SKIPPED_DISABLED = "SKIPPED_DISABLED"
STAN_REGIME_STATUS_ALLOWED_VALUES: tuple[str, ...] = (
    STAN_REGIME_STATUS_COMPLETED,
    STAN_REGIME_STATUS_FAILED_RUNTIME_BACKEND,
    STAN_REGIME_STATUS_NOT_EXECUTED_UPSTREAM_FAILURE,
    STAN_REGIME_STATUS_SKIPPED_DISABLED,
)

STAN_PARITY_STATUS_ALIGNED = "ALIGNED"
STAN_PARITY_STATUS_PARTIAL = "PARTIAL"
STAN_PARITY_STATUS_NOT_COMPARABLE = "NOT_COMPARABLE"
STAN_PARITY_STATUS_ALLOWED_VALUES: tuple[str, ...] = (
    STAN_PARITY_STATUS_ALIGNED,
    STAN_PARITY_STATUS_PARTIAL,
    STAN_PARITY_STATUS_NOT_COMPARABLE,
)

# ---------------------------------------------------------------------------
# Stan BVAR robustness branch: detail payload required sections and fields
# ---------------------------------------------------------------------------

STAN_REQUIRED_BRANCH_DETAIL_SECTIONS: tuple[str, ...] = (
    "branch_id",
    "selected_transition_window",
    "branch_result",
    "execution_stage",
    "reference",
    "specification",
    "input_contract",
    "pre_break",
    "post_break_selected",
    "diagnostics_summary",
    "raw_metrics",
    "parity_summary",
)

STAN_REQUIRED_SPECIFICATION_FIELDS: tuple[str, ...] = (
    "model_family",
    "baseline_lag",
    "variable_order",
    "break_date",
    "selected_transition_window",
    "prior_family",
    "posterior_family",
    "draw_configuration",
    "stan_program_identity",
)

STAN_REQUIRED_INPUT_CONTRACT_FIELDS: tuple[str, ...] = (
    "upstream_artifacts",
    "panel_coverage",
    "selected_transition_window_contract",
    "variable_order",
    "regressor_labels",
)

STAN_REQUIRED_REGIME_FIELDS: tuple[str, ...] = (
    "regime_status",
    "sample_start_date",
    "sample_end_date",
    "row_count",
    "effective_rows_after_lags",
    "regressor_count",
    "draw_count",
    "variable_order",
    "regressor_labels",
    "prior_hyperparameters",
    "posterior_summary",
    "failure_context",
)

# draw_count, prior_hyperparameters, posterior_summary must be non-null when
# regime_status is COMPLETED; they are allowed to be null otherwise.
STAN_NULLABLE_REGIME_FIELDS_FOR_INCOMPLETE_REGIMES: tuple[str, ...] = (
    "draw_count",
    "prior_hyperparameters",
    "posterior_summary",
)

STAN_REQUIRED_DIAGNOSTICS_SUMMARY_FIELDS: tuple[str, ...] = (
    "backend",
    "model_variant",
    "passed",
    "failed_checks",
    "pre_break_observation_count",
    "post_break_observation_count",
    "chains",
    "iter_warmup",
    "iter_sampling",
)

STAN_REQUIRED_PARITY_SUMMARY_FIELDS: tuple[str, ...] = (
    "parity_status",
    "parity_targets",
    "metadata_alignment",
    "numerical_comparison_summary",
    "known_limitations",
)


def validate_stan_branch_detail_contract(payload: Mapping[str, Any]) -> None:
    """Validate the locked Step 1 Stan BVAR branch detail payload contract.

    This validator enforces the full contract for the real Stan BVAR branch
    as defined in ``phase-8-stan-contracts-and-artifact-plan.md``. The current
    probe output does not conform; compliance is required starting from Step 1.3.

    Raises ``ValueError`` with a clear message on the first contract violation.
    """
    if not isinstance(payload, Mapping):
        raise ValueError("Stan branch detail payload must be a mapping.")

    missing_sections = [
        s for s in STAN_REQUIRED_BRANCH_DETAIL_SECTIONS if s not in payload
    ]
    if missing_sections:
        raise ValueError(
            f"Stan branch detail payload missing required sections: {missing_sections}"
        )

    execution_stage = payload["execution_stage"]
    if execution_stage not in STAN_EXECUTION_STAGE_ALLOWED_VALUES:
        raise ValueError(
            "Stan branch detail execution_stage must be one of "
            f"{STAN_EXECUTION_STAGE_ALLOWED_VALUES}. Received: {execution_stage!r}"
        )

    spec = payload["specification"]
    if not isinstance(spec, Mapping):
        raise ValueError("Stan branch detail specification must be a mapping.")
    missing_spec = [f for f in STAN_REQUIRED_SPECIFICATION_FIELDS if f not in spec]
    if missing_spec:
        raise ValueError(
            f"Stan branch detail specification missing required fields: {missing_spec}"
        )

    input_contract = payload["input_contract"]
    if not isinstance(input_contract, Mapping):
        raise ValueError("Stan branch detail input_contract must be a mapping.")
    missing_input = [
        f for f in STAN_REQUIRED_INPUT_CONTRACT_FIELDS if f not in input_contract
    ]
    if missing_input:
        raise ValueError(
            f"Stan branch detail input_contract missing required fields: {missing_input}"
        )

    for section_name in ("pre_break", "post_break_selected"):
        regime = payload[section_name]
        if not isinstance(regime, Mapping):
            raise ValueError(f"Stan branch detail {section_name} must be a mapping.")
        missing_regime = [f for f in STAN_REQUIRED_REGIME_FIELDS if f not in regime]
        if missing_regime:
            raise ValueError(
                f"Stan branch detail {section_name} missing required fields: "
                f"{missing_regime}"
            )
        regime_status = regime["regime_status"]
        if regime_status not in STAN_REGIME_STATUS_ALLOWED_VALUES:
            raise ValueError(
                f"Stan branch detail {section_name}.regime_status must be one of "
                f"{STAN_REGIME_STATUS_ALLOWED_VALUES}. Received: {regime_status!r}"
            )
        if regime_status == STAN_REGIME_STATUS_COMPLETED:
            for nullable_field in STAN_NULLABLE_REGIME_FIELDS_FOR_INCOMPLETE_REGIMES:
                if regime[nullable_field] is None:
                    raise ValueError(
                        f"Stan branch detail {section_name}.{nullable_field} must not "
                        f"be null when regime_status is COMPLETED."
                    )

    diag = payload["diagnostics_summary"]
    if not isinstance(diag, Mapping):
        raise ValueError("Stan branch detail diagnostics_summary must be a mapping.")
    missing_diag = [
        f for f in STAN_REQUIRED_DIAGNOSTICS_SUMMARY_FIELDS if f not in diag
    ]
    if missing_diag:
        raise ValueError(
            f"Stan branch detail diagnostics_summary missing required fields: "
            f"{missing_diag}"
        )

    parity = payload["parity_summary"]
    if not isinstance(parity, Mapping):
        raise ValueError("Stan branch detail parity_summary must be a mapping.")
    missing_parity = [
        f for f in STAN_REQUIRED_PARITY_SUMMARY_FIELDS if f not in parity
    ]
    if missing_parity:
        raise ValueError(
            f"Stan branch detail parity_summary missing required fields: {missing_parity}"
        )
    parity_status = parity["parity_status"]
    if parity_status not in STAN_PARITY_STATUS_ALLOWED_VALUES:
        raise ValueError(
            "Stan branch detail parity_summary.parity_status must be one of "
            f"{STAN_PARITY_STATUS_ALLOWED_VALUES}. Received: {parity_status!r}"
        )
