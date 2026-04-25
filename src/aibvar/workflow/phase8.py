"""Phase 8 robustness workflow helpers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd

from aibvar._config import (
    build_exchange_rate_provenance_from_config,
    load_run_metadata_exchange_rate_provenance,
    read_required,
)
from aibvar.metrics.erpt import (
    ERPT_ASSUMPTION_REFERENCE,
    build_erpt_summary_records,
    compute_regime_erpt,
    validate_report_horizons,
)
from aibvar.reporting.warnings import (
    build_denominator_warning_rows,
    build_effective_sample_warning_rows,
)
from aibvar.robustness import (
    BRANCH_STATUS_SKIPPED_DISABLED,
    BRENT_EXOGENOUS_VARX_BRANCH_ID,
    PHASE8_MATRIX_JSON_RELATIVE_PATH,
    PHASE8_MATRIX_MARKDOWN_RELATIVE_PATH,
    Phase8BranchComputationResult,
    build_phase8_branch_result,
    build_phase8_result_matrix,
    run_all_lag_robustness_branches,
    run_all_lags_nonlinear_branch,
    run_brent_exogenous_branch,
    run_exchange_rate_lags_nonlinear_branch,
    run_fevd_dominance_branch,
    run_ruonia_first_difference_branch,
    run_stan_bvar_robustness_branch,
    validate_phase8_materialized_matrix_contract,
)
from aibvar.structural import REQUIRED_VARIABLE_ORDER, SHOCK_ORDER
from aibvar.workflow.phase5 import SELECTION_STATUS_SELECTED
from aibvar.workflow.runtime_paths import RuntimePaths


EXPECTED_TRANSFORMED_PANEL_COLUMNS: list[str] = ["date", "pi", "i", "y", "ex"]
EXPECTED_EXOGENOUS_SERIES_COLUMNS: list[str] = ["date", "brent_exog"]


@dataclass(frozen=True)
class Phase8RobustnessResult:
    """Phase 8 output summary for workflow orchestration."""

    phase8_status: str
    failure_reason: str | None
    selected_transition_window: int
    artifact_paths: dict[str, Path]


def _load_json_file(path: Path) -> dict[str, Any]:
    parsed = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return parsed


def _load_transformed_panel(path: Path) -> pd.DataFrame:
    panel = pd.read_csv(path, parse_dates=["date"])
    if list(panel.columns) != EXPECTED_TRANSFORMED_PANEL_COLUMNS:
        raise ValueError(
            "Phase 8 requires transformed_panel.csv columns "
            f"{EXPECTED_TRANSFORMED_PANEL_COLUMNS}."
        )
    return panel


def _load_optional_exogenous_series(path: Path) -> tuple[pd.DataFrame | None, str | None]:
    if not path.exists():
        return (
            None,
            (
                "MISSING_EXOGENOUS_SERIES_ARTIFACT: Phase 8 Brent exogenous branch "
                "requires data/exogenous_series.csv."
            ),
        )

    try:
        exogenous_frame = pd.read_csv(path, parse_dates=["date"])
    except (ValueError, pd.errors.ParserError) as exc:
        return (
            None,
            "INVALID_EXOGENOUS_SERIES_ARTIFACT: "
            f"unable to parse data/exogenous_series.csv ({exc}).",
        )

    if list(exogenous_frame.columns) != EXPECTED_EXOGENOUS_SERIES_COLUMNS:
        return (
            exogenous_frame,
            "INVALID_EXOGENOUS_SERIES_ARTIFACT: expected columns "
            f"{EXPECTED_EXOGENOUS_SERIES_COLUMNS}.",
        )
    if not pd.api.types.is_datetime64_any_dtype(exogenous_frame["date"]):
        return (
            exogenous_frame,
            "INVALID_EXOGENOUS_SERIES_ARTIFACT: column 'date' must be datetime64-like.",
        )
    return exogenous_frame, None


def _load_selected_transition_window(models_dir: Path) -> int:
    selection_payload = _load_json_file(models_dir / "transition_window_selection.json")
    if selection_payload.get("selection_status") != SELECTION_STATUS_SELECTED:
        raise ValueError(
            "Phase 8 requires transition_window_selection.json with "
            f"selection_status={SELECTION_STATUS_SELECTED}."
        )
    selected_transition_window = selection_payload.get("selected_transition_window")
    if not isinstance(selected_transition_window, int):
        raise ValueError("Phase 8 requires an integer selected_transition_window.")
    return selected_transition_window


def _load_selected_post_break_irfs(
    *,
    irf_dir: Path,
    selected_transition_window: int,
) -> np.ndarray:
    selected_irf_path = irf_dir / "post_break_candidate_irfs" / f"d_{selected_transition_window}.npz"
    with np.load(selected_irf_path, allow_pickle=False) as payload:
        accepted_irfs = np.asarray(payload["accepted_irfs"], dtype=float)
        variable_names = tuple(str(value) for value in payload["variable_names"].tolist())
        shock_names = tuple(str(value) for value in payload["shock_names"].tolist())

    if accepted_irfs.ndim != 4:
        raise ValueError("Phase 8 requires accepted_irfs to be 4D.")
    if variable_names != REQUIRED_VARIABLE_ORDER:
        raise ValueError(
            "Phase 8 requires persisted variable order "
            f"{list(REQUIRED_VARIABLE_ORDER)}."
        )
    if shock_names != SHOCK_ORDER:
        raise ValueError(
            "Phase 8 requires persisted shock order "
            f"{list(SHOCK_ORDER)}."
        )
    return accepted_irfs


def _json_default(value: Any) -> Any:
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, (np.floating, np.integer, np.bool_)):
        return value.item()
    raise TypeError(f"Unsupported type for JSON serialization: {type(value)}")


def _write_branch_structural_surface_artifacts(
    *,
    branch_result: Phase8BranchComputationResult,
    run_dir: Path,
    run_id: str,
) -> dict[str, str]:
    surface_paths: dict[str, str] = {}
    branch_output_dir = run_dir / "reports" / "robustness" / str(
        branch_result.branch_result["branch_id"]
    )
    for surface_name, surface_result in branch_result.structural_surfaces.items():
        if int(surface_result.accepted_irfs.shape[0]) == 0:
            continue
        relative_path = (
            Path("reports")
            / "robustness"
            / str(branch_result.branch_result["branch_id"])
            / f"{surface_name}_structural_irfs.npz"
        )
        absolute_path = run_dir / relative_path
        absolute_path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            absolute_path,
            accepted_irfs=surface_result.accepted_irfs,
            horizons=np.arange(surface_result.accepted_irfs.shape[1], dtype=int),
            variable_names=np.asarray(surface_result.variable_names, dtype=str),
            shock_names=np.asarray(surface_result.shock_names, dtype=str),
            metadata_json=np.asarray(
                [
                    json.dumps(
                        {
                            **surface_result.metadata,
                            "run_id": run_id,
                        },
                        ensure_ascii=True,
                    )
                ]
            ),
        )
        surface_paths[surface_name] = relative_path.as_posix()
    return surface_paths


def _load_branch_structural_surface(npz_path: Path) -> tuple[np.ndarray, tuple[str, ...], tuple[str, ...]]:
    with np.load(npz_path, allow_pickle=False) as payload:
        accepted_irfs = np.asarray(payload["accepted_irfs"], dtype=float)
        variable_names = tuple(str(value) for value in payload["variable_names"].tolist())
        shock_names = tuple(str(value) for value in payload["shock_names"].tolist())
    if accepted_irfs.ndim != 4:
        raise ValueError(f"Phase 8 branch IRF payload must be 4D: {npz_path}")
    if variable_names != REQUIRED_VARIABLE_ORDER:
        raise ValueError(
            "Phase 8 branch IRF payload variable order must equal "
            f"{list(REQUIRED_VARIABLE_ORDER)}."
        )
    if shock_names != SHOCK_ORDER:
        raise ValueError(
            "Phase 8 branch IRF payload shock order must equal "
            f"{list(SHOCK_ORDER)}."
        )
    return accepted_irfs, variable_names, shock_names


def _write_brent_erpt_artifacts(
    *,
    config: Mapping[str, Any],
    run_dir: Path,
    run_id: str,
    pre_break_irf_relative_path: str,
    post_break_irf_relative_path: str,
) -> dict[str, str]:
    timestamp = datetime.now(tz=timezone.utc).isoformat()
    report_horizons = validate_report_horizons(read_required(config, "erpt.report_horizons"))
    cumulative_denominator_floor_pp = float(
        read_required(config, "erpt.cumulative_denominator_floor_pp")
    )
    run_metadata_path = run_dir / "run_metadata.json"
    exchange_rate_provenance = (
        load_run_metadata_exchange_rate_provenance(run_metadata_path)
        if run_metadata_path.exists()
        else build_exchange_rate_provenance_from_config(config)
    )
    erpt_dir = run_dir / "reports" / "robustness" / BRENT_EXOGENOUS_VARX_BRANCH_ID / "erpt"
    erpt_dir.mkdir(parents=True, exist_ok=True)

    regime_specs = {
        "pre_break": run_dir / pre_break_irf_relative_path,
        "post_break_selected": run_dir / post_break_irf_relative_path,
    }
    summary_records: list[dict[str, Any]] = []
    warning_records: list[dict[str, Any]] = []
    per_regime_results: dict[str, dict[str, np.ndarray]] = {}
    regime_statuses: list[dict[str, Any]] = []

    for regime_name, irf_path in regime_specs.items():
        accepted_irfs, variable_names, shock_names = _load_branch_structural_surface(irf_path)
        computation = compute_regime_erpt(
            accepted_irfs=accepted_irfs,
            report_horizons=report_horizons,
            cumulative_denominator_floor_pp=cumulative_denominator_floor_pp,
            variable_names=variable_names,
            shock_names=shock_names,
        )
        summary_records.extend(
            build_erpt_summary_records(
                regime=regime_name,
                exchange_rate_variant=exchange_rate_provenance["exchange_rate_variant"],
                computation=computation,
            )
        )
        warning_records.extend(
            build_denominator_warning_rows(
                regime=regime_name,
                report_horizons=report_horizons,
                absolute_cumulative_ex=computation.absolute_cumulative_ex,
                cumulative_validity_mask=computation.cumulative_validity_mask,
                cumulative_thresholds=computation.cumulative_thresholds,
                timestamp=timestamp,
            )
        )
        warning_records.extend(
            build_effective_sample_warning_rows(
                regime=regime_name,
                report_horizons=report_horizons,
                absolute_cumulative_ex=computation.absolute_cumulative_ex,
                cumulative_validity_mask=computation.cumulative_validity_mask,
                cumulative_thresholds=computation.cumulative_thresholds,
                timestamp=timestamp,
            )
        )
        regime_statuses.append(
            {
                "regime": regime_name,
                "artifact_path": irf_path.relative_to(run_dir).as_posix(),
                "accepted_draw_count": int(accepted_irfs.shape[0]),
                "warning_count": sum(
                    1 for warning in warning_records if warning["regime"] == regime_name
                ),
            }
        )
        per_regime_results[regime_name] = {
            "merpt_draws": computation.merpt_draws,
            "cumulative_erpt_draws": computation.cumulative_erpt_draws,
            "cumulative_validity_mask": computation.cumulative_validity_mask,
            "cumulative_thresholds": computation.cumulative_thresholds,
        }

    results_payload = {
        **exchange_rate_provenance,
        "phase": "phase8_robustness_suite",
        "run_id": run_id,
        "branch_id": BRENT_EXOGENOUS_VARX_BRANCH_ID,
        "report_horizons": list(report_horizons),
        "erpt_assumption_reference": {"path": ERPT_ASSUMPTION_REFERENCE},
        "regime_statuses": regime_statuses,
        "summary_records": summary_records,
        "warnings": warning_records,
    }
    results_json_path = erpt_dir / "brent_erpt_results.json"
    summary_csv_path = erpt_dir / "brent_erpt_summary_table.csv"
    warning_csv_path = erpt_dir / "brent_erpt_warning_log.csv"
    draws_npz_path = erpt_dir / "brent_erpt_draws.npz"
    results_json_path.write_text(
        json.dumps(results_payload, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    pd.DataFrame(summary_records).to_csv(summary_csv_path, index=False)
    pd.DataFrame(
        warning_records,
        columns=[
            "warning_code",
            "regime",
            "horizon",
            "affected_draws",
            "total_draws",
            "affected_share",
            "threshold_value",
            "valid_draws",
            "valid_draws_share",
            "abs_cum_ex_summary",
            "timestamp",
        ],
    ).to_csv(warning_csv_path, index=False)
    np.savez_compressed(
        draws_npz_path,
        report_horizons=np.asarray(report_horizons, dtype=int),
        merpt_pre_break=per_regime_results["pre_break"]["merpt_draws"],
        merpt_post_break_selected=per_regime_results["post_break_selected"]["merpt_draws"],
        cumulative_erpt_pre_break=per_regime_results["pre_break"]["cumulative_erpt_draws"],
        cumulative_erpt_post_break_selected=per_regime_results["post_break_selected"][
            "cumulative_erpt_draws"
        ],
        cumulative_validity_mask_pre_break=per_regime_results["pre_break"][
            "cumulative_validity_mask"
        ],
        cumulative_validity_mask_post_break_selected=per_regime_results[
            "post_break_selected"
        ]["cumulative_validity_mask"],
        cumulative_thresholds_pre_break=per_regime_results["pre_break"][
            "cumulative_thresholds"
        ],
        cumulative_thresholds_post_break_selected=per_regime_results[
            "post_break_selected"
        ]["cumulative_thresholds"],
        metadata_json=np.asarray(
            [
                json.dumps(
                    {
                        **exchange_rate_provenance,
                        "phase": "phase8_robustness_suite",
                        "run_id": run_id,
                        "branch_id": BRENT_EXOGENOUS_VARX_BRANCH_ID,
                        "erpt_assumption_reference": ERPT_ASSUMPTION_REFERENCE,
                    },
                    ensure_ascii=True,
                )
            ]
        ),
    )
    return {
        "results_json": results_json_path.relative_to(run_dir).as_posix(),
        "summary_csv": summary_csv_path.relative_to(run_dir).as_posix(),
        "warning_csv": warning_csv_path.relative_to(run_dir).as_posix(),
        "draws_npz": draws_npz_path.relative_to(run_dir).as_posix(),
    }


def _materialize_branch_detail(
    *,
    config: Mapping[str, Any],
    branch_result: Phase8BranchComputationResult,
    reports_dir: Path,
    run_dir: Path,
    run_id: str,
) -> dict[str, Any]:
    branch_id = str(branch_result.branch_result["branch_id"])
    if str(branch_result.branch_result["status"]) == BRANCH_STATUS_SKIPPED_DISABLED:
        return build_phase8_branch_result(
            branch_id=branch_id,
            status=str(branch_result.branch_result["status"]),
            failure_reason=None,
            selected_transition_window=int(
                branch_result.branch_result["selected_transition_window"]
            ),
            artifact_path=None,
            diagnostic_summary=dict(branch_result.branch_result["diagnostic_summary"]),
        )

    detail_relative_path = Path("reports") / "robustness" / f"{branch_id}.json"
    materialized_branch_row = build_phase8_branch_result(
        branch_id=branch_id,
        status=str(branch_result.branch_result["status"]),
        failure_reason=(
            None
            if branch_result.branch_result["failure_reason"] is None
            else str(branch_result.branch_result["failure_reason"])
        ),
        selected_transition_window=int(branch_result.branch_result["selected_transition_window"]),
        artifact_path=detail_relative_path.as_posix(),
        diagnostic_summary=dict(branch_result.branch_result["diagnostic_summary"]),
    )
    detail_payload = dict(branch_result.detail_payload)
    artifact_paths: dict[str, Any] = {"detail_json": detail_relative_path.as_posix()}
    structural_surface_paths = _write_branch_structural_surface_artifacts(
        branch_result=branch_result,
        run_dir=run_dir,
        run_id=run_id,
    )
    if structural_surface_paths:
        artifact_paths["structural_surfaces"] = structural_surface_paths
    if (
        branch_id == BRENT_EXOGENOUS_VARX_BRANCH_ID
        and "pre_break" in structural_surface_paths
        and "post_break_selected" in structural_surface_paths
    ):
        artifact_paths["brent_erpt"] = _write_brent_erpt_artifacts(
            config=config,
            run_dir=run_dir,
            run_id=run_id,
            pre_break_irf_relative_path=structural_surface_paths["pre_break"],
            post_break_irf_relative_path=structural_surface_paths["post_break_selected"],
        )
    detail_payload["artifact_paths"] = artifact_paths
    detail_payload["branch_result"] = materialized_branch_row
    detail_path = run_dir / detail_relative_path
    detail_path.parent.mkdir(parents=True, exist_ok=True)
    detail_path.write_text(
        json.dumps(detail_payload, indent=2, ensure_ascii=True, default=_json_default),
        encoding="utf-8",
    )
    return materialized_branch_row


def _render_phase8_matrix_markdown(matrix_payload: Mapping[str, Any]) -> str:
    summary_lines = [
        "# Phase 8 Robustness Matrix",
        "",
        "This summary is rendered from the authoritative machine-readable Phase 8 matrix.",
        "",
        "## Run Surface",
        f"- Phase: `{matrix_payload['phase']}`",
        f"- Run id: `{matrix_payload['run_id']}`",
        f"- Phase 8 status: `{matrix_payload['phase8_status']}`",
        f"- Selected transition window: `{matrix_payload['selected_transition_window']}`",
        "",
        "## Branch Results",
        "| branch_id | status | failure_reason | artifact_path |",
        "|---|---|---|---|",
    ]
    for branch_result in matrix_payload["branch_results"]:
        summary_lines.append(
            "| {branch_id} | {status} | {failure_reason} | {artifact_path} |".format(
                branch_id=branch_result["branch_id"],
                status=branch_result["status"],
                failure_reason=branch_result["failure_reason"] or "",
                artifact_path=branch_result["artifact_path"] or "NA",
            )
        )
    summary_lines.extend(["", "## Failure Summary"])
    if matrix_payload["failure_reason"] is None:
        summary_lines.append("- No required branch failures were recorded.")
    else:
        summary_lines.append(f"- Failure reason: {matrix_payload['failure_reason']}")
        summary_lines.append(
            "- Required branch failures: "
            + ", ".join(str(value) for value in matrix_payload["required_branch_failures"])
        )
    return "\n".join(summary_lines) + "\n"


def write_phase8_artifacts(
    *,
    config: Mapping[str, Any],
    paths: RuntimePaths,
    run_id: str,
) -> Phase8RobustnessResult:
    """Materialize Phase 8 robustness outputs from persisted Phase 2, 4, and 5 artifacts."""
    reports_dir = paths.run_artifact_dirs["reports"]
    reports_dir.mkdir(parents=True, exist_ok=True)
    selected_transition_window = _load_selected_transition_window(
        paths.run_artifact_dirs["models"]
    )
    transformed_panel = _load_transformed_panel(
        paths.run_artifact_dirs["data"] / "transformed_panel.csv"
    )
    brent_exogenous_frame, brent_exogenous_load_failure_reason = _load_optional_exogenous_series(
        paths.run_artifact_dirs["data"] / "exogenous_series.csv"
    )
    selected_post_break_irfs = _load_selected_post_break_irfs(
        irf_dir=paths.run_artifact_dirs["irf"],
        selected_transition_window=selected_transition_window,
    )
    posterior_draws = int(read_required(config, "model.posterior_draws"))

    branch_results: list[Phase8BranchComputationResult] = []
    branch_results.extend(
        run_all_lag_robustness_branches(
            final_panel=transformed_panel,
            config=config,
            selected_transition_window=selected_transition_window,
            num_draws=posterior_draws,
        )
    )
    branch_results.append(
        run_fevd_dominance_branch(
            accepted_irfs=selected_post_break_irfs,
            selected_transition_window=selected_transition_window,
            enabled=bool(config["robustness"]["fevd"]["enabled"]),
            horizon=int(config["robustness"]["fevd"]["horizon"]),
            threshold=float(config["robustness"]["fevd"]["threshold"]),
        )
    )
    branch_results.append(
        run_ruonia_first_difference_branch(
            final_panel=transformed_panel,
            config=config,
            selected_transition_window=selected_transition_window,
            num_draws=posterior_draws,
        )
    )
    branch_results.append(
        run_exchange_rate_lags_nonlinear_branch(
            final_panel=transformed_panel,
            config=config,
            selected_transition_window=selected_transition_window,
            num_draws=posterior_draws,
        )
    )
    branch_results.append(
        run_all_lags_nonlinear_branch(
            final_panel=transformed_panel,
            config=config,
            selected_transition_window=selected_transition_window,
            num_draws=posterior_draws,
        )
    )
    branch_results.append(
        run_brent_exogenous_branch(
            final_panel=transformed_panel,
            exogenous_frame=brent_exogenous_frame,
            config=config,
            selected_transition_window=selected_transition_window,
            num_draws=posterior_draws,
            exogenous_load_failure_reason=brent_exogenous_load_failure_reason,
        )
    )
    branch_results.append(
        run_stan_bvar_robustness_branch(
            final_panel=transformed_panel,
            config=config,
            selected_transition_window=selected_transition_window,
            work_dir=reports_dir / "robustness" / "stan_backend",
        )
    )

    materialized_branch_rows = [
        _materialize_branch_detail(
            config=config,
            branch_result=branch_result,
            reports_dir=reports_dir,
            run_dir=paths.run_dir,
            run_id=run_id,
        )
        for branch_result in branch_results
    ]
    matrix_payload = build_phase8_result_matrix(
        run_id=run_id,
        selected_transition_window=selected_transition_window,
        branch_results=materialized_branch_rows,
    )
    normalized_matrix_payload = validate_phase8_materialized_matrix_contract(matrix_payload)

    matrix_json_path = paths.run_dir / Path(PHASE8_MATRIX_JSON_RELATIVE_PATH)
    matrix_markdown_path = paths.run_dir / Path(PHASE8_MATRIX_MARKDOWN_RELATIVE_PATH)
    matrix_json_path.parent.mkdir(parents=True, exist_ok=True)
    matrix_json_path.write_text(
        json.dumps(normalized_matrix_payload, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    matrix_markdown_path.write_text(
        _render_phase8_matrix_markdown(normalized_matrix_payload),
        encoding="utf-8",
    )

    return Phase8RobustnessResult(
        phase8_status=str(normalized_matrix_payload["phase8_status"]),
        failure_reason=(
            None
            if normalized_matrix_payload["failure_reason"] is None
            else str(normalized_matrix_payload["failure_reason"])
        ),
        selected_transition_window=selected_transition_window,
        artifact_paths={
            "robustness_matrix_json": matrix_json_path,
            "robustness_matrix_md": matrix_markdown_path,
        },
    )
