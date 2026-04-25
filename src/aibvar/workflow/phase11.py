"""Phase 11 notebook runner orchestration helpers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from aibvar._config import (
    CANONICAL_EXCHANGE_RATE_PROVENANCE_KEYS,
    build_exchange_rate_provenance_from_config,
    load_run_metadata_exchange_rate_provenance,
)
from aibvar.workflow.phase10 import (
    PHASE10_STATUS_COMPLETED,
    PHASE10_STATUS_COMPLETED_BASELINE_ONLY,
    PHASE10_STATUS_FAILED_REQUIRED_INPUTS,
)
from aibvar.workflow.run_full_pipeline import (
    ensure_baseline_reporting_artifacts,
    load_workflow_config,
)
from aibvar.workflow.runtime_paths import (
    RuntimePaths,
    resolve_project_root,
    resolve_runtime_paths,
)


PHASE11_PHASE_NAME = "phase11_notebook_runner"
PHASE11_STATUS_COMPLETED = "COMPLETED"
PHASE11_STATUS_COMPLETED_BASELINE_ONLY = "COMPLETED_BASELINE_ONLY"
PHASE11_STATUS_FAILED_NOTEBOOK_EXECUTION = "FAILED_NOTEBOOK_EXECUTION"
PHASE11_STATUS_FAILED_REQUIRED_REPORTING_INPUTS = "FAILED_REQUIRED_REPORTING_INPUTS"
PHASE11_SUCCESS_STATUSES: tuple[str, ...] = (
    PHASE11_STATUS_COMPLETED,
    PHASE11_STATUS_COMPLETED_BASELINE_ONLY,
)
PHASE11_ALLOWED_STATUSES: tuple[str, ...] = (
    PHASE11_STATUS_COMPLETED,
    PHASE11_STATUS_COMPLETED_BASELINE_ONLY,
    PHASE11_STATUS_FAILED_NOTEBOOK_EXECUTION,
    PHASE11_STATUS_FAILED_REQUIRED_REPORTING_INPUTS,
)
PHASE10_SUCCESS_STATUSES: tuple[str, ...] = (
    PHASE10_STATUS_COMPLETED,
    PHASE10_STATUS_COMPLETED_BASELINE_ONLY,
)
REQUIRED_PHASE10_OUTPUT_ARTIFACT_KEYS: tuple[str, ...] = (
    "final_reporting_results",
    "final_report",
    "final_appendix",
    "erpt_table",
    "persistence_table",
    "extension_table",
    "extension_summary_table",
    "robustness_table",
    "irf_diagnostics_table",
    "irf_profiles",
    "irf_supply_profiles",
    "irf_monetary_profiles",
    "irf_demand_profiles",
    "irf_fx_profiles",
    "erpt_horizon_profiles",
    "persistence_comparison",
    "extension_comparison",
)
OPTIONAL_PHASE10_OUTPUT_ARTIFACT_KEYS: tuple[str, ...] = (
    "brent_erpt_table",
    "brent_irf_supply_profiles",
    "brent_irf_monetary_profiles",
    "brent_irf_demand_profiles",
    "brent_irf_fx_profiles",
    "brent_erpt_horizon_profiles",
)
REQUIRED_PHASE11_NOTEBOOK_ARTIFACT_KEYS: tuple[str, ...] = (
    "phase11_notebook_results",
    "executed_notebook",
    "execution_log",
)
REQUIRED_PHASE11_MANIFEST_KEYS: tuple[str, ...] = (
    "phase",
    "run_id",
    "phase11_status",
    "helper_phase11_status",
    "failure_reason",
    "notebook_source_path",
    "notebook_execution_mode",
    "execute_upstream",
    "config_path",
    "run_directory",
    "upstream_reporting_status",
    "baseline_only_mode",
    "notebook_artifacts",
    "surfaced_artifacts",
    "table_artifacts",
    "figure_artifacts",
    "extension_input_caveats",
    "exchange_rate_variant",
    "exchange_rate_source_column",
    "exchange_rate_formula",
    "exchange_rate_positive_direction",
    "notebook_execution",
)
OPTIONAL_PHASE11_POSTHOC_ARTIFACT_KEYS: tuple[str, ...] = (
    "fevd_results",
    "fevd_summary_table",
    "fevd_draws",
    "fevd_figure_h3",
    "fevd_figure_h6",
    "fevd_figure_h12",
)


@dataclass(frozen=True)
class Phase11NotebookSessionResult:
    """Structured Phase 11 session result for notebook and runner use."""

    phase11_status: str
    failure_reason: str | None
    run_id: str
    execute_upstream: bool
    config_path: Path
    project_root: Path
    run_dir: Path
    phase10_status: str | None
    baseline_only_mode: bool
    report_artifact_paths: dict[str, str]
    report_table_paths: dict[str, str]
    report_figure_paths: dict[str, str]
    extension_input_caveats: list[str]
    exchange_rate_variant: str
    exchange_rate_source_column: str
    exchange_rate_formula: str
    exchange_rate_positive_direction: str

    def is_success(self) -> bool:
        """Return whether the Phase 11 session reached a successful reporting surface."""
        return self.phase11_status in PHASE11_SUCCESS_STATUSES


def _default_phase10_output_paths() -> dict[str, str]:
    return {
        "final_reporting_results": "reports/final_reporting_results.json",
        "final_report": "reports/final_report.md",
        "final_appendix": "reports/final_appendix.md",
        "erpt_table": "reports/tables/erpt_table.csv",
        "persistence_table": "reports/tables/persistence_table.csv",
        "extension_table": "reports/tables/extension_table.csv",
        "extension_summary_table": "reports/tables/extension_summary_table.csv",
        "robustness_table": "reports/tables/robustness_table.csv",
        "irf_diagnostics_table": "reports/tables/irf_diagnostics_table.csv",
        "irf_profiles": "reports/figures/irf_profiles.png",
        "irf_supply_profiles": "reports/figures/irf_supply_profiles.png",
        "irf_monetary_profiles": "reports/figures/irf_monetary_profiles.png",
        "irf_demand_profiles": "reports/figures/irf_demand_profiles.png",
        "irf_fx_profiles": "reports/figures/irf_fx_profiles.png",
        "erpt_horizon_profiles": "reports/figures/erpt_horizon_profiles.png",
        "persistence_comparison": "reports/figures/persistence_comparison.png",
        "extension_comparison": "reports/figures/extension_comparison.png",
    }


def _load_json_file(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return payload


def _project_relative_path(project_root: Path, target_path: Path) -> str:
    try:
        return target_path.resolve().relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return target_path.resolve().as_posix()


def _run_relative_path(run_dir: Path, target_path: Path) -> str:
    return target_path.resolve().relative_to(run_dir.resolve()).as_posix()


def _normalize_run_relative_artifact_path(*, run_dir: Path, artifact_path: str) -> tuple[str, Path]:
    normalized_relative_path = Path(str(artifact_path).replace("\\", "/")).as_posix()
    absolute_path = (run_dir / normalized_relative_path).resolve()
    return normalized_relative_path, absolute_path


def _fallback_paths(*, config_path: Path, run_id: str) -> tuple[Path, Path]:
    try:
        project_root = resolve_project_root()
    except Exception:
        project_root = Path.cwd().resolve()
    return project_root, (project_root / "artifacts" / "runs" / run_id.strip())


def _resolve_exchange_rate_provenance(
    *,
    config: Mapping[str, Any] | None,
    config_path: Path,
    run_dir: Path | None,
) -> dict[str, str]:
    """Resolve FX provenance from canonical run metadata when available, else from config."""
    if run_dir is not None:
        run_metadata_path = run_dir / "run_metadata.json"
        if run_metadata_path.exists():
            return load_run_metadata_exchange_rate_provenance(run_metadata_path)
    if config is None:
        config = load_workflow_config(config_path)
    return build_exchange_rate_provenance_from_config(config)


def _build_failure_result(
    *,
    config_path: Path,
    run_id: str,
    execute_upstream: bool,
    failure_reason: str,
    phase10_status: str | None = None,
    project_root: Path | None = None,
    run_dir: Path | None = None,
) -> Phase11NotebookSessionResult:
    resolved_project_root, resolved_run_dir = (
        _fallback_paths(config_path=config_path, run_id=run_id)
        if project_root is None or run_dir is None
        else (project_root, run_dir)
    )
    default_report_artifact_paths = _default_phase10_output_paths()
    exchange_rate_provenance = _resolve_exchange_rate_provenance(
        config=None,
        config_path=config_path,
        run_dir=resolved_run_dir,
    )
    return Phase11NotebookSessionResult(
        phase11_status=PHASE11_STATUS_FAILED_REQUIRED_REPORTING_INPUTS,
        failure_reason=failure_reason,
        run_id=run_id,
        execute_upstream=execute_upstream,
        config_path=config_path.resolve(),
        project_root=resolved_project_root.resolve(),
        run_dir=resolved_run_dir.resolve(),
        phase10_status=phase10_status,
        baseline_only_mode=False,
        report_artifact_paths=default_report_artifact_paths,
        report_table_paths={
            key: default_report_artifact_paths[key]
            for key in (
                "erpt_table",
                "persistence_table",
                "extension_table",
                "extension_summary_table",
                "robustness_table",
                "irf_diagnostics_table",
            )
        },
        report_figure_paths={
            key: default_report_artifact_paths[key]
            for key in (
                "irf_profiles",
                "irf_supply_profiles",
                "irf_monetary_profiles",
                "irf_demand_profiles",
                "irf_fx_profiles",
                "erpt_horizon_profiles",
                "persistence_comparison",
                "extension_comparison",
            )
        },
        extension_input_caveats=[],
        exchange_rate_variant=exchange_rate_provenance["exchange_rate_variant"],
        exchange_rate_source_column=exchange_rate_provenance["exchange_rate_source_column"],
        exchange_rate_formula=exchange_rate_provenance["exchange_rate_formula"],
        exchange_rate_positive_direction=exchange_rate_provenance[
            "exchange_rate_positive_direction"
        ],
    )


def resolve_phase11_runtime(
    *, config_path: str | Path, run_id: str
) -> tuple[dict[str, Any], RuntimePaths]:
    """Load config and resolve runtime paths for Phase 11."""
    resolved_config_path = Path(config_path).resolve()
    config = load_workflow_config(resolved_config_path)
    return config, resolve_runtime_paths(config=config, run_id=run_id)


def _validate_phase10_reporting_surface(*, paths: RuntimePaths) -> tuple[dict[str, Any], dict[str, str]]:
    reports_dir = paths.run_artifact_dirs["reports"]
    manifest_path = reports_dir / "final_reporting_results.json"
    if not manifest_path.exists():
        raise FileNotFoundError(
            "Phase 11 requires Phase 10 reporting manifest: reports/final_reporting_results.json"
        )

    manifest_payload = _load_json_file(manifest_path)
    phase10_status = manifest_payload.get("phase10_status")
    if phase10_status not in PHASE10_SUCCESS_STATUSES:
        raise ValueError(
            "Phase 11 requires Phase 10 status COMPLETED or COMPLETED_BASELINE_ONLY. "
            f"Received: {phase10_status!r}"
        )

    output_artifacts = manifest_payload.get("output_artifacts")
    if not isinstance(output_artifacts, Mapping):
        raise ValueError(
            "Phase 11 requires final_reporting_results.json output_artifacts to be an object."
        )

    normalized_paths: dict[str, str] = {}
    for artifact_key in REQUIRED_PHASE10_OUTPUT_ARTIFACT_KEYS:
        raw_relative_path = output_artifacts.get(artifact_key)
        if not isinstance(raw_relative_path, str) or not raw_relative_path.strip():
            raise ValueError(
                "Phase 11 requires Phase 10 output_artifacts keys "
                f"{list(REQUIRED_PHASE10_OUTPUT_ARTIFACT_KEYS)}."
            )
        normalized_relative_path, absolute_path = _normalize_run_relative_artifact_path(
            run_dir=paths.run_dir,
            artifact_path=raw_relative_path,
        )
        if not absolute_path.exists():
            raise FileNotFoundError(
                "Phase 11 requires persisted Phase 10 artifact: "
                f"{normalized_relative_path}"
            )
        normalized_paths[artifact_key] = normalized_relative_path
    for artifact_key in OPTIONAL_PHASE10_OUTPUT_ARTIFACT_KEYS:
        raw_relative_path = output_artifacts.get(artifact_key)
        if not isinstance(raw_relative_path, str) or not raw_relative_path.strip():
            continue
        normalized_relative_path, absolute_path = _normalize_run_relative_artifact_path(
            run_dir=paths.run_dir,
            artifact_path=raw_relative_path,
        )
        if not absolute_path.exists():
            raise FileNotFoundError(
                "Phase 11 requires persisted optional Phase 10 artifact when declared: "
                f"{normalized_relative_path}"
            )
        normalized_paths[artifact_key] = normalized_relative_path
    return manifest_payload, normalized_paths


def run_phase11_notebook_session(
    *,
    config_path: str | Path,
    run_id: str,
    execute_upstream: bool,
) -> Phase11NotebookSessionResult:
    """Run or reuse the baseline reporting chain for notebook display."""
    resolved_config_path = Path(config_path).resolve()
    runtime_paths: RuntimePaths | None = None
    try:
        config, runtime_paths = resolve_phase11_runtime(
            config_path=resolved_config_path,
            run_id=run_id,
        )
        if execute_upstream:
            phase10_result = ensure_baseline_reporting_artifacts(
                config=config,
                runtime_paths=runtime_paths,
                run_id=run_id,
            )
            if phase10_result.phase10_status == PHASE10_STATUS_FAILED_REQUIRED_INPUTS:
                return _build_failure_result(
                    config_path=resolved_config_path,
                    run_id=run_id,
                    execute_upstream=execute_upstream,
                    failure_reason=phase10_result.failure_reason
                    or "Phase 10 failed required input validation.",
                    phase10_status=phase10_result.phase10_status,
                    project_root=runtime_paths.project_root,
                    run_dir=runtime_paths.run_dir,
                )

        phase10_manifest, normalized_paths = _validate_phase10_reporting_surface(
            paths=runtime_paths
        )
        exchange_rate_provenance = _resolve_exchange_rate_provenance(
            config=config,
            config_path=resolved_config_path,
            run_dir=runtime_paths.run_dir,
        )
        phase10_status = str(phase10_manifest["phase10_status"])
        baseline_only_mode = phase10_status == PHASE10_STATUS_COMPLETED_BASELINE_ONLY
        report_table_paths = {
            key: normalized_paths[key]
            for key in (
                "erpt_table",
                "persistence_table",
                "extension_table",
                "extension_summary_table",
                "robustness_table",
                "irf_diagnostics_table",
            )
        }
        report_figure_paths = {
            key: normalized_paths[key]
            for key in (
                "irf_profiles",
                "irf_supply_profiles",
                "irf_monetary_profiles",
                "irf_demand_profiles",
                "irf_fx_profiles",
                "erpt_horizon_profiles",
                "persistence_comparison",
                "extension_comparison",
            )
        }
        for optional_key in OPTIONAL_PHASE10_OUTPUT_ARTIFACT_KEYS:
            if optional_key in normalized_paths:
                if optional_key.endswith("_table"):
                    report_table_paths[optional_key] = normalized_paths[optional_key]
                else:
                    report_figure_paths[optional_key] = normalized_paths[optional_key]
        return Phase11NotebookSessionResult(
            phase11_status=(
                PHASE11_STATUS_COMPLETED_BASELINE_ONLY
                if baseline_only_mode
                else PHASE11_STATUS_COMPLETED
            ),
            failure_reason=None,
            run_id=run_id,
            execute_upstream=execute_upstream,
            config_path=resolved_config_path,
            project_root=runtime_paths.project_root,
            run_dir=runtime_paths.run_dir,
            phase10_status=phase10_status,
            baseline_only_mode=baseline_only_mode,
            report_artifact_paths=normalized_paths,
            report_table_paths=report_table_paths,
            report_figure_paths=report_figure_paths,
            extension_input_caveats=list(phase10_manifest.get("extension_input_caveats", [])),
            exchange_rate_variant=exchange_rate_provenance["exchange_rate_variant"],
            exchange_rate_source_column=exchange_rate_provenance["exchange_rate_source_column"],
            exchange_rate_formula=exchange_rate_provenance["exchange_rate_formula"],
            exchange_rate_positive_direction=exchange_rate_provenance[
                "exchange_rate_positive_direction"
            ],
        )
    except Exception as exc:
        return _build_failure_result(
            config_path=resolved_config_path,
            run_id=run_id,
            execute_upstream=execute_upstream,
            failure_reason=f"{type(exc).__name__}: {exc}",
            project_root=(
                None if runtime_paths is None else runtime_paths.project_root
            ),
            run_dir=None if runtime_paths is None else runtime_paths.run_dir,
        )


def build_phase11_manifest(
    *,
    session_result: Phase11NotebookSessionResult | None,
    notebook_source_path: Path,
    config_path: Path,
    run_id: str,
    execute_upstream: bool,
    run_dir: Path,
    phase11_manifest_path: Path,
    executed_notebook_path: Path,
    execution_log_path: Path,
    notebook_execution_succeeded: bool,
    notebook_execution_error_type: str | None,
    notebook_execution_error_message: str | None,
    posthoc_artifacts: Mapping[str, str] | None = None,
    posthoc_caveats: list[str] | None = None,
) -> dict[str, Any]:
    """Build the authoritative persisted Phase 11 notebook manifest payload."""
    project_root = (
        session_result.project_root if session_result is not None else resolve_project_root()
    )
    helper_phase11_status = None if session_result is None else session_result.phase11_status
    if (
        session_result is not None
        and session_result.phase11_status == PHASE11_STATUS_FAILED_REQUIRED_REPORTING_INPUTS
    ):
        phase11_status = PHASE11_STATUS_FAILED_REQUIRED_REPORTING_INPUTS
        failure_reason = session_result.failure_reason
    elif not notebook_execution_succeeded:
        phase11_status = PHASE11_STATUS_FAILED_NOTEBOOK_EXECUTION
        failure_reason = notebook_execution_error_message
    elif session_result is None:
        phase11_status = PHASE11_STATUS_FAILED_NOTEBOOK_EXECUTION
        failure_reason = "Notebook execution completed but no Phase 11 session result was available."
    else:
        phase11_status = session_result.phase11_status
        failure_reason = session_result.failure_reason

    surfaced_artifacts = {} if session_result is None else dict(session_result.report_artifact_paths)
    table_artifacts = {} if session_result is None else dict(session_result.report_table_paths)
    figure_artifacts = {} if session_result is None else dict(session_result.report_figure_paths)
    extension_input_caveats = (
        [] if session_result is None else list(session_result.extension_input_caveats)
    )

    notebook_artifacts = {
        "phase11_notebook_results": _run_relative_path(run_dir, phase11_manifest_path),
        "executed_notebook": _run_relative_path(run_dir, executed_notebook_path),
        "execution_log": _run_relative_path(run_dir, execution_log_path),
    }
    exchange_rate_provenance = (
        {
            "exchange_rate_variant": session_result.exchange_rate_variant,
            "exchange_rate_source_column": session_result.exchange_rate_source_column,
            "exchange_rate_formula": session_result.exchange_rate_formula,
            "exchange_rate_positive_direction": session_result.exchange_rate_positive_direction,
        }
        if session_result is not None
        else _resolve_exchange_rate_provenance(
            config=None,
            config_path=config_path,
            run_dir=run_dir,
        )
    )
    manifest_payload = {
        "phase": PHASE11_PHASE_NAME,
        "run_id": run_id,
        "phase11_status": phase11_status,
        "helper_phase11_status": helper_phase11_status,
        "failure_reason": failure_reason,
        "notebook_source_path": _project_relative_path(project_root, notebook_source_path),
        "notebook_execution_mode": (
            "execute_upstream" if execute_upstream else "reuse_existing_run"
        ),
        "execute_upstream": bool(execute_upstream),
        "config_path": _project_relative_path(project_root, config_path),
        "run_directory": _project_relative_path(project_root, run_dir),
        "upstream_reporting_status": None if session_result is None else session_result.phase10_status,
        "baseline_only_mode": False if session_result is None else session_result.baseline_only_mode,
        "notebook_artifacts": notebook_artifacts,
        "surfaced_artifacts": surfaced_artifacts,
        "table_artifacts": table_artifacts,
        "figure_artifacts": figure_artifacts,
        "extension_input_caveats": extension_input_caveats,
        **exchange_rate_provenance,
        "notebook_execution": {
            "succeeded": bool(notebook_execution_succeeded),
            "error_type": notebook_execution_error_type,
            "error_message": notebook_execution_error_message,
        },
    }
    if posthoc_artifacts:
        manifest_payload["posthoc_artifacts"] = dict(posthoc_artifacts)
    if posthoc_caveats:
        manifest_payload["posthoc_caveats"] = list(posthoc_caveats)
    return manifest_payload


def validate_phase11_manifest(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate the stable Phase 11 manifest contract."""
    missing_keys = [key for key in REQUIRED_PHASE11_MANIFEST_KEYS if key not in payload]
    if missing_keys:
        raise ValueError(f"Phase 11 manifest is missing required keys: {missing_keys}")
    normalized_payload = dict(payload)
    if normalized_payload["phase"] != PHASE11_PHASE_NAME:
        raise ValueError(
            "Phase 11 manifest must declare phase "
            f"{PHASE11_PHASE_NAME!r}."
        )
    if normalized_payload["phase11_status"] not in PHASE11_ALLOWED_STATUSES:
        raise ValueError(
            "Phase 11 manifest has unsupported phase11_status "
            f"{normalized_payload['phase11_status']!r}."
        )
    for key in CANONICAL_EXCHANGE_RATE_PROVENANCE_KEYS:
        if (
            not isinstance(normalized_payload[key], str)
            or not normalized_payload[key].strip()
        ):
            raise ValueError(
                f"Phase 11 manifest key {key!r} must be a non-empty string."
            )
    for artifact_group_key, required_keys in (
        ("notebook_artifacts", REQUIRED_PHASE11_NOTEBOOK_ARTIFACT_KEYS),
        ("surfaced_artifacts", REQUIRED_PHASE10_OUTPUT_ARTIFACT_KEYS),
    ):
        artifact_group = normalized_payload[artifact_group_key]
        if not isinstance(artifact_group, Mapping):
            raise ValueError(
                f"Phase 11 manifest key {artifact_group_key!r} must be an object."
            )
        missing_artifact_keys = [key for key in required_keys if key not in artifact_group]
        if missing_artifact_keys:
            raise ValueError(
                "Phase 11 manifest is missing artifact keys "
                f"{missing_artifact_keys} under {artifact_group_key!r}."
            )
        if artifact_group_key == "surfaced_artifacts":
            optional_missing_paths = [
                key
                for key in OPTIONAL_PHASE10_OUTPUT_ARTIFACT_KEYS
                if key in artifact_group
                and (
                    not isinstance(artifact_group[key], str)
                    or "\\" in artifact_group[key]
                )
            ]
            if optional_missing_paths:
                raise ValueError(
                    "Phase 11 manifest optional surfaced artifact paths must be forward-slash strings."
                )
        for artifact_path in artifact_group.values():
            if not isinstance(artifact_path, str) or "\\" in artifact_path:
                raise ValueError(
                    "Phase 11 manifest artifact paths must be forward-slash strings."
                )
    for artifact_group_key in ("table_artifacts", "figure_artifacts"):
        artifact_group = normalized_payload[artifact_group_key]
        if not isinstance(artifact_group, Mapping):
            raise ValueError(
                f"Phase 11 manifest key {artifact_group_key!r} must be an object."
            )
        for artifact_path in artifact_group.values():
            if not isinstance(artifact_path, str) or "\\" in artifact_path:
                raise ValueError(
                    "Phase 11 manifest artifact paths must be forward-slash strings."
                )
    if "posthoc_artifacts" in normalized_payload:
        posthoc_artifacts = normalized_payload["posthoc_artifacts"]
        if not isinstance(posthoc_artifacts, Mapping):
            raise ValueError("Phase 11 manifest key 'posthoc_artifacts' must be an object.")
        for artifact_key in posthoc_artifacts:
            if artifact_key not in OPTIONAL_PHASE11_POSTHOC_ARTIFACT_KEYS:
                raise ValueError(
                    "Phase 11 manifest posthoc_artifacts contains unsupported key "
                    f"{artifact_key!r}."
                )
        for artifact_path in posthoc_artifacts.values():
            if not isinstance(artifact_path, str) or "\\" in artifact_path:
                raise ValueError(
                    "Phase 11 manifest artifact paths must be forward-slash strings."
                )
    if "posthoc_caveats" in normalized_payload:
        posthoc_caveats = normalized_payload["posthoc_caveats"]
        if not isinstance(posthoc_caveats, list):
            raise ValueError("Phase 11 manifest key 'posthoc_caveats' must be a list.")
        if any(not isinstance(caveat, str) for caveat in posthoc_caveats):
            raise ValueError("Phase 11 manifest posthoc_caveats must contain only strings.")
    notebook_execution = normalized_payload["notebook_execution"]
    if not isinstance(notebook_execution, Mapping):
        raise ValueError("Phase 11 manifest key 'notebook_execution' must be an object.")
    if "succeeded" not in notebook_execution:
        raise ValueError(
            "Phase 11 manifest key 'notebook_execution' must contain 'succeeded'."
        )
    return normalized_payload
