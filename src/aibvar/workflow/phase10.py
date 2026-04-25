"""Phase 10 final reporting package workflow helpers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd

from aibvar._config import (
    CANONICAL_EXCHANGE_RATE_PROVENANCE_KEYS,
    assert_exchange_rate_provenance_matches,
    load_run_metadata_exchange_rate_provenance,
    read_exchange_rate_provenance,
)
from aibvar.metrics.erpt import (
    LOCKED_REPORT_HORIZONS,
    METRIC_TYPE_CUMULATIVE_ERPT,
    METRIC_TYPE_MERPT,
)
from aibvar.metrics.lp_validation import METRIC_TYPE_HALF_LIFE
from aibvar.metrics.persistence import (
    METRIC_TYPE_AR1_COEFFICIENT,
    METRIC_TYPE_SUM_AR_COEFFICIENTS,
)
from aibvar.robustness import (
    BRENT_EXOGENOUS_VARX_BRANCH_ID,
    validate_phase8_materialized_matrix_contract,
)
from aibvar.reporting.figures import write_figure_artifacts
from aibvar.reporting.monetary_identification import (
    build_monetary_identification_diagnosis,
)
from aibvar.reporting.report import (
    build_warning_blocks,
    render_final_appendix,
    render_final_report,
)
from aibvar.reporting.tables import write_table_artifacts
from aibvar.structural.fevd import FEVD_DOMINANCE_HORIZON, FEVD_DOMINANCE_THRESHOLD
from aibvar.workflow.runtime_paths import RuntimePaths


PHASE10_PHASE_NAME = "phase10_final_reporting_package"
PHASE10_STATUS_COMPLETED = "COMPLETED"
PHASE10_STATUS_COMPLETED_BASELINE_ONLY = "COMPLETED_BASELINE_ONLY"
PHASE10_STATUS_FAILED_REQUIRED_INPUTS = "FAILED_REQUIRED_INPUTS"
EXPECTED_TRANSFORMED_PANEL_COLUMNS: list[str] = ["date", "pi", "i", "y", "ex"]
REQUIRED_BASELINE_REGIMES: tuple[str, ...] = ("pre_break", "post_break_selected")
REQUIRED_PHASE6_METRIC_TYPES: tuple[str, ...] = (
    METRIC_TYPE_MERPT,
    METRIC_TYPE_CUMULATIVE_ERPT,
)
REQUIRED_PHASE7_METRIC_TYPES: tuple[str, ...] = (
    METRIC_TYPE_AR1_COEFFICIENT,
    METRIC_TYPE_SUM_AR_COEFFICIENTS,
    METRIC_TYPE_HALF_LIFE,
)


@dataclass(frozen=True)
class Phase10ReportingResult:
    """Phase 10 output summary for workflow orchestration."""

    phase10_status: str
    failure_reason: str | None
    artifact_paths: dict[str, Path]


def _relative_to_run_dir(*, run_dir: Path, target_path: Path) -> str:
    return target_path.relative_to(run_dir).as_posix()


def _load_json_file(path: Path) -> dict[str, Any]:
    parsed = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return parsed


def _load_csv_file(path: Path) -> pd.DataFrame:
    try:
        return pd.read_csv(path)
    except pd.errors.EmptyDataError:
        return pd.DataFrame()


def _load_structural_irf_payload(path: Path) -> dict[str, Any]:
    with np.load(path, allow_pickle=False) as payload:
        return {
            "accepted_irfs": np.asarray(payload["accepted_irfs"], dtype=float),
            "variable_names": tuple(str(value) for value in payload["variable_names"].tolist()),
            "shock_names": tuple(str(value) for value in payload["shock_names"].tolist()),
        }


def _validate_npz_file(path: Path) -> None:
    with np.load(path, allow_pickle=False):
        return None


def _load_transformed_panel(path: Path) -> pd.DataFrame:
    panel = pd.read_csv(path, parse_dates=["date"])
    if list(panel.columns) != EXPECTED_TRANSFORMED_PANEL_COLUMNS:
        raise ValueError(
            "Phase 10 requires transformed_panel.csv columns "
            f"{EXPECTED_TRANSFORMED_PANEL_COLUMNS}."
        )
    return panel


def _require_dict_keys(
    payload: Mapping[str, Any], required_keys: tuple[str, ...], *, label: str
) -> None:
    missing_keys = [key for key in required_keys if key not in payload]
    if missing_keys:
        raise ValueError(f"Phase 10 requires {label} keys {missing_keys}.")


def _require_list_of_mappings(value: Any, *, label: str) -> list[Mapping[str, Any]]:
    if not isinstance(value, list):
        raise ValueError(f"Phase 10 requires {label} to be a list.")
    if any(not isinstance(item, Mapping) for item in value):
        raise ValueError(f"Phase 10 requires {label} to contain only objects.")
    return value


def _validate_required_phase6_summary_rows(summary_records: Any) -> list[Mapping[str, Any]]:
    rows = _require_list_of_mappings(
        summary_records, label="erpt_results.json summary_records"
    )
    seen_rows: set[tuple[str, str, int]] = set()
    for row in rows:
        regime = row.get("regime")
        metric_type = row.get("metric_type")
        horizon = row.get("horizon")
        if (
            regime in REQUIRED_BASELINE_REGIMES
            and metric_type in REQUIRED_PHASE6_METRIC_TYPES
            and isinstance(horizon, (int, np.integer))
        ):
            seen_rows.add((str(regime), str(metric_type), int(horizon)))

    missing_rows = [
        (regime, metric_type, horizon)
        for regime in REQUIRED_BASELINE_REGIMES
        for metric_type in REQUIRED_PHASE6_METRIC_TYPES
        for horizon in LOCKED_REPORT_HORIZONS
        if (regime, metric_type, horizon) not in seen_rows
    ]
    if missing_rows:
        raise ValueError(
            "Phase 10 requires Phase 6 summary_records to contain the full baseline "
            f"headline surface. Missing rows: {missing_rows}"
        )
    return rows


def _validate_required_phase7_summary_rows(summary_records: Any) -> list[Mapping[str, Any]]:
    rows = _require_list_of_mappings(
        summary_records, label="persistence_results.json summary_records"
    )
    seen_rows: set[tuple[str, str]] = set()
    for row in rows:
        regime = row.get("regime")
        metric_type = row.get("metric_type")
        if regime in REQUIRED_BASELINE_REGIMES and metric_type in REQUIRED_PHASE7_METRIC_TYPES:
            seen_rows.add((str(regime), str(metric_type)))

    missing_rows = [
        (regime, metric_type)
        for regime in REQUIRED_BASELINE_REGIMES
        for metric_type in REQUIRED_PHASE7_METRIC_TYPES
        if (regime, metric_type) not in seen_rows
    ]
    if missing_rows:
        raise ValueError(
            "Phase 10 requires Phase 7 summary_records to contain the full baseline "
            f"headline surface. Missing rows: {missing_rows}"
        )
    return rows


def _validate_required_phase4_surfaces(
    surfaces: Any, *, selected_transition_window: int
) -> list[Mapping[str, Any]]:
    rows = _require_list_of_mappings(surfaces, label="irf_diagnostics.json surfaces")
    pre_break_surface = None
    selected_post_break_surface = None
    expected_selected_artifact = f"post_break_candidate_irfs/d_{selected_transition_window}.npz"

    for row in rows:
        if row.get("surface_id") == "pre_break":
            pre_break_surface = row
        if (
            row.get("surface_id") == "post_break_candidate"
            and row.get("transition_window") == selected_transition_window
        ):
            selected_post_break_surface = row

    if pre_break_surface is None:
        raise ValueError("Phase 10 requires a pre_break Phase 4 diagnostics surface.")
    if pre_break_surface.get("artifact_path") != "pre_break_structural_irfs.npz":
        raise ValueError(
            "Phase 10 requires the pre_break Phase 4 diagnostics surface to reference "
            "pre_break_structural_irfs.npz."
        )
    if selected_post_break_surface is None:
        raise ValueError(
            "Phase 10 requires a selected post-break Phase 4 diagnostics surface for "
            f"transition window d={selected_transition_window}."
        )
    if selected_post_break_surface.get("artifact_path") != expected_selected_artifact:
        raise ValueError(
            "Phase 10 requires the selected post-break Phase 4 diagnostics surface to "
            f"reference {expected_selected_artifact}."
        )
    return rows


def _validate_optional_echoed_exchange_rate_provenance(
    *,
    payload: Mapping[str, Any],
    expected_provenance: Mapping[str, Any],
    label: str,
) -> None:
    present_keys = [
        key for key in CANONICAL_EXCHANGE_RATE_PROVENANCE_KEYS if key in payload
    ]
    if not present_keys:
        return
    if len(present_keys) != len(CANONICAL_EXCHANGE_RATE_PROVENANCE_KEYS):
        raise ValueError(
            f"{label} must either echo all canonical FX provenance fields or none."
        )
    observed_provenance = read_exchange_rate_provenance(payload, source_label=label)
    assert_exchange_rate_provenance_matches(
        expected=expected_provenance,
        observed=observed_provenance,
        source_label=label,
    )


def _register_required_input(
    *,
    run_dir: Path,
    relative_path: str,
    registry: dict[str, dict[str, Any]],
) -> Path:
    absolute_path = run_dir / relative_path
    registry[relative_path] = {
        "required": True,
        "relative_path": relative_path,
        "present": absolute_path.exists(),
        "validation_status": "missing",
        "error": None,
    }
    if not absolute_path.exists():
        raise FileNotFoundError(f"Phase 10 requires persisted artifact: {relative_path}")
    registry[relative_path]["validation_status"] = "present"
    return absolute_path


def _validate_required_baseline_inputs(
    *,
    paths: RuntimePaths,
    registry: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    run_dir = paths.run_dir
    run_metadata_path = _register_required_input(
        run_dir=run_dir,
        relative_path="run_metadata.json",
        registry=registry,
    )
    exchange_rate_provenance = load_run_metadata_exchange_rate_provenance(
        run_metadata_path
    )
    registry["run_metadata.json"]["validation_status"] = "validated"

    transformed_panel_path = _register_required_input(
        run_dir=run_dir,
        relative_path="data/transformed_panel.csv",
        registry=registry,
    )
    transformed_panel = _load_transformed_panel(transformed_panel_path)
    registry["data/transformed_panel.csv"]["validation_status"] = "validated"

    prior_calibration_path = _register_required_input(
        run_dir=run_dir,
        relative_path="models/prior_calibration.json",
        registry=registry,
    )
    sample_diagnostics_path = _register_required_input(
        run_dir=run_dir,
        relative_path="models/sample_diagnostics.json",
        registry=registry,
    )
    selection_path = _register_required_input(
        run_dir=run_dir,
        relative_path="models/transition_window_selection.json",
        registry=registry,
    )
    prior_calibration = _load_json_file(prior_calibration_path)
    sample_diagnostics = _load_json_file(sample_diagnostics_path)
    selection_payload = _load_json_file(selection_path)
    _validate_optional_echoed_exchange_rate_provenance(
        payload=prior_calibration,
        expected_provenance=exchange_rate_provenance,
        label="models/prior_calibration.json",
    )
    _validate_optional_echoed_exchange_rate_provenance(
        payload=sample_diagnostics,
        expected_provenance=exchange_rate_provenance,
        label="models/sample_diagnostics.json",
    )
    _validate_optional_echoed_exchange_rate_provenance(
        payload=selection_payload,
        expected_provenance=exchange_rate_provenance,
        label="models/transition_window_selection.json",
    )
    registry["models/prior_calibration.json"]["validation_status"] = "validated"
    registry["models/sample_diagnostics.json"]["validation_status"] = "validated"
    if selection_payload.get("selection_status") != "SELECTED":
        raise ValueError("Phase 10 requires selected Phase 5 transition window.")
    selected_transition_window = selection_payload.get("selected_transition_window")
    if not isinstance(selected_transition_window, int):
        raise ValueError("Phase 10 requires integer selected_transition_window.")
    registry["models/transition_window_selection.json"]["validation_status"] = "validated"

    irf_diagnostics_path = _register_required_input(
        run_dir=run_dir,
        relative_path="irf/irf_diagnostics.json",
        registry=registry,
    )
    pre_break_irf_path = _register_required_input(
        run_dir=run_dir,
        relative_path="irf/pre_break_structural_irfs.npz",
        registry=registry,
    )
    selected_post_break_irf_relative = (
        f"irf/post_break_candidate_irfs/d_{selected_transition_window}.npz"
    )
    selected_post_break_irf_path = _register_required_input(
        run_dir=run_dir,
        relative_path=selected_post_break_irf_relative,
        registry=registry,
    )
    irf_diagnostics = _load_json_file(irf_diagnostics_path)
    _validate_optional_echoed_exchange_rate_provenance(
        payload=irf_diagnostics,
        expected_provenance=exchange_rate_provenance,
        label="irf/irf_diagnostics.json",
    )
    _validate_required_phase4_surfaces(
        irf_diagnostics.get("surfaces"),
        selected_transition_window=selected_transition_window,
    )
    _validate_npz_file(pre_break_irf_path)
    _validate_npz_file(selected_post_break_irf_path)
    registry["irf/irf_diagnostics.json"]["validation_status"] = "validated"
    registry["irf/pre_break_structural_irfs.npz"]["validation_status"] = "validated"
    registry[selected_post_break_irf_relative]["validation_status"] = "validated"

    phase6_required = [
        "erpt/erpt_results.json",
        "erpt/erpt_summary_tables.csv",
        "erpt/erpt_warning_log.csv",
        "erpt/erpt_draws.npz",
    ]
    phase6_paths = {
        relative_path: _register_required_input(
            run_dir=run_dir,
            relative_path=relative_path,
            registry=registry,
        )
        for relative_path in phase6_required
    }
    phase6_results = _load_json_file(phase6_paths["erpt/erpt_results.json"])
    _validate_optional_echoed_exchange_rate_provenance(
        payload=phase6_results,
        expected_provenance=exchange_rate_provenance,
        label="erpt/erpt_results.json",
    )
    _require_dict_keys(
        phase6_results,
        ("phase6_status", "summary_records", "warnings"),
        label="erpt_results.json",
    )
    _validate_required_phase6_summary_rows(phase6_results["summary_records"])
    if not isinstance(phase6_results["warnings"], list):
        raise ValueError(
            "Phase 10 requires erpt_results.json warnings to be a list."
        )
    _load_csv_file(phase6_paths["erpt/erpt_summary_tables.csv"])
    _load_csv_file(phase6_paths["erpt/erpt_warning_log.csv"])
    _validate_npz_file(phase6_paths["erpt/erpt_draws.npz"])
    for relative_path in phase6_required:
        registry[relative_path]["validation_status"] = "validated"

    phase7_required = [
        "persistence/persistence_results.json",
        "persistence/persistence_summary_tables.csv",
        "persistence/persistence_warning_log.csv",
        "persistence/lp_validation.json",
        "persistence/persistence_draws.npz",
    ]
    phase7_paths = {
        relative_path: _register_required_input(
            run_dir=run_dir,
            relative_path=relative_path,
            registry=registry,
        )
        for relative_path in phase7_required
    }
    phase7_results = _load_json_file(phase7_paths["persistence/persistence_results.json"])
    _validate_optional_echoed_exchange_rate_provenance(
        payload=phase7_results,
        expected_provenance=exchange_rate_provenance,
        label="persistence/persistence_results.json",
    )
    _require_dict_keys(
        phase7_results,
        ("phase7_status", "summary_records", "warnings", "lp_validation"),
        label="persistence_results.json",
    )
    _validate_required_phase7_summary_rows(phase7_results["summary_records"])
    if not isinstance(phase7_results["warnings"], list):
        raise ValueError(
            "Phase 10 requires persistence_results.json warnings to be a list."
        )
    if not isinstance(phase7_results["lp_validation"], Mapping):
        raise ValueError(
            "Phase 10 requires persistence_results.json lp_validation to be an object."
        )
    _load_csv_file(phase7_paths["persistence/persistence_summary_tables.csv"])
    _load_csv_file(phase7_paths["persistence/persistence_warning_log.csv"])
    _load_json_file(phase7_paths["persistence/lp_validation.json"])
    _validate_npz_file(phase7_paths["persistence/persistence_draws.npz"])
    for relative_path in phase7_required:
        registry[relative_path]["validation_status"] = "validated"

    robustness_path = _register_required_input(
        run_dir=run_dir,
        relative_path="reports/robustness_matrix.json",
        registry=registry,
    )
    phase8_results = validate_phase8_materialized_matrix_contract(
        _load_json_file(robustness_path)
    )
    registry["reports/robustness_matrix.json"]["validation_status"] = "validated"

    return {
        "exchange_rate_provenance": exchange_rate_provenance,
        "transformed_panel": transformed_panel,
        "prior_calibration": prior_calibration,
        "sample_diagnostics": sample_diagnostics,
        "selection_payload": selection_payload,
        "selected_transition_window": selected_transition_window,
        "phase4_diagnostics": irf_diagnostics,
        "pre_break_irf_path": pre_break_irf_path,
        "selected_post_break_irf_path": selected_post_break_irf_path,
        "phase6_results": phase6_results,
        "phase7_results": phase7_results,
        "phase8_results": phase8_results,
    }


def _load_optional_phase9_inputs(
    *,
    paths: RuntimePaths,
    registry: dict[str, dict[str, Any]],
    expected_provenance: Mapping[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    caveats: list[str] = []
    run_dir = paths.run_dir
    phase9_results_relative = "reports/phase9_extension/phase9_extension_results.json"
    phase9_results_path = run_dir / phase9_results_relative
    registry[phase9_results_relative] = {
        "required": False,
        "relative_path": phase9_results_relative,
        "present": phase9_results_path.exists(),
        "validation_status": "missing_optional",
        "error": None,
    }
    if not phase9_results_path.exists():
        caveats.append("Phase 9 extension results are absent.")
        return None, caveats

    try:
        phase9_results = _load_json_file(phase9_results_path)
        _validate_optional_echoed_exchange_rate_provenance(
            payload=phase9_results,
            expected_provenance=expected_provenance,
            label="reports/phase9_extension/phase9_extension_results.json",
        )
        _require_dict_keys(
            phase9_results,
            ("phase9_status", "artifact_paths", "rolling_persistence", "anchor_window_erpt"),
            label="phase9_extension_results.json",
        )
    except Exception as exc:
        registry[phase9_results_relative]["validation_status"] = "invalid_optional"
        registry[phase9_results_relative]["error"] = f"{type(exc).__name__}: {exc}"
        caveats.append(
            "Phase 9 extension results were present but invalid, so Phase 10 fell back to baseline-only reporting."
        )
        return None, caveats

    missing_companion_artifacts: list[str] = []
    for relative_path in phase9_results.get("artifact_paths", {}).values():
        absolute_path = run_dir / str(relative_path)
        registry[str(relative_path)] = {
            "required": False,
            "relative_path": str(relative_path),
            "present": absolute_path.exists(),
            "validation_status": (
                "validated" if absolute_path.exists() else "missing_optional"
            ),
            "error": None,
        }
        if not absolute_path.exists():
            missing_companion_artifacts.append(str(relative_path))

    if missing_companion_artifacts:
        registry[phase9_results_relative]["validation_status"] = "invalid_optional"
        registry[phase9_results_relative]["error"] = (
            "Missing companion Phase 9 artifacts: "
            + ", ".join(missing_companion_artifacts)
        )
        caveats.append(
            "Phase 9 extension manifest referenced missing companion artifacts, so Phase 10 fell back to baseline-only reporting."
        )
        return None, caveats

    registry[phase9_results_relative]["validation_status"] = "validated"

    if phase9_results.get("phase9_status") == "FAILED_NO_EXTENSION_OUTPUTS":
        caveats.append(
            "Phase 9 reported no completed extension outputs; Phase 10 remains baseline-only."
        )
    elif phase9_results.get("phase9_status") == "COMPLETED_PARTIAL_OUTPUTS":
        caveats.append("Phase 9 reported partial extension outputs.")
    return phase9_results, caveats


def _load_optional_brent_inputs(
    *,
    paths: RuntimePaths,
    registry: dict[str, dict[str, Any]],
    phase8_results: Mapping[str, Any],
    expected_provenance: Mapping[str, Any],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, list[str]]:
    caveats: list[str] = []
    brent_row = next(
        (
            row
            for row in phase8_results["branch_results"]
            if row["branch_id"] == BRENT_EXOGENOUS_VARX_BRANCH_ID
        ),
        None,
    )
    if brent_row is None:
        caveats.append("Brent robustness branch row is absent from the Phase 8 matrix.")
        return None, None, caveats
    if brent_row["status"] == "SKIPPED_DISABLED":
        caveats.append("Brent robustness branch is disabled for this run.")
        return None, None, caveats

    detail_relative_path = brent_row["artifact_path"]
    if not isinstance(detail_relative_path, str) or not detail_relative_path.strip():
        caveats.append("Brent robustness branch did not expose a detail artifact path.")
        return None, None, caveats

    detail_path = paths.run_dir / detail_relative_path
    registry[detail_relative_path] = {
        "required": False,
        "relative_path": detail_relative_path,
        "present": detail_path.exists(),
        "validation_status": "missing_optional",
        "error": None,
    }
    if not detail_path.exists():
        caveats.append("Brent robustness detail artifact is missing from disk.")
        return None, None, caveats
    try:
        detail_payload = _load_json_file(detail_path)
    except Exception as exc:
        registry[detail_relative_path]["validation_status"] = "invalid_optional"
        registry[detail_relative_path]["error"] = f"{type(exc).__name__}: {exc}"
        caveats.append("Brent robustness detail artifact was present but invalid.")
        return None, None, caveats
    registry[detail_relative_path]["validation_status"] = "validated"

    artifact_paths = detail_payload.get("artifact_paths")
    if not isinstance(artifact_paths, Mapping):
        caveats.append("Brent robustness detail payload did not expose artifact_paths.")
        return None, detail_payload, caveats
    structural_surfaces = artifact_paths.get("structural_surfaces")
    if not isinstance(structural_surfaces, Mapping):
        caveats.append("Brent robustness detail payload did not expose usable IRF surfaces.")
        return None, detail_payload, caveats
    pre_break_relative = structural_surfaces.get("pre_break")
    post_break_relative = structural_surfaces.get("post_break_selected")
    if not isinstance(pre_break_relative, str) or not isinstance(post_break_relative, str):
        caveats.append("Brent robustness IRF surface paths are incomplete.")
        return None, detail_payload, caveats

    for relative_path in (pre_break_relative, post_break_relative):
        absolute_path = paths.run_dir / relative_path
        registry[relative_path] = {
            "required": False,
            "relative_path": relative_path,
            "present": absolute_path.exists(),
            "validation_status": "missing_optional",
            "error": None,
        }
        if not absolute_path.exists():
            caveats.append(
                "Brent robustness referenced missing IRF payloads, so Brent economics outputs were omitted."
            )
            return None, detail_payload, caveats
        try:
            _validate_npz_file(absolute_path)
        except Exception as exc:
            registry[relative_path]["validation_status"] = "invalid_optional"
            registry[relative_path]["error"] = f"{type(exc).__name__}: {exc}"
            caveats.append(
                "Brent robustness IRF payloads were present but invalid, so Brent economics outputs were omitted."
            )
            return None, detail_payload, caveats
        registry[relative_path]["validation_status"] = "validated"

    brent_erpt_paths = artifact_paths.get("brent_erpt")
    if not isinstance(brent_erpt_paths, Mapping):
        caveats.append("Brent robustness IRFs are present but Brent ERPT outputs were not materialized.")
        return None, detail_payload, caveats
    required_erpt_keys = ("results_json", "summary_csv", "warning_csv", "draws_npz")
    missing_erpt_keys = [key for key in required_erpt_keys if key not in brent_erpt_paths]
    if missing_erpt_keys:
        caveats.append(
            "Brent robustness ERPT outputs are incomplete; missing "
            + ", ".join(missing_erpt_keys)
            + "."
        )
        return None, detail_payload, caveats
    for relative_path in brent_erpt_paths.values():
        absolute_path = paths.run_dir / str(relative_path)
        registry[str(relative_path)] = {
            "required": False,
            "relative_path": str(relative_path),
            "present": absolute_path.exists(),
            "validation_status": "missing_optional",
            "error": None,
        }
        if not absolute_path.exists():
            caveats.append(
                "Brent robustness referenced missing ERPT artifacts, so Brent economics outputs were omitted."
            )
            return None, detail_payload, caveats
        registry[str(relative_path)]["validation_status"] = "validated"

    brent_erpt_results = _load_json_file(paths.run_dir / str(brent_erpt_paths["results_json"]))
    _validate_optional_echoed_exchange_rate_provenance(
        payload=brent_erpt_results,
        expected_provenance=expected_provenance,
        label=str(brent_erpt_paths["results_json"]),
    )
    _require_dict_keys(
        brent_erpt_results,
        ("branch_id", "summary_records", "warnings"),
        label="brent_erpt_results.json",
    )
    _require_list_of_mappings(
        brent_erpt_results["summary_records"],
        label="brent_erpt_results.json summary_records",
    )
    if not isinstance(brent_erpt_results["warnings"], list):
        raise ValueError("Phase 10 requires Brent ERPT warnings to be a list.")
    _load_csv_file(paths.run_dir / str(brent_erpt_paths["summary_csv"]))
    _load_csv_file(paths.run_dir / str(brent_erpt_paths["warning_csv"]))
    try:
        _validate_npz_file(paths.run_dir / str(brent_erpt_paths["draws_npz"]))
    except Exception as exc:
        registry[str(brent_erpt_paths["draws_npz"])]["validation_status"] = "invalid_optional"
        registry[str(brent_erpt_paths["draws_npz"])]["error"] = f"{type(exc).__name__}: {exc}"
        caveats.append("Brent robustness ERPT draws artifact was present but invalid.")
        return None, detail_payload, caveats

    return (
        {
            "detail_payload": detail_payload,
            "pre_break_irf_path": paths.run_dir / pre_break_relative,
            "selected_post_break_irf_path": paths.run_dir / post_break_relative,
            "erpt_results": brent_erpt_results,
            "erpt_paths": {key: str(value) for key, value in brent_erpt_paths.items()},
        },
        detail_payload,
        caveats,
    )


def _build_manifest(
    *,
    run_id: str,
    run_dir: Path,
    phase10_status: str,
    failure_reason: str | None,
    exchange_rate_provenance: Mapping[str, Any],
    input_registry: Mapping[str, Mapping[str, Any]],
    phase6_results: Mapping[str, Any] | None,
    phase7_results: Mapping[str, Any] | None,
    phase8_results: Mapping[str, Any] | None,
    phase9_results: Mapping[str, Any] | None,
    output_artifacts: Mapping[str, Path],
    warning_blocks: Mapping[str, Mapping[str, Any]],
    extension_input_caveats: list[str],
    monetary_identification_diagnosis: Mapping[str, Any] | None,
) -> dict[str, Any]:
    generated_tables = {
        key: {
            "generated": path.exists(),
            "relative_path": _relative_to_run_dir(run_dir=run_dir, target_path=path),
        }
        for key, path in output_artifacts.items()
        if path.name.endswith(".csv")
    }
    generated_figures = {
        key: {
            "generated": path.exists(),
            "relative_path": _relative_to_run_dir(run_dir=run_dir, target_path=path),
        }
        for key, path in output_artifacts.items()
        if path.name.endswith(".png")
    }
    return {
        "phase": PHASE10_PHASE_NAME,
        "run_id": run_id,
        **dict(exchange_rate_provenance),
        "phase10_status": phase10_status,
        "failure_reason": failure_reason,
        "input_artifacts": dict(input_registry),
        "upstream_statuses": {
            "phase6_status": None if phase6_results is None else phase6_results["phase6_status"],
            "phase7_status": None if phase7_results is None else phase7_results["phase7_status"],
            "phase8_status": None if phase8_results is None else phase8_results["phase8_status"],
            "phase9_status": None if phase9_results is None else phase9_results["phase9_status"],
        },
        "output_artifacts": {
            key: _relative_to_run_dir(run_dir=run_dir, target_path=path)
            for key, path in output_artifacts.items()
        },
        "generated_tables": generated_tables,
        "generated_figures": generated_figures,
        "warning_blocks": warning_blocks,
        "extension_input_caveats": extension_input_caveats,
        "monetary_identification_diagnosis": monetary_identification_diagnosis,
        "extension_caveat_flags": {
            "baseline_only_mode": phase10_status == PHASE10_STATUS_COMPLETED_BASELINE_ONLY,
            "phase9_missing_or_invalid": phase9_results is None,
            "phase9_partial": (
                False
                if phase9_results is None
                else phase9_results["phase9_status"] == "COMPLETED_PARTIAL_OUTPUTS"
            ),
            "phase9_failed_no_outputs": (
                False
                if phase9_results is None
                else phase9_results["phase9_status"] == "FAILED_NO_EXTENSION_OUTPUTS"
            ),
        },
    }


def write_phase10_artifacts(
    *,
    config: Mapping[str, Any],
    paths: RuntimePaths,
    run_id: str,
) -> Phase10ReportingResult:
    """Materialize Phase 10 final reporting artifacts from persisted upstream phases."""
    del config

    reports_dir = paths.run_artifact_dirs["reports"]
    reports_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = reports_dir / "final_reporting_results.json"
    report_path = reports_dir / "final_report.md"
    appendix_path = reports_dir / "final_appendix.md"

    input_registry: dict[str, dict[str, Any]] = {}
    output_artifacts: dict[str, Path] = {"final_reporting_results": manifest_path}
    warning_blocks: dict[str, dict[str, Any]] = {
        "baseline_erpt": {"title": "Baseline ERPT Warnings", "warning_rows": [], "warning_count": 0, "caveats": []},
        "baseline_persistence": {"title": "Baseline Persistence Warnings", "warning_rows": [], "warning_count": 0, "caveats": []},
        "extension": {"title": "Phase 9 Extension Caveats", "warning_rows": [], "warning_count": 0, "caveats": []},
        "robustness": {"title": "Robustness Caveats", "warning_rows": [], "warning_count": 0, "caveats": []},
        "brent": {"title": "Brent Robustness Caveats", "warning_rows": [], "warning_count": 0, "caveats": []},
    }
    extension_input_caveats: list[str] = []
    brent_caveats: list[str] = []
    exchange_rate_provenance: dict[str, Any] | None = None
    phase6_results: dict[str, Any] | None = None
    phase7_results: dict[str, Any] | None = None
    phase8_results: dict[str, Any] | None = None
    phase9_results: dict[str, Any] | None = None
    brent_inputs: dict[str, Any] | None = None
    monetary_identification_diagnosis: dict[str, Any] | None = None

    try:
        baseline_inputs = _validate_required_baseline_inputs(
            paths=paths,
            registry=input_registry,
        )
        exchange_rate_provenance = baseline_inputs["exchange_rate_provenance"]
        phase6_results = baseline_inputs["phase6_results"]
        phase7_results = baseline_inputs["phase7_results"]
        phase8_results = baseline_inputs["phase8_results"]
        phase9_results, extension_input_caveats = _load_optional_phase9_inputs(
            paths=paths,
            registry=input_registry,
            expected_provenance=exchange_rate_provenance,
        )
        brent_inputs, _, brent_caveats = _load_optional_brent_inputs(
            paths=paths,
            registry=input_registry,
            phase8_results=phase8_results,
            expected_provenance=exchange_rate_provenance,
        )
        selected_post_break_irf_payload = _load_structural_irf_payload(
            baseline_inputs["selected_post_break_irf_path"]
        )
        monetary_identification_diagnosis = build_monetary_identification_diagnosis(
            accepted_irfs=selected_post_break_irf_payload["accepted_irfs"],
            selected_transition_window=baseline_inputs["selected_transition_window"],
            run_id=run_id,
            phase4_diagnostics=baseline_inputs["phase4_diagnostics"],
            horizon=FEVD_DOMINANCE_HORIZON,
            threshold=FEVD_DOMINANCE_THRESHOLD,
            variable_names=selected_post_break_irf_payload["variable_names"],
            shock_names=selected_post_break_irf_payload["shock_names"],
            source_artifacts={
                "selected_post_break_irfs": _relative_to_run_dir(
                    run_dir=paths.run_dir,
                    target_path=baseline_inputs["selected_post_break_irf_path"],
                ),
                "phase4_diagnostics": "irf/irf_diagnostics.json",
                "phase8_robustness_matrix": "reports/robustness_matrix.json",
            },
        )
        monetary_diagnosis_path = reports_dir / "monetary_identification_diagnosis.json"
        monetary_diagnosis_path.write_text(
            json.dumps(monetary_identification_diagnosis, indent=2, ensure_ascii=True),
            encoding="utf-8",
        )
        output_artifacts["monetary_identification_diagnosis"] = monetary_diagnosis_path

        table_paths = write_table_artifacts(
            reports_dir=reports_dir,
            phase6_results=phase6_results,
            phase7_results=phase7_results,
            phase8_results=phase8_results,
            phase4_diagnostics=baseline_inputs["phase4_diagnostics"],
            phase9_results=phase9_results,
            brent_erpt_results=(
                None if brent_inputs is None else brent_inputs["erpt_results"]
            ),
            monetary_identification_diagnosis=monetary_identification_diagnosis,
        )
        figure_paths = write_figure_artifacts(
            reports_dir=reports_dir,
            exchange_rate_provenance=exchange_rate_provenance,
            phase6_results=phase6_results,
            phase7_results=phase7_results,
            phase9_results=phase9_results,
            pre_break_irf_path=baseline_inputs["pre_break_irf_path"],
            selected_post_break_irf_path=baseline_inputs["selected_post_break_irf_path"],
            brent_pre_break_irf_path=(
                None if brent_inputs is None else brent_inputs["pre_break_irf_path"]
            ),
            brent_selected_post_break_irf_path=(
                None
                if brent_inputs is None
                else brent_inputs["selected_post_break_irf_path"]
            ),
            brent_erpt_results=None if brent_inputs is None else brent_inputs["erpt_results"],
        )
        output_artifacts.update(table_paths)
        output_artifacts.update(figure_paths)

        warning_blocks = build_warning_blocks(
            phase6_results=phase6_results,
            phase7_results=phase7_results,
            phase8_results=phase8_results,
            phase9_results=phase9_results,
            brent_results=None if brent_inputs is None else brent_inputs["erpt_results"],
            brent_caveats=brent_caveats,
            extension_input_caveats=extension_input_caveats,
        )

        phase10_status = (
            PHASE10_STATUS_COMPLETED_BASELINE_ONLY
            if phase9_results is None
            or phase9_results["phase9_status"] == "FAILED_NO_EXTENSION_OUTPUTS"
            else PHASE10_STATUS_COMPLETED
        )
        report_path.write_text(
            render_final_report(
                run_id=run_id,
                run_dir=paths.run_dir,
                exchange_rate_provenance=exchange_rate_provenance,
                phase6_results=phase6_results,
                phase7_results=phase7_results,
                phase8_results=phase8_results,
                phase9_results=phase9_results,
                report_tables=table_paths,
                report_figures=figure_paths,
                warning_blocks=warning_blocks,
                phase10_status=phase10_status,
                monetary_identification_diagnosis=monetary_identification_diagnosis,
            ),
            encoding="utf-8",
        )
        appendix_path.write_text(
            render_final_appendix(
                run_id=run_id,
                run_dir=paths.run_dir,
                exchange_rate_provenance=exchange_rate_provenance,
                phase4_diagnostics=baseline_inputs["phase4_diagnostics"],
                phase6_results=phase6_results,
                phase7_results=phase7_results,
                phase8_results=phase8_results,
                phase9_results=phase9_results,
                report_tables=table_paths,
                report_figures=figure_paths,
                warning_blocks=warning_blocks,
                phase10_manifest_path=manifest_path,
                monetary_identification_diagnosis=monetary_identification_diagnosis,
            ),
            encoding="utf-8",
        )
        output_artifacts["final_report"] = report_path
        output_artifacts["final_appendix"] = appendix_path
        manifest = _build_manifest(
            run_id=run_id,
            run_dir=paths.run_dir,
            phase10_status=phase10_status,
            failure_reason=None,
            exchange_rate_provenance=exchange_rate_provenance,
            input_registry=input_registry,
            phase6_results=phase6_results,
            phase7_results=phase7_results,
            phase8_results=phase8_results,
            phase9_results=phase9_results,
            output_artifacts=output_artifacts,
            warning_blocks=warning_blocks,
            extension_input_caveats=extension_input_caveats,
            monetary_identification_diagnosis=monetary_identification_diagnosis,
        )
        manifest_path.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=True),
            encoding="utf-8",
        )
        return Phase10ReportingResult(
            phase10_status=phase10_status,
            failure_reason=None,
            artifact_paths=output_artifacts,
        )
    except Exception as exc:
        failure_reason = f"{type(exc).__name__}: {exc}"
        manifest = _build_manifest(
            run_id=run_id,
            run_dir=paths.run_dir,
            phase10_status=PHASE10_STATUS_FAILED_REQUIRED_INPUTS,
            failure_reason=failure_reason,
            exchange_rate_provenance=(
                {} if exchange_rate_provenance is None else exchange_rate_provenance
            ),
            input_registry=input_registry,
            phase6_results=phase6_results,
            phase7_results=phase7_results,
            phase8_results=phase8_results,
            phase9_results=phase9_results,
            output_artifacts=output_artifacts,
            warning_blocks=warning_blocks,
            extension_input_caveats=extension_input_caveats,
            monetary_identification_diagnosis=monetary_identification_diagnosis,
        )
        manifest_path.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=True),
            encoding="utf-8",
        )
        return Phase10ReportingResult(
            phase10_status=PHASE10_STATUS_FAILED_REQUIRED_INPUTS,
            failure_reason=failure_reason,
            artifact_paths=output_artifacts,
        )
