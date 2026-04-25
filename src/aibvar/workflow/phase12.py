"""Phase 12 advanced configurable notebook orchestration helpers."""

from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import yaml

from aibvar._config import (
    CANONICAL_EXCHANGE_RATE_PROVENANCE_KEYS,
    build_exchange_rate_provenance_from_config,
    load_run_metadata_exchange_rate_provenance,
)
from aibvar.workflow.phase11 import (
    PHASE11_STATUS_COMPLETED,
    Phase11NotebookSessionResult,
    run_phase11_notebook_session,
)
from aibvar.workflow.run_full_pipeline import _validate_config_shape, load_workflow_config
from aibvar.workflow.runtime_paths import (
    RuntimePaths,
    resolve_project_root,
    resolve_runtime_paths,
)


PHASE12_PHASE_NAME = "phase12_advanced_configurable_notebook"
PHASE12_MODE_WRITE_ONLY = "write_only"
PHASE12_MODE_EXECUTE_UPSTREAM = "execute_upstream"
PHASE12_MODE_REUSE_EXISTING_RUN = "reuse_existing_run"
PHASE12_ALLOWED_MODES: tuple[str, ...] = (
    PHASE12_MODE_WRITE_ONLY,
    PHASE12_MODE_EXECUTE_UPSTREAM,
    PHASE12_MODE_REUSE_EXISTING_RUN,
)

PHASE12_STATUS_COMPLETED_WRITE_ONLY = "COMPLETED_WRITE_ONLY"
PHASE12_STATUS_COMPLETED_EXECUTED = "COMPLETED_EXECUTED"
PHASE12_STATUS_COMPLETED_REUSE_EXISTING = "COMPLETED_REUSE_EXISTING"
PHASE12_STATUS_FAILED_INVALID_MODE = "FAILED_INVALID_MODE"
PHASE12_STATUS_FAILED_INVALID_OVERRIDES = "FAILED_INVALID_OVERRIDES"
PHASE12_STATUS_FAILED_EXISTING_RUN_CONFLICT = "FAILED_EXISTING_RUN_CONFLICT"
PHASE12_STATUS_FAILED_MISSING_EXISTING_RUN = "FAILED_MISSING_EXISTING_RUN"
PHASE12_STATUS_FAILED_PROVENANCE_CONFLICT = "FAILED_PROVENANCE_CONFLICT"
PHASE12_STATUS_FAILED_PHASE11_HANDOFF = "FAILED_PHASE11_HANDOFF"
PHASE12_STATUS_FAILED_NOTEBOOK_EXECUTION = "FAILED_NOTEBOOK_EXECUTION"
PHASE12_ALLOWED_STATUSES: tuple[str, ...] = (
    PHASE12_STATUS_COMPLETED_WRITE_ONLY,
    PHASE12_STATUS_COMPLETED_EXECUTED,
    PHASE12_STATUS_COMPLETED_REUSE_EXISTING,
    PHASE12_STATUS_FAILED_INVALID_MODE,
    PHASE12_STATUS_FAILED_INVALID_OVERRIDES,
    PHASE12_STATUS_FAILED_EXISTING_RUN_CONFLICT,
    PHASE12_STATUS_FAILED_MISSING_EXISTING_RUN,
    PHASE12_STATUS_FAILED_PROVENANCE_CONFLICT,
    PHASE12_STATUS_FAILED_PHASE11_HANDOFF,
    PHASE12_STATUS_FAILED_NOTEBOOK_EXECUTION,
)
PHASE12_SUCCESS_STATUSES: tuple[str, ...] = (
    PHASE12_STATUS_COMPLETED_WRITE_ONLY,
    PHASE12_STATUS_COMPLETED_EXECUTED,
    PHASE12_STATUS_COMPLETED_REUSE_EXISTING,
)

PHASE12_RESOLVED_CONFIG_RELATIVE_PATH = (
    "reports/advanced_notebook/resolved_config.phase12.yaml"
)
PHASE12_OVERRIDE_SUMMARY_RELATIVE_PATH = "reports/advanced_notebook/override_summary.json"
PHASE12_MANIFEST_RELATIVE_PATH = (
    "reports/advanced_notebook/phase12_notebook_results.json"
)
PHASE11_MANIFEST_RELATIVE_PATH = "reports/notebook_runner/phase11_notebook_results.json"

PHASE12_EXACT_ALLOWED_OVERRIDE_KEYS: frozenset[str] = frozenset(
    {"data.sample_start", "data.sample_end", "random.seed"}
)
PHASE12_ALLOWED_OVERRIDE_PREFIXES: tuple[str, ...] = (
    "data.qc.",
    "model.",
    "robustness.",
    "structural.",
    "erpt.",
    "persistence.",
    "phase9.",
)
PHASE12_DISALLOWED_OVERRIDE_PREFIXES: tuple[str, ...] = (
    "data.sources.",
    "data.columns.",
    "artifacts.",
    "warnings.",
    "tvp.",
)

REQUIRED_PHASE12_MANIFEST_KEYS: tuple[str, ...] = (
    "phase",
    "run_id",
    "phase12_status",
    "helper_phase12_status",
    "helper_phase11_status",
    "failure_reason",
    "notebook_source_path",
    "base_config_path",
    "selected_mode",
    "run_directory",
    "resolved_config_path",
    "override_summary_path",
    "normalized_overrides",
    "override_summary",
    "phase12_artifacts",
    "surfaced_artifacts",
    "table_artifacts",
    "figure_artifacts",
    "phase11_extension_input_caveats",
    "phase11_baseline_only_mode",
    "exchange_rate_variant",
    "exchange_rate_source_column",
    "exchange_rate_formula",
    "exchange_rate_positive_direction",
    "notebook_artifacts",
    "notebook_execution",
)
REQUIRED_PHASE12_NOTEBOOK_ARTIFACT_KEYS: tuple[str, ...] = (
    "phase12_notebook_results",
    "executed_notebook",
    "execution_log",
)

MINIMAL_PNG_BYTES = bytes.fromhex(
    "89504E470D0A1A0A0000000D49484452000000010000000108060000001F15C489"
    "0000000D49444154789C6360606060000000050001A5F645400000000049454E44AE426082"
)


@dataclass(frozen=True)
class Phase12NotebookSessionResult:
    """Structured Phase 12 session result for notebook and runner use."""

    phase12_status: str
    failure_reason: str | None
    run_id: str
    base_config_path: Path
    resolved_config_path: Path | None
    selected_mode: str
    normalized_overrides: dict[str, Any]
    override_summary: dict[str, Any]
    project_root: Path
    run_dir: Path
    phase11_status: str | None
    phase12_artifact_paths: dict[str, str]
    phase11_report_artifact_paths: dict[str, str]
    phase11_table_paths: dict[str, str]
    phase11_figure_paths: dict[str, str]
    phase11_extension_input_caveats: list[str]
    phase11_baseline_only_mode: bool
    exchange_rate_variant: str
    exchange_rate_source_column: str
    exchange_rate_formula: str
    exchange_rate_positive_direction: str

    def is_success(self) -> bool:
        """Return whether the Phase 12 session reached a successful terminal status."""
        return self.phase12_status in PHASE12_SUCCESS_STATUSES


def _project_relative_path(project_root: Path, target_path: Path) -> str:
    try:
        return target_path.resolve().relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return target_path.resolve().as_posix()


def _run_relative_path(run_dir: Path, target_path: Path) -> str:
    return target_path.resolve().relative_to(run_dir.resolve()).as_posix()


def _fallback_paths(*, config_path: Path, run_id: str) -> tuple[Path, Path]:
    try:
        project_root = resolve_project_root()
    except Exception:
        project_root = Path.cwd().resolve()
    return project_root, (project_root / "artifacts" / "runs" / run_id.strip())


def _default_phase12_artifact_paths() -> dict[str, str]:
    return {
        "resolved_config": PHASE12_RESOLVED_CONFIG_RELATIVE_PATH,
        "override_summary": PHASE12_OVERRIDE_SUMMARY_RELATIVE_PATH,
    }


def _resolve_exchange_rate_provenance(
    *,
    base_config: Mapping[str, Any] | None,
    config_path: Path,
    run_dir: Path | None,
) -> dict[str, str]:
    """Resolve FX provenance from canonical run metadata when available, else from config."""
    if run_dir is not None:
        run_metadata_path = run_dir / "run_metadata.json"
        if run_metadata_path.exists():
            return load_run_metadata_exchange_rate_provenance(run_metadata_path)
    if base_config is None:
        base_config = load_workflow_config(config_path)
    return build_exchange_rate_provenance_from_config(base_config)


def _build_failure_result(
    *,
    config_path: Path,
    run_id: str,
    selected_mode: str,
    failure_reason: str,
    phase12_status: str,
    normalized_overrides: dict[str, Any] | None = None,
    override_summary: dict[str, Any] | None = None,
    phase11_status: str | None = None,
    project_root: Path | None = None,
    run_dir: Path | None = None,
    resolved_config_path: Path | None = None,
    phase12_artifact_paths: dict[str, str] | None = None,
) -> Phase12NotebookSessionResult:
    resolved_project_root, resolved_run_dir = (
        _fallback_paths(config_path=config_path, run_id=run_id)
        if project_root is None or run_dir is None
        else (project_root, run_dir)
    )
    exchange_rate_provenance = _resolve_exchange_rate_provenance(
        base_config=None,
        config_path=config_path,
        run_dir=resolved_run_dir,
    )
    return Phase12NotebookSessionResult(
        phase12_status=phase12_status,
        failure_reason=failure_reason,
        run_id=run_id,
        base_config_path=config_path.resolve(),
        resolved_config_path=resolved_config_path,
        selected_mode=selected_mode,
        normalized_overrides=dict(normalized_overrides or {}),
        override_summary=dict(override_summary or {}),
        project_root=resolved_project_root.resolve(),
        run_dir=resolved_run_dir.resolve(),
        phase11_status=phase11_status,
        phase12_artifact_paths=dict(phase12_artifact_paths or {}),
        phase11_report_artifact_paths={},
        phase11_table_paths={},
        phase11_figure_paths={},
        phase11_extension_input_caveats=[],
        phase11_baseline_only_mode=False,
        exchange_rate_variant=exchange_rate_provenance["exchange_rate_variant"],
        exchange_rate_source_column=exchange_rate_provenance["exchange_rate_source_column"],
        exchange_rate_formula=exchange_rate_provenance["exchange_rate_formula"],
        exchange_rate_positive_direction=exchange_rate_provenance[
            "exchange_rate_positive_direction"
        ],
    )


def _load_json_file(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return payload


def resolve_phase12_runtime(
    *, config_path: str | Path, run_id: str
) -> tuple[dict[str, Any], RuntimePaths]:
    """Load config and resolve runtime paths for Phase 12."""
    resolved_config_path = Path(config_path).resolve()
    config = load_workflow_config(resolved_config_path)
    return config, resolve_runtime_paths(config=config, run_id=run_id)


def _flatten_override_mapping(
    mapping: Mapping[str, Any],
    *,
    prefix: str = "",
) -> dict[str, Any]:
    flattened: dict[str, Any] = {}
    for key, value in mapping.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError("Override keys must be non-empty strings.")
        dotted_key = f"{prefix}.{key}" if prefix else key
        if isinstance(value, Mapping):
            flattened.update(_flatten_override_mapping(value, prefix=dotted_key))
            continue
        flattened[dotted_key] = value
    return flattened


def _is_allowed_override_key(dotted_key: str) -> bool:
    if dotted_key in PHASE12_EXACT_ALLOWED_OVERRIDE_KEYS:
        return True
    return any(
        dotted_key.startswith(prefix) for prefix in PHASE12_ALLOWED_OVERRIDE_PREFIXES
    )


def normalize_phase12_overrides(overrides: Mapping[str, Any] | None) -> dict[str, Any]:
    """Normalize notebook overrides into a stable dotted-key mapping."""
    if overrides is None:
        return {}
    if not isinstance(overrides, Mapping):
        raise ValueError("OVERRIDES must be a JSON object / mapping.")

    flattened = _flatten_override_mapping(overrides)
    normalized: dict[str, Any] = {}
    for dotted_key in sorted(flattened):
        if any(
            dotted_key.startswith(prefix)
            for prefix in PHASE12_DISALLOWED_OVERRIDE_PREFIXES
        ):
            raise ValueError(
                "Phase 12 does not allow overrides for "
                f"{dotted_key!r}."
            )
        if not _is_allowed_override_key(dotted_key):
            raise ValueError(
                "Phase 12 override key is not allowlisted: "
                f"{dotted_key!r}."
            )
        normalized[dotted_key] = flattened[dotted_key]
    return normalized


def _read_existing_dotted_key(config: Mapping[str, Any], dotted_key: str) -> Any:
    current: Any = config
    for part in dotted_key.split("."):
        if not isinstance(current, Mapping) or part not in current:
            raise ValueError(f"Override key does not exist in config: {dotted_key!r}.")
        current = current[part]
    return current


def _set_existing_dotted_key(config: dict[str, Any], dotted_key: str, value: Any) -> None:
    current: Any = config
    parts = dotted_key.split(".")
    for part in parts[:-1]:
        if not isinstance(current, dict) or part not in current:
            raise ValueError(f"Override key does not exist in config: {dotted_key!r}.")
        current = current[part]
    leaf_key = parts[-1]
    if not isinstance(current, dict) or leaf_key not in current:
        raise ValueError(f"Override key does not exist in config: {dotted_key!r}.")
    current[leaf_key] = value


def _apply_overrides_to_config(
    *,
    base_config: Mapping[str, Any],
    normalized_overrides: Mapping[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    resolved_config = copy.deepcopy(dict(base_config))
    applied_overrides: list[dict[str, Any]] = []
    for dotted_key, override_value in normalized_overrides.items():
        previous_value = _read_existing_dotted_key(resolved_config, dotted_key)
        _set_existing_dotted_key(resolved_config, dotted_key, override_value)
        applied_overrides.append(
            {
                "dotted_key": dotted_key,
                "old_value": previous_value,
                "new_value": override_value,
            }
        )
    _validate_config_shape(resolved_config)
    return resolved_config, applied_overrides


def _build_override_summary_payload(
    *,
    run_id: str,
    project_root: Path,
    run_dir: Path,
    selected_mode: str,
    base_config_path: Path,
    resolved_config_path: Path | None,
    normalized_overrides: Mapping[str, Any],
    applied_overrides: list[dict[str, Any]],
    requested_exchange_rate_variant: str,
) -> dict[str, Any]:
    return {
        "phase": PHASE12_PHASE_NAME,
        "run_id": run_id,
        "selected_mode": selected_mode,
        "requested_exchange_rate_variant": requested_exchange_rate_variant,
        "base_config_path": _project_relative_path(project_root, base_config_path),
        "resolved_config_path": (
            None
            if resolved_config_path is None
            else _run_relative_path(run_dir, resolved_config_path)
        ),
        "override_count": len(normalized_overrides),
        "normalized_overrides": dict(normalized_overrides),
        "applied_overrides": applied_overrides,
    }


def _write_phase12_authoring_artifacts(
    *,
    runtime_paths: RuntimePaths,
    resolved_config: Mapping[str, Any],
    override_summary: Mapping[str, Any],
) -> tuple[Path, Path]:
    advanced_dir = runtime_paths.run_artifact_dirs["reports"] / "advanced_notebook"
    advanced_dir.mkdir(parents=True, exist_ok=True)

    resolved_config_path = runtime_paths.run_dir / PHASE12_RESOLVED_CONFIG_RELATIVE_PATH
    override_summary_path = runtime_paths.run_dir / PHASE12_OVERRIDE_SUMMARY_RELATIVE_PATH
    resolved_config_path.write_text(
        yaml.safe_dump(dict(resolved_config), sort_keys=False),
        encoding="utf-8",
    )
    override_summary_path.write_text(
        json.dumps(dict(override_summary), indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    return resolved_config_path, override_summary_path


def _seed_stub_phase10_surface(run_dir: Path) -> dict[str, str]:
    reports_dir = run_dir / "reports"
    tables_dir = reports_dir / "tables"
    figures_dir = reports_dir / "figures"
    tables_dir.mkdir(parents=True, exist_ok=True)
    figures_dir.mkdir(parents=True, exist_ok=True)

    (reports_dir / "final_report.md").write_text(
        "# Final Report\n\nPhase 12 stubbed reporting surface.\n",
        encoding="utf-8",
    )
    (reports_dir / "final_appendix.md").write_text(
        "# Final Appendix\n\nPhase 12 stubbed appendix.\n",
        encoding="utf-8",
    )

    csv_payload = "metric,value\nstub_metric,1.0\n"
    for table_name in (
        "erpt_table",
        "persistence_table",
        "extension_table",
        "extension_summary_table",
        "robustness_table",
        "irf_diagnostics_table",
    ):
        (tables_dir / f"{table_name}.csv").write_text(csv_payload, encoding="utf-8")

    for figure_name in (
        "irf_profiles.png",
        "irf_supply_profiles.png",
        "irf_monetary_profiles.png",
        "irf_demand_profiles.png",
        "irf_fx_profiles.png",
        "erpt_horizon_profiles.png",
        "persistence_comparison.png",
        "extension_comparison.png",
    ):
        (figures_dir / figure_name).write_bytes(MINIMAL_PNG_BYTES)

    output_artifacts = {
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
    payload = {
        "phase": "phase10_final_reporting_package",
        "run_id": run_dir.name,
        "phase10_status": "COMPLETED",
        "failure_reason": None,
        "output_artifacts": output_artifacts,
        "generated_tables": {
            key: {"generated": True, "relative_path": output_artifacts[key]}
            for key in (
                "erpt_table",
                "persistence_table",
                "extension_table",
                "extension_summary_table",
                "robustness_table",
                "irf_diagnostics_table",
            )
        },
        "generated_figures": {
            key: {"generated": True, "relative_path": output_artifacts[key]}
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
        "upstream_statuses": {
            "phase6_status": "COMPLETED",
            "phase7_status": "COMPLETED",
            "phase8_status": "FAILED_REQUIRED_BRANCHES",
            "phase9_status": "COMPLETED_PARTIAL_OUTPUTS",
        },
        "warning_blocks": {},
        "extension_input_caveats": ["Phase 12 test stub generated the reporting surface."],
        "extension_caveat_flags": {
            "baseline_only_mode": False,
            "phase9_missing_or_invalid": False,
            "phase9_partial": True,
            "phase9_failed_no_outputs": False,
        },
    }
    (reports_dir / "final_reporting_results.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    return output_artifacts


def _run_phase11_test_stub(
    *,
    runtime_paths: RuntimePaths,
    config_path: Path,
    run_id: str,
    execute_upstream: bool,
) -> Phase11NotebookSessionResult:
    exchange_rate_provenance = _resolve_exchange_rate_provenance(
        base_config=None,
        config_path=config_path,
        run_dir=runtime_paths.run_dir,
    )
    del execute_upstream
    output_artifacts = _seed_stub_phase10_surface(runtime_paths.run_dir)
    return Phase11NotebookSessionResult(
        phase11_status=PHASE11_STATUS_COMPLETED,
        failure_reason=None,
        run_id=run_id,
        execute_upstream=True,
        config_path=runtime_paths.run_dir / PHASE12_RESOLVED_CONFIG_RELATIVE_PATH,
        project_root=runtime_paths.project_root,
        run_dir=runtime_paths.run_dir,
        phase10_status="COMPLETED",
        baseline_only_mode=False,
        report_artifact_paths=output_artifacts,
        report_table_paths={
            key: output_artifacts[key]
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
            key: output_artifacts[key]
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
        extension_input_caveats=["Phase 12 test stub generated the reporting surface."],
        exchange_rate_variant=exchange_rate_provenance["exchange_rate_variant"],
        exchange_rate_source_column=exchange_rate_provenance["exchange_rate_source_column"],
        exchange_rate_formula=exchange_rate_provenance["exchange_rate_formula"],
        exchange_rate_positive_direction=exchange_rate_provenance[
            "exchange_rate_positive_direction"
        ],
    )


def _handoff_to_phase11(
    *,
    runtime_paths: RuntimePaths,
    config_path: Path,
    run_id: str,
    execute_upstream: bool,
) -> Phase11NotebookSessionResult:
    if (
        execute_upstream
        and os.environ.get("AIBVAR_PHASE12_TEST_STUB_PHASE11", "").strip() == "1"
    ):
        return _run_phase11_test_stub(
            runtime_paths=runtime_paths,
            config_path=config_path,
            run_id=run_id,
            execute_upstream=execute_upstream,
        )
    return run_phase11_notebook_session(
        config_path=config_path,
        run_id=run_id,
        execute_upstream=execute_upstream,
    )


def _existing_phase12_paths(
    runtime_paths: RuntimePaths,
) -> tuple[Path | None, Path | None]:
    resolved_config_path = runtime_paths.run_dir / PHASE12_RESOLVED_CONFIG_RELATIVE_PATH
    override_summary_path = runtime_paths.run_dir / PHASE12_OVERRIDE_SUMMARY_RELATIVE_PATH
    return (
        resolved_config_path if resolved_config_path.exists() else None,
        override_summary_path if override_summary_path.exists() else None,
    )


def _load_existing_override_summary(path: Path | None) -> dict[str, Any]:
    if path is None or not path.exists():
        return {}
    return _load_json_file(path)


def _validate_reuse_mode_provenance(
    *,
    runtime_paths: RuntimePaths,
    config_path: Path,
    normalized_overrides: Mapping[str, Any],
) -> None:
    if normalized_overrides:
        raise ValueError(
            "reuse_existing_run does not accept overrides because it must preserve "
            "the historical run provenance."
        )
    if not runtime_paths.run_dir.exists():
        raise FileNotFoundError(
            "reuse_existing_run requires an existing run directory for the selected run id."
        )

    requested_config_path = _project_relative_path(runtime_paths.project_root, config_path)

    phase12_manifest_path = runtime_paths.run_dir / PHASE12_MANIFEST_RELATIVE_PATH
    if phase12_manifest_path.exists():
        phase12_manifest = _load_json_file(phase12_manifest_path)
        recorded_config_path = phase12_manifest.get("base_config_path")
        if isinstance(recorded_config_path, str) and recorded_config_path != requested_config_path:
            raise ValueError(
                "reuse_existing_run base config path does not match the recorded "
                "Phase 12 provenance."
            )
        return

    override_summary_path = runtime_paths.run_dir / PHASE12_OVERRIDE_SUMMARY_RELATIVE_PATH
    if override_summary_path.exists():
        override_summary = _load_json_file(override_summary_path)
        recorded_config_path = override_summary.get("base_config_path")
        if isinstance(recorded_config_path, str) and recorded_config_path != requested_config_path:
            raise ValueError(
                "reuse_existing_run base config path does not match the recorded "
                "Phase 12 override summary provenance."
            )
        return

    phase11_manifest_path = runtime_paths.run_dir / PHASE11_MANIFEST_RELATIVE_PATH
    if phase11_manifest_path.exists():
        phase11_manifest = _load_json_file(phase11_manifest_path)
        recorded_config_path = phase11_manifest.get("config_path")
        if isinstance(recorded_config_path, str) and recorded_config_path != requested_config_path:
            raise ValueError(
                "reuse_existing_run base config path does not match the recorded "
                "Phase 11 provenance."
            )


def load_phase12_session_state(
    *,
    config_path: str | Path,
    run_id: str,
    selected_mode: str,
) -> Phase12NotebookSessionResult:
    """Reconstruct Phase 12 session state from persisted artifacts without rewriting them."""
    resolved_input_config_path = Path(config_path).resolve()
    runtime_paths: RuntimePaths | None = None
    try:
        _, runtime_paths = resolve_phase12_runtime(
            config_path=resolved_input_config_path,
            run_id=run_id,
        )
        resolved_config_path, override_summary_path = _existing_phase12_paths(runtime_paths)
        override_summary = _load_existing_override_summary(override_summary_path)
        normalized_overrides = dict(override_summary.get("normalized_overrides", {}))
        phase12_artifact_paths: dict[str, str] = {}
        if resolved_config_path is not None:
            phase12_artifact_paths["resolved_config"] = PHASE12_RESOLVED_CONFIG_RELATIVE_PATH
        if override_summary_path is not None:
            phase12_artifact_paths["override_summary"] = PHASE12_OVERRIDE_SUMMARY_RELATIVE_PATH

        phase11_status: str | None = None
        phase11_report_artifact_paths: dict[str, str] = {}
        phase11_table_paths: dict[str, str] = {}
        phase11_figure_paths: dict[str, str] = {}
        phase11_extension_input_caveats: list[str] = []
        phase11_baseline_only_mode = False
        if resolved_config_path is not None and resolved_config_path.exists():
            exchange_rate_provenance = build_exchange_rate_provenance_from_config(
                load_workflow_config(resolved_config_path)
            )
        else:
            exchange_rate_provenance = _resolve_exchange_rate_provenance(
                base_config=None,
                config_path=resolved_input_config_path,
                run_dir=runtime_paths.run_dir,
            )
        phase12_status = PHASE12_STATUS_COMPLETED_WRITE_ONLY
        failure_reason: str | None = None

        if selected_mode == PHASE12_MODE_EXECUTE_UPSTREAM:
            if resolved_config_path is None or override_summary_path is None:
                raise FileNotFoundError(
                    "Phase 12 execute_upstream mode requires persisted resolved config and "
                    "override summary artifacts."
                )
            phase11_result = run_phase11_notebook_session(
                config_path=resolved_config_path,
                run_id=run_id,
                execute_upstream=False,
            )
            phase11_status = phase11_result.phase11_status
            phase11_report_artifact_paths = dict(phase11_result.report_artifact_paths)
            phase11_table_paths = dict(phase11_result.report_table_paths)
            phase11_figure_paths = dict(phase11_result.report_figure_paths)
            phase11_extension_input_caveats = list(
                phase11_result.extension_input_caveats
            )
            phase11_baseline_only_mode = phase11_result.baseline_only_mode
            exchange_rate_provenance = {
                "exchange_rate_variant": phase11_result.exchange_rate_variant,
                "exchange_rate_source_column": phase11_result.exchange_rate_source_column,
                "exchange_rate_formula": phase11_result.exchange_rate_formula,
                "exchange_rate_positive_direction": phase11_result.exchange_rate_positive_direction,
            }
            if not phase11_result.is_success():
                phase12_status = PHASE12_STATUS_FAILED_PHASE11_HANDOFF
                failure_reason = (
                    phase11_result.failure_reason
                    or "Phase 11 handoff failed after notebook execution."
                )
            else:
                phase12_status = PHASE12_STATUS_COMPLETED_EXECUTED
        elif selected_mode == PHASE12_MODE_REUSE_EXISTING_RUN:
            handoff_config_path = (
                resolved_config_path
                if resolved_config_path is not None
                else resolved_input_config_path
            )
            phase11_result = run_phase11_notebook_session(
                config_path=handoff_config_path,
                run_id=run_id,
                execute_upstream=False,
            )
            phase11_status = phase11_result.phase11_status
            phase11_report_artifact_paths = dict(phase11_result.report_artifact_paths)
            phase11_table_paths = dict(phase11_result.report_table_paths)
            phase11_figure_paths = dict(phase11_result.report_figure_paths)
            phase11_extension_input_caveats = list(
                phase11_result.extension_input_caveats
            )
            phase11_baseline_only_mode = phase11_result.baseline_only_mode
            exchange_rate_provenance = {
                "exchange_rate_variant": phase11_result.exchange_rate_variant,
                "exchange_rate_source_column": phase11_result.exchange_rate_source_column,
                "exchange_rate_formula": phase11_result.exchange_rate_formula,
                "exchange_rate_positive_direction": phase11_result.exchange_rate_positive_direction,
            }
            if not phase11_result.is_success():
                phase12_status = PHASE12_STATUS_FAILED_PHASE11_HANDOFF
                failure_reason = phase11_result.failure_reason or "Phase 11 reuse handoff failed."
            else:
                phase12_status = PHASE12_STATUS_COMPLETED_REUSE_EXISTING

        return Phase12NotebookSessionResult(
            phase12_status=phase12_status,
            failure_reason=failure_reason,
            run_id=run_id,
            base_config_path=resolved_input_config_path,
            resolved_config_path=resolved_config_path,
            selected_mode=selected_mode,
            normalized_overrides=normalized_overrides,
            override_summary=override_summary,
            project_root=runtime_paths.project_root,
            run_dir=runtime_paths.run_dir,
            phase11_status=phase11_status,
            phase12_artifact_paths=phase12_artifact_paths,
            phase11_report_artifact_paths=phase11_report_artifact_paths,
            phase11_table_paths=phase11_table_paths,
            phase11_figure_paths=phase11_figure_paths,
            phase11_extension_input_caveats=phase11_extension_input_caveats,
            phase11_baseline_only_mode=phase11_baseline_only_mode,
            exchange_rate_variant=exchange_rate_provenance["exchange_rate_variant"],
            exchange_rate_source_column=exchange_rate_provenance["exchange_rate_source_column"],
            exchange_rate_formula=exchange_rate_provenance["exchange_rate_formula"],
            exchange_rate_positive_direction=exchange_rate_provenance[
                "exchange_rate_positive_direction"
            ],
        )
    except Exception as exc:
        return _build_failure_result(
            config_path=resolved_input_config_path,
            run_id=run_id,
            selected_mode=selected_mode,
            failure_reason=f"{type(exc).__name__}: {exc}",
            phase12_status=PHASE12_STATUS_FAILED_PHASE11_HANDOFF,
            project_root=None if runtime_paths is None else runtime_paths.project_root,
            run_dir=None if runtime_paths is None else runtime_paths.run_dir,
        )


def run_phase12_notebook_session(
    *,
    config_path: str | Path,
    run_id: str,
    selected_mode: str,
    overrides: Mapping[str, Any] | None,
) -> Phase12NotebookSessionResult:
    """Run the Phase 12 advanced notebook session and optional Phase 11 handoff."""
    resolved_input_config_path = Path(config_path).resolve()
    runtime_paths: RuntimePaths | None = None
    normalized_overrides: dict[str, Any] = {}
    try:
        if selected_mode not in PHASE12_ALLOWED_MODES:
            return _build_failure_result(
                config_path=resolved_input_config_path,
                run_id=run_id,
                selected_mode=selected_mode,
                failure_reason=(
                    "Phase 12 mode must be one of "
                    f"{list(PHASE12_ALLOWED_MODES)}."
                ),
                phase12_status=PHASE12_STATUS_FAILED_INVALID_MODE,
            )

        base_config, runtime_paths = resolve_phase12_runtime(
            config_path=resolved_input_config_path,
            run_id=run_id,
        )
        normalized_overrides = normalize_phase12_overrides(overrides)

        if selected_mode in (
            PHASE12_MODE_WRITE_ONLY,
            PHASE12_MODE_EXECUTE_UPSTREAM,
        ) and runtime_paths.run_dir.exists():
            return _build_failure_result(
                config_path=resolved_input_config_path,
                run_id=run_id,
                selected_mode=selected_mode,
                failure_reason=(
                    "Phase 12 authoring modes require a new run id because the target run "
                    "directory already exists."
                ),
                phase12_status=PHASE12_STATUS_FAILED_EXISTING_RUN_CONFLICT,
                normalized_overrides=normalized_overrides,
                project_root=runtime_paths.project_root,
                run_dir=runtime_paths.run_dir,
            )

        if selected_mode == PHASE12_MODE_REUSE_EXISTING_RUN:
            try:
                _validate_reuse_mode_provenance(
                    runtime_paths=runtime_paths,
                    config_path=resolved_input_config_path,
                    normalized_overrides=normalized_overrides,
                )
            except FileNotFoundError as exc:
                return _build_failure_result(
                    config_path=resolved_input_config_path,
                    run_id=run_id,
                    selected_mode=selected_mode,
                    failure_reason=str(exc),
                    phase12_status=PHASE12_STATUS_FAILED_MISSING_EXISTING_RUN,
                    project_root=runtime_paths.project_root,
                    run_dir=runtime_paths.run_dir,
                )
            except ValueError as exc:
                return _build_failure_result(
                    config_path=resolved_input_config_path,
                    run_id=run_id,
                    selected_mode=selected_mode,
                    failure_reason=str(exc),
                    phase12_status=PHASE12_STATUS_FAILED_PROVENANCE_CONFLICT,
                    normalized_overrides=normalized_overrides,
                    project_root=runtime_paths.project_root,
                    run_dir=runtime_paths.run_dir,
                )
            existing_resolved_config_path, existing_override_summary_path = _existing_phase12_paths(
                runtime_paths
            )
            override_summary = _load_existing_override_summary(existing_override_summary_path)
            phase12_artifact_paths: dict[str, str] = {}
            if existing_resolved_config_path is not None:
                phase12_artifact_paths["resolved_config"] = (
                    PHASE12_RESOLVED_CONFIG_RELATIVE_PATH
                )
            if existing_override_summary_path is not None:
                phase12_artifact_paths["override_summary"] = (
                    PHASE12_OVERRIDE_SUMMARY_RELATIVE_PATH
                )

            handoff_config_path = (
                existing_resolved_config_path
                if existing_resolved_config_path is not None
                else resolved_input_config_path
            )
            phase11_result = _handoff_to_phase11(
                runtime_paths=runtime_paths,
                config_path=handoff_config_path,
                run_id=run_id,
                execute_upstream=False,
            )
            if not phase11_result.is_success():
                return _build_failure_result(
                    config_path=resolved_input_config_path,
                    run_id=run_id,
                    selected_mode=selected_mode,
                    failure_reason=(
                        phase11_result.failure_reason
                        or "Phase 11 reuse handoff failed."
                    ),
                    phase12_status=PHASE12_STATUS_FAILED_PHASE11_HANDOFF,
                    normalized_overrides=normalized_overrides,
                    override_summary=override_summary,
                    phase11_status=phase11_result.phase11_status,
                    project_root=runtime_paths.project_root,
                    run_dir=runtime_paths.run_dir,
                    resolved_config_path=existing_resolved_config_path,
                    phase12_artifact_paths=phase12_artifact_paths,
                )

            return Phase12NotebookSessionResult(
                phase12_status=PHASE12_STATUS_COMPLETED_REUSE_EXISTING,
                failure_reason=None,
                run_id=run_id,
                base_config_path=resolved_input_config_path,
                resolved_config_path=existing_resolved_config_path,
                selected_mode=selected_mode,
                normalized_overrides=normalized_overrides,
                override_summary=override_summary,
                project_root=runtime_paths.project_root,
                run_dir=runtime_paths.run_dir,
                phase11_status=phase11_result.phase11_status,
                phase12_artifact_paths=phase12_artifact_paths,
                phase11_report_artifact_paths=dict(phase11_result.report_artifact_paths),
                phase11_table_paths=dict(phase11_result.report_table_paths),
                phase11_figure_paths=dict(phase11_result.report_figure_paths),
                phase11_extension_input_caveats=list(
                    phase11_result.extension_input_caveats
                ),
                phase11_baseline_only_mode=phase11_result.baseline_only_mode,
                exchange_rate_variant=phase11_result.exchange_rate_variant,
                exchange_rate_source_column=phase11_result.exchange_rate_source_column,
                exchange_rate_formula=phase11_result.exchange_rate_formula,
                exchange_rate_positive_direction=phase11_result.exchange_rate_positive_direction,
            )

        resolved_config, applied_overrides = _apply_overrides_to_config(
            base_config=base_config,
            normalized_overrides=normalized_overrides,
        )
        phase12_artifact_paths = _default_phase12_artifact_paths()
        resolved_config_path = runtime_paths.run_dir / PHASE12_RESOLVED_CONFIG_RELATIVE_PATH
        override_summary = _build_override_summary_payload(
            run_id=run_id,
            project_root=runtime_paths.project_root,
            run_dir=runtime_paths.run_dir,
            selected_mode=selected_mode,
            base_config_path=resolved_input_config_path,
            resolved_config_path=resolved_config_path,
            normalized_overrides=normalized_overrides,
            applied_overrides=applied_overrides,
            requested_exchange_rate_variant=str(
                resolved_config["model"]["exchange_rate_variant"]
            ),
        )
        exchange_rate_provenance = build_exchange_rate_provenance_from_config(resolved_config)
        resolved_config_path, _ = _write_phase12_authoring_artifacts(
            runtime_paths=runtime_paths,
            resolved_config=resolved_config,
            override_summary=override_summary,
        )

        if selected_mode == PHASE12_MODE_WRITE_ONLY:
            return Phase12NotebookSessionResult(
                phase12_status=PHASE12_STATUS_COMPLETED_WRITE_ONLY,
                failure_reason=None,
                run_id=run_id,
                base_config_path=resolved_input_config_path,
                resolved_config_path=resolved_config_path,
                selected_mode=selected_mode,
                normalized_overrides=normalized_overrides,
                override_summary=override_summary,
                project_root=runtime_paths.project_root,
                run_dir=runtime_paths.run_dir,
                phase11_status=None,
                phase12_artifact_paths=phase12_artifact_paths,
                phase11_report_artifact_paths={},
                phase11_table_paths={},
                phase11_figure_paths={},
                phase11_extension_input_caveats=[],
                phase11_baseline_only_mode=False,
                exchange_rate_variant=exchange_rate_provenance["exchange_rate_variant"],
                exchange_rate_source_column=exchange_rate_provenance[
                    "exchange_rate_source_column"
                ],
                exchange_rate_formula=exchange_rate_provenance["exchange_rate_formula"],
                exchange_rate_positive_direction=exchange_rate_provenance[
                    "exchange_rate_positive_direction"
                ],
            )

        phase11_result = _handoff_to_phase11(
            runtime_paths=runtime_paths,
            config_path=resolved_config_path,
            run_id=run_id,
            execute_upstream=True,
        )
        if not phase11_result.is_success():
            return _build_failure_result(
                config_path=resolved_input_config_path,
                run_id=run_id,
                selected_mode=selected_mode,
                failure_reason=(
                    phase11_result.failure_reason
                    or "Phase 11 execute_upstream handoff failed."
                ),
                phase12_status=PHASE12_STATUS_FAILED_PHASE11_HANDOFF,
                normalized_overrides=normalized_overrides,
                override_summary=override_summary,
                phase11_status=phase11_result.phase11_status,
                project_root=runtime_paths.project_root,
                run_dir=runtime_paths.run_dir,
                resolved_config_path=resolved_config_path,
                phase12_artifact_paths=phase12_artifact_paths,
            )

        return Phase12NotebookSessionResult(
            phase12_status=PHASE12_STATUS_COMPLETED_EXECUTED,
            failure_reason=None,
            run_id=run_id,
            base_config_path=resolved_input_config_path,
            resolved_config_path=resolved_config_path,
            selected_mode=selected_mode,
            normalized_overrides=normalized_overrides,
            override_summary=override_summary,
            project_root=runtime_paths.project_root,
            run_dir=runtime_paths.run_dir,
            phase11_status=phase11_result.phase11_status,
            phase12_artifact_paths=phase12_artifact_paths,
            phase11_report_artifact_paths=dict(phase11_result.report_artifact_paths),
            phase11_table_paths=dict(phase11_result.report_table_paths),
            phase11_figure_paths=dict(phase11_result.report_figure_paths),
            phase11_extension_input_caveats=list(
                phase11_result.extension_input_caveats
            ),
            phase11_baseline_only_mode=phase11_result.baseline_only_mode,
            exchange_rate_variant=phase11_result.exchange_rate_variant,
            exchange_rate_source_column=phase11_result.exchange_rate_source_column,
            exchange_rate_formula=phase11_result.exchange_rate_formula,
            exchange_rate_positive_direction=phase11_result.exchange_rate_positive_direction,
        )
    except ValueError as exc:
        return _build_failure_result(
            config_path=resolved_input_config_path,
            run_id=run_id,
            selected_mode=selected_mode,
            failure_reason=str(exc),
            phase12_status=PHASE12_STATUS_FAILED_INVALID_OVERRIDES,
            normalized_overrides=normalized_overrides,
            project_root=None if runtime_paths is None else runtime_paths.project_root,
            run_dir=None if runtime_paths is None else runtime_paths.run_dir,
        )
    except Exception as exc:
        return _build_failure_result(
            config_path=resolved_input_config_path,
            run_id=run_id,
            selected_mode=selected_mode,
            failure_reason=f"{type(exc).__name__}: {exc}",
            phase12_status=PHASE12_STATUS_FAILED_INVALID_OVERRIDES,
            normalized_overrides=normalized_overrides,
            project_root=None if runtime_paths is None else runtime_paths.project_root,
            run_dir=None if runtime_paths is None else runtime_paths.run_dir,
        )


def build_phase12_manifest(
    *,
    session_result: Phase12NotebookSessionResult | None,
    notebook_source_path: Path,
    base_config_path: Path,
    selected_mode: str,
    run_dir: Path,
    phase12_manifest_path: Path,
    executed_notebook_path: Path,
    execution_log_path: Path,
    notebook_execution_succeeded: bool,
    notebook_execution_error_type: str | None,
    notebook_execution_error_message: str | None,
) -> dict[str, Any]:
    """Build the authoritative persisted Phase 12 notebook manifest payload."""
    project_root = (
        session_result.project_root if session_result is not None else resolve_project_root()
    )
    helper_phase12_status = None if session_result is None else session_result.phase12_status
    helper_phase11_status = None if session_result is None else session_result.phase11_status

    if (
        session_result is not None
        and session_result.phase12_status not in PHASE12_SUCCESS_STATUSES
    ):
        phase12_status = session_result.phase12_status
        failure_reason = session_result.failure_reason
    elif not notebook_execution_succeeded:
        phase12_status = PHASE12_STATUS_FAILED_NOTEBOOK_EXECUTION
        failure_reason = notebook_execution_error_message
    elif session_result is None:
        phase12_status = PHASE12_STATUS_FAILED_NOTEBOOK_EXECUTION
        failure_reason = "Notebook execution completed but no Phase 12 session result was available."
    else:
        phase12_status = session_result.phase12_status
        failure_reason = session_result.failure_reason

    phase12_artifacts = {} if session_result is None else dict(session_result.phase12_artifact_paths)
    surfaced_artifacts = (
        {} if session_result is None else dict(session_result.phase11_report_artifact_paths)
    )
    table_artifacts = {} if session_result is None else dict(session_result.phase11_table_paths)
    figure_artifacts = (
        {} if session_result is None else dict(session_result.phase11_figure_paths)
    )
    normalized_overrides = (
        {} if session_result is None else dict(session_result.normalized_overrides)
    )
    override_summary = {} if session_result is None else dict(session_result.override_summary)
    phase11_extension_input_caveats = (
        [] if session_result is None else list(session_result.phase11_extension_input_caveats)
    )
    exchange_rate_provenance = (
        {
            "exchange_rate_variant": session_result.exchange_rate_variant,
            "exchange_rate_source_column": session_result.exchange_rate_source_column,
            "exchange_rate_formula": session_result.exchange_rate_formula,
            "exchange_rate_positive_direction": session_result.exchange_rate_positive_direction,
        }
        if session_result is not None
        else _resolve_exchange_rate_provenance(
            base_config=None,
            config_path=base_config_path,
            run_dir=run_dir,
        )
    )

    notebook_artifacts = {
        "phase12_notebook_results": _run_relative_path(run_dir, phase12_manifest_path),
        "executed_notebook": _run_relative_path(run_dir, executed_notebook_path),
        "execution_log": _run_relative_path(run_dir, execution_log_path),
    }

    return {
        "phase": PHASE12_PHASE_NAME,
        "run_id": run_dir.name,
        "phase12_status": phase12_status,
        "helper_phase12_status": helper_phase12_status,
        "helper_phase11_status": helper_phase11_status,
        "failure_reason": failure_reason,
        "notebook_source_path": _project_relative_path(project_root, notebook_source_path),
        "base_config_path": _project_relative_path(
            project_root,
            base_config_path if session_result is None else session_result.base_config_path,
        ),
        "selected_mode": selected_mode if session_result is None else session_result.selected_mode,
        "run_directory": _project_relative_path(project_root, run_dir),
        "resolved_config_path": (
            None
            if session_result is None or session_result.resolved_config_path is None
            else _run_relative_path(run_dir, session_result.resolved_config_path)
        ),
        "override_summary_path": phase12_artifacts.get("override_summary"),
        "normalized_overrides": normalized_overrides,
        "override_summary": override_summary,
        "phase12_artifacts": phase12_artifacts,
        "surfaced_artifacts": surfaced_artifacts,
        "table_artifacts": table_artifacts,
        "figure_artifacts": figure_artifacts,
        "phase11_extension_input_caveats": phase11_extension_input_caveats,
        "phase11_baseline_only_mode": (
            False if session_result is None else session_result.phase11_baseline_only_mode
        ),
        **exchange_rate_provenance,
        "notebook_artifacts": notebook_artifacts,
        "notebook_execution": {
            "succeeded": bool(notebook_execution_succeeded),
            "error_type": notebook_execution_error_type,
            "error_message": notebook_execution_error_message,
        },
    }


def validate_phase12_manifest(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate the stable Phase 12 manifest contract."""
    missing_keys = [key for key in REQUIRED_PHASE12_MANIFEST_KEYS if key not in payload]
    if missing_keys:
        raise ValueError(f"Phase 12 manifest is missing required keys: {missing_keys}")
    normalized_payload = dict(payload)
    if normalized_payload["phase"] != PHASE12_PHASE_NAME:
        raise ValueError(
            "Phase 12 manifest must declare phase "
            f"{PHASE12_PHASE_NAME!r}."
        )
    if normalized_payload["phase12_status"] not in PHASE12_ALLOWED_STATUSES:
        raise ValueError(
            "Phase 12 manifest has unsupported phase12_status "
            f"{normalized_payload['phase12_status']!r}."
        )
    selected_mode = normalized_payload["selected_mode"]
    if selected_mode not in PHASE12_ALLOWED_MODES:
        raise ValueError(
            "Phase 12 manifest has unsupported selected_mode "
            f"{selected_mode!r}."
        )
    if not isinstance(normalized_payload["normalized_overrides"], Mapping):
        raise ValueError(
            "Phase 12 manifest key 'normalized_overrides' must be an object."
        )
    if not isinstance(normalized_payload["override_summary"], Mapping):
        raise ValueError("Phase 12 manifest key 'override_summary' must be an object.")
    for key in CANONICAL_EXCHANGE_RATE_PROVENANCE_KEYS:
        if (
            not isinstance(normalized_payload[key], str)
            or not normalized_payload[key].strip()
        ):
            raise ValueError(
                f"Phase 12 manifest key {key!r} must be a non-empty string."
            )

    for maybe_path_key in ("resolved_config_path", "override_summary_path", "base_config_path"):
        maybe_path = normalized_payload[maybe_path_key]
        if maybe_path is not None and (not isinstance(maybe_path, str) or "\\" in maybe_path):
            raise ValueError(
                f"Phase 12 manifest key {maybe_path_key!r} must be a forward-slash string or null."
            )

    for artifact_group_key in (
        "phase12_artifacts",
        "surfaced_artifacts",
        "table_artifacts",
        "figure_artifacts",
    ):
        artifact_group = normalized_payload[artifact_group_key]
        if not isinstance(artifact_group, Mapping):
            raise ValueError(
                f"Phase 12 manifest key {artifact_group_key!r} must be an object."
            )
        for artifact_path in artifact_group.values():
            if not isinstance(artifact_path, str) or "\\" in artifact_path:
                raise ValueError(
                    "Phase 12 manifest artifact paths must be forward-slash strings."
                )

    notebook_artifacts = normalized_payload["notebook_artifacts"]
    if not isinstance(notebook_artifacts, Mapping):
        raise ValueError("Phase 12 manifest key 'notebook_artifacts' must be an object.")
    missing_notebook_artifact_keys = [
        key for key in REQUIRED_PHASE12_NOTEBOOK_ARTIFACT_KEYS if key not in notebook_artifacts
    ]
    if missing_notebook_artifact_keys:
        raise ValueError(
            "Phase 12 manifest is missing notebook artifact keys "
            f"{missing_notebook_artifact_keys}."
        )
    for artifact_path in notebook_artifacts.values():
        if not isinstance(artifact_path, str) or "\\" in artifact_path:
            raise ValueError(
                "Phase 12 manifest notebook artifact paths must be forward-slash strings."
            )

    notebook_execution = normalized_payload["notebook_execution"]
    if not isinstance(notebook_execution, Mapping):
        raise ValueError("Phase 12 manifest key 'notebook_execution' must be an object.")
    if "succeeded" not in notebook_execution:
        raise ValueError(
            "Phase 12 manifest key 'notebook_execution' must contain 'succeeded'."
        )
    return normalized_payload
