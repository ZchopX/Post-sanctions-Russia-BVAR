"""Phase 6 ERPT artifact-first workflow helpers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd

from aibvar._config import load_run_metadata_exchange_rate_provenance, read_required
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
from aibvar.structural import REQUIRED_VARIABLE_ORDER, SHOCK_ORDER
from aibvar.workflow.phase5 import SELECTION_STATUS_SELECTED
from aibvar.workflow.runtime_paths import RuntimePaths


PHASE6_STATUS_COMPLETED = "COMPLETED"
PHASE6_STATUS_FAILED_REQUIRED_REGIME_EMPTY = "FAILED_REQUIRED_REGIME_EMPTY"
REGIME_PRE_BREAK = "pre_break"
REGIME_POST_BREAK_SELECTED = "post_break_selected"


@dataclass(frozen=True)
class StructuralIRFPayload:
    """Persisted Phase 4 structural IRF payload loaded from disk."""

    accepted_irfs: np.ndarray
    variable_names: tuple[str, ...]
    shock_names: tuple[str, ...]
    metadata: dict[str, Any]


@dataclass(frozen=True)
class Phase6SurfaceInput:
    """Required Phase 6 structural surface for one ERPT regime."""

    regime: str
    transition_window: int | None
    diagnostics_record: dict[str, Any]
    payload: StructuralIRFPayload
    artifact_path: Path


@dataclass(frozen=True)
class Phase6ERPTResult:
    """Phase 6 output summary for workflow orchestration."""

    phase6_status: str
    failure_reason: str | None
    selected_transition_window: int
    artifact_paths: dict[str, Path]


def _load_json_file(path: Path) -> dict[str, Any]:
    parsed = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return parsed


def _load_structural_irf_payload(npz_path: Path) -> StructuralIRFPayload:
    with np.load(npz_path, allow_pickle=False) as payload:
        accepted_irfs = np.asarray(payload["accepted_irfs"], dtype=float)
        variable_names = tuple(str(value) for value in payload["variable_names"].tolist())
        shock_names = tuple(str(value) for value in payload["shock_names"].tolist())
        metadata = json.loads(str(payload["metadata_json"][0]))

    if accepted_irfs.ndim != 4:
        raise ValueError(f"accepted_irfs must be 4D in payload: {npz_path}")
    if variable_names != REQUIRED_VARIABLE_ORDER:
        raise ValueError(
            "Phase 6 requires persisted variable order "
            f"{list(REQUIRED_VARIABLE_ORDER)}."
        )
    if shock_names != SHOCK_ORDER:
        raise ValueError(
            "Phase 6 requires persisted shock order "
            f"{list(SHOCK_ORDER)}."
        )
    return StructuralIRFPayload(
        accepted_irfs=accepted_irfs,
        variable_names=variable_names,
        shock_names=shock_names,
        metadata=metadata,
    )


def phase6_input_artifacts_complete(*, models_dir: Path, irf_dir: Path) -> bool:
    """Check whether the required persisted Phase 6 input artifacts already exist."""
    selection_path = models_dir / "transition_window_selection.json"
    diagnostics_path = irf_dir / "irf_diagnostics.json"
    pre_break_path = irf_dir / "pre_break_structural_irfs.npz"
    if not selection_path.exists() or not diagnostics_path.exists() or not pre_break_path.exists():
        return False

    selection_payload = _load_json_file(selection_path)
    if selection_payload.get("selection_status") != SELECTION_STATUS_SELECTED:
        return False
    selected_transition_window = selection_payload.get("selected_transition_window")
    if not isinstance(selected_transition_window, int):
        return False
    return (irf_dir / "post_break_candidate_irfs" / f"d_{selected_transition_window}.npz").exists()


def load_phase6_surface_inputs(
    *, config: Mapping[str, Any], paths: RuntimePaths
) -> tuple[int, str, list[Phase6SurfaceInput]]:
    """Load the required persisted Phase 4 and Phase 5 surfaces for Phase 6."""
    models_dir = paths.run_artifact_dirs["models"]
    irf_dir = paths.run_artifact_dirs["irf"]
    selection_payload = _load_json_file(models_dir / "transition_window_selection.json")
    selection_status = str(selection_payload.get("selection_status"))
    if selection_status != SELECTION_STATUS_SELECTED:
        raise ValueError(
            "Phase 6 requires transition_window_selection.json with "
            f"selection_status={SELECTION_STATUS_SELECTED}."
        )
    selected_transition_window = selection_payload.get("selected_transition_window")
    if not isinstance(selected_transition_window, int):
        raise ValueError("Phase 6 requires an integer selected_transition_window.")

    diagnostics_payload = _load_json_file(irf_dir / "irf_diagnostics.json")
    variable_order = tuple(str(value) for value in diagnostics_payload.get("variable_order", []))
    shock_order = tuple(str(value) for value in diagnostics_payload.get("shock_order", []))
    if variable_order != REQUIRED_VARIABLE_ORDER:
        raise ValueError(
            "Phase 6 requires Phase 4 diagnostics variable order "
            f"{list(REQUIRED_VARIABLE_ORDER)}."
        )
    if shock_order != SHOCK_ORDER:
        raise ValueError(
            "Phase 6 requires Phase 4 diagnostics shock order "
            f"{list(SHOCK_ORDER)}."
        )

    diagnostics_surfaces = diagnostics_payload.get("surfaces")
    if not isinstance(diagnostics_surfaces, list):
        raise ValueError("Phase 6 requires irf_diagnostics.json surfaces to be a list.")

    pre_break_record: dict[str, Any] | None = None
    selected_record: dict[str, Any] | None = None
    for surface in diagnostics_surfaces:
        if not isinstance(surface, dict):
            raise ValueError("Phase 4 diagnostics surfaces must be JSON objects.")
        if surface.get("surface_id") == "pre_break":
            pre_break_record = surface
        if (
            surface.get("surface_id") == "post_break_candidate"
            and surface.get("transition_window") == selected_transition_window
        ):
            selected_record = surface

    if pre_break_record is None:
        raise ValueError("Phase 6 requires the persisted pre-break structural surface.")
    if selected_record is None:
        raise ValueError(
            "Phase 6 requires persisted Phase 4 diagnostics for the selected "
            f"transition window d={selected_transition_window}."
        )

    pre_break_payload = _load_structural_irf_payload(irf_dir / "pre_break_structural_irfs.npz")
    selected_irf_path = irf_dir / "post_break_candidate_irfs" / f"d_{selected_transition_window}.npz"
    selected_payload = _load_structural_irf_payload(selected_irf_path)

    configured_horizon = int(read_required(config, "structural.irf_horizon")) + 1
    if configured_horizon != pre_break_payload.accepted_irfs.shape[1]:
        raise ValueError("Persisted pre-break IRF payload does not match configured horizon.")
    if configured_horizon != selected_payload.accepted_irfs.shape[1]:
        raise ValueError(
            "Persisted selected post-break IRF payload does not match configured horizon."
        )

    return selected_transition_window, selection_status, [
        Phase6SurfaceInput(
            regime=REGIME_PRE_BREAK,
            transition_window=None,
            diagnostics_record=pre_break_record,
            payload=pre_break_payload,
            artifact_path=irf_dir / "pre_break_structural_irfs.npz",
        ),
        Phase6SurfaceInput(
            regime=REGIME_POST_BREAK_SELECTED,
            transition_window=selected_transition_window,
            diagnostics_record=selected_record,
            payload=selected_payload,
            artifact_path=selected_irf_path,
        ),
    ]


def write_phase6_artifacts(
    *,
    config: Mapping[str, Any],
    paths: RuntimePaths,
    run_id: str,
    phase2_warnings: list[str],
    phase3_notes: list[str],
) -> Phase6ERPTResult:
    """Materialize Phase 6 ERPT outputs from persisted Phase 4 and Phase 5 artifacts."""
    erpt_dir = paths.run_artifact_dirs["erpt"]
    erpt_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(tz=timezone.utc).isoformat()
    report_horizons = validate_report_horizons(read_required(config, "erpt.report_horizons"))
    cumulative_denominator_floor_pp = float(
        read_required(config, "erpt.cumulative_denominator_floor_pp")
    )
    exchange_rate_provenance = load_run_metadata_exchange_rate_provenance(
        paths.run_metadata_path
    )
    selected_transition_window, selection_status, surfaces = load_phase6_surface_inputs(
        config=config, paths=paths
    )

    regime_statuses: list[dict[str, Any]] = []
    summary_records: list[dict[str, Any]] = []
    warning_records: list[dict[str, Any]] = []
    failure_reasons: list[str] = []
    per_regime_results: dict[str, dict[str, Any]] = {}

    for surface in surfaces:
        computation = compute_regime_erpt(
            accepted_irfs=surface.payload.accepted_irfs,
            report_horizons=report_horizons,
            cumulative_denominator_floor_pp=cumulative_denominator_floor_pp,
            variable_names=surface.payload.variable_names,
            shock_names=surface.payload.shock_names,
        )
        accepted_draw_count = int(surface.payload.accepted_irfs.shape[0])
        failure_reason = None
        if accepted_draw_count == 0:
            failure_reason = (
                "ZERO_ACCEPTED_STRUCTURAL_DRAWS: Phase 6 requires at least one accepted "
                f"structural draw for regime {surface.regime}."
            )
            failure_reasons.append(failure_reason)

        summary_records.extend(
            build_erpt_summary_records(
                regime=surface.regime,
                exchange_rate_variant=exchange_rate_provenance["exchange_rate_variant"],
                computation=computation,
            )
        )
        warning_records.extend(
            build_denominator_warning_rows(
                regime=surface.regime,
                report_horizons=report_horizons,
                absolute_cumulative_ex=computation.absolute_cumulative_ex,
                cumulative_validity_mask=computation.cumulative_validity_mask,
                cumulative_thresholds=computation.cumulative_thresholds,
                timestamp=timestamp,
            )
        )
        warning_records.extend(
            build_effective_sample_warning_rows(
                regime=surface.regime,
                report_horizons=report_horizons,
                absolute_cumulative_ex=computation.absolute_cumulative_ex,
                cumulative_validity_mask=computation.cumulative_validity_mask,
                cumulative_thresholds=computation.cumulative_thresholds,
                timestamp=timestamp,
            )
        )
        regime_statuses.append(
            {
                "regime": surface.regime,
                "transition_window": surface.transition_window,
                "artifact_path": surface.artifact_path.relative_to(
                    paths.run_dir
                ).as_posix(),
                "accepted_draw_count": accepted_draw_count,
                "zero_acceptance_flag": bool(surface.diagnostics_record["zero_acceptance_flag"]),
                "failure_reason": failure_reason,
            }
        )
        per_regime_results[surface.regime] = {
            "merpt_draws": computation.merpt_draws,
            "cumulative_erpt_draws": computation.cumulative_erpt_draws,
            "cumulative_validity_mask": computation.cumulative_validity_mask,
            "cumulative_thresholds": computation.cumulative_thresholds,
        }

    phase6_status = (
        PHASE6_STATUS_FAILED_REQUIRED_REGIME_EMPTY
        if failure_reasons
        else PHASE6_STATUS_COMPLETED
    )
    failure_reason = None if not failure_reasons else " | ".join(failure_reasons)

    results_payload = {
        **exchange_rate_provenance,
        "phase": "phase6_erpt_engine",
        "run_id": run_id,
        "break_date": str(read_required(config, "model.break_date")),
        "selection_status": selection_status,
        "selected_transition_window": selected_transition_window,
        "phase6_status": phase6_status,
        "failure_reason": failure_reason,
        "report_horizons": list(report_horizons),
        "erpt_assumption_reference": {"path": ERPT_ASSUMPTION_REFERENCE},
        "regime_statuses": regime_statuses,
        "summary_records": summary_records,
        "warnings": warning_records,
        "phase2_warnings": phase2_warnings,
        "phase3_notes": phase3_notes,
    }

    results_json_path = erpt_dir / "erpt_results.json"
    draws_npz_path = erpt_dir / "erpt_draws.npz"
    summary_csv_path = erpt_dir / "erpt_summary_tables.csv"
    warning_csv_path = erpt_dir / "erpt_warning_log.csv"
    summary_md_path = erpt_dir / "erpt_summary.md"

    results_json_path.write_text(
        json.dumps(results_payload, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    np.savez_compressed(
        draws_npz_path,
        report_horizons=np.asarray(report_horizons, dtype=int),
        merpt_pre_break=per_regime_results[REGIME_PRE_BREAK]["merpt_draws"],
        merpt_post_break_selected=per_regime_results[REGIME_POST_BREAK_SELECTED][
            "merpt_draws"
        ],
        cumulative_erpt_pre_break=per_regime_results[REGIME_PRE_BREAK][
            "cumulative_erpt_draws"
        ],
        cumulative_erpt_post_break_selected=per_regime_results[REGIME_POST_BREAK_SELECTED][
            "cumulative_erpt_draws"
        ],
        cumulative_validity_mask_pre_break=per_regime_results[REGIME_PRE_BREAK][
            "cumulative_validity_mask"
        ],
        cumulative_validity_mask_post_break_selected=per_regime_results[
            REGIME_POST_BREAK_SELECTED
        ]["cumulative_validity_mask"],
        cumulative_thresholds_pre_break=per_regime_results[REGIME_PRE_BREAK][
            "cumulative_thresholds"
        ],
        cumulative_thresholds_post_break_selected=per_regime_results[
            REGIME_POST_BREAK_SELECTED
        ]["cumulative_thresholds"],
        metadata_json=np.asarray(
            [
                json.dumps(
                    {
                        **exchange_rate_provenance,
                        "phase": "phase6_erpt_engine",
                        "run_id": run_id,
                        "break_date": str(read_required(config, "model.break_date")),
                        "selected_transition_window": selected_transition_window,
                        "selection_status": selection_status,
                        "phase6_status": phase6_status,
                        "variable_order": list(REQUIRED_VARIABLE_ORDER),
                        "shock_order": list(SHOCK_ORDER),
                        "erpt_assumption_reference": ERPT_ASSUMPTION_REFERENCE,
                    },
                    ensure_ascii=True,
                )
            ]
        ),
    )

    pd.DataFrame(summary_records).to_csv(summary_csv_path, index=False)
    warning_columns = [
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
    ]
    pd.DataFrame(warning_records, columns=warning_columns).to_csv(
        warning_csv_path, index=False
    )

    summary_lines = [
        "# Phase 6 ERPT Summary",
        "",
        "This summary is rendered from the machine-readable Phase 6 ERPT artifacts.",
        "",
        "## Run Surface",
        "- Phase: `phase6_erpt_engine`",
        f"- Break date: `{read_required(config, 'model.break_date')}`",
        f"- Selection status: `{selection_status}`",
        f"- Selected transition window: `{selected_transition_window}`",
        f"- Phase 6 status: `{phase6_status}`",
        f"- Exchange-rate variant: `{exchange_rate_provenance['exchange_rate_variant']}`",
        f"- Exchange-rate source: `{exchange_rate_provenance['exchange_rate_source_column']}`",
        f"- Exchange-rate formula: `{exchange_rate_provenance['exchange_rate_formula']}`",
        (
            "- Positive-`ex` interpretation: "
            f"{exchange_rate_provenance['exchange_rate_positive_direction']}"
        ),
        f"- ERPT assumption provenance: `{ERPT_ASSUMPTION_REFERENCE}`",
        "",
        "## Regime Status",
        "| regime | selected_d | accepted_draw_count | zero_acceptance_flag | failure_reason |",
        "|---|---:|---:|---:|---|",
    ]
    for regime_status in regime_statuses:
        summary_lines.append(
            "| {regime} | {transition_window} | {accepted_draw_count} | "
            "{zero_acceptance_flag} | {failure_reason} |".format(
                regime=regime_status["regime"],
                transition_window=(
                    regime_status["transition_window"]
                    if regime_status["transition_window"] is not None
                    else -1
                ),
                accepted_draw_count=regime_status["accepted_draw_count"],
                zero_acceptance_flag=str(regime_status["zero_acceptance_flag"]).lower(),
                failure_reason=regime_status["failure_reason"] or "",
            )
        )

    summary_lines.extend(
        [
            "",
            "## Summary Records",
            (
                "| regime | horizon | metric_type | point_estimate | interval_lower | "
                "interval_upper | valid_draws_share |"
            ),
            "|---|---:|---|---:|---:|---:|---:|",
        ]
    )
    for record in summary_records:
        summary_lines.append(
            "| {regime} | {horizon} | {metric_type} | {point_estimate} | "
            "{interval_lower} | {interval_upper} | {valid_draws_share:.6f} |".format(
                regime=record["regime"],
                horizon=record["horizon"],
                metric_type=record["metric_type"],
                point_estimate=(
                    "NA"
                    if record["point_estimate"] is None
                    else f"{record['point_estimate']:.6f}"
                ),
                interval_lower=(
                    "NA"
                    if record["interval_lower"] is None
                    else f"{record['interval_lower']:.6f}"
                ),
                interval_upper=(
                    "NA"
                    if record["interval_upper"] is None
                    else f"{record['interval_upper']:.6f}"
                ),
                valid_draws_share=record["valid_draws_share"],
            )
        )

    summary_lines.extend(["", "## Warning Log"])
    if warning_records:
        summary_lines.extend(
            [
                "| warning_code | regime | horizon | affected_draws | total_draws | threshold_value | valid_draws_share |",
                "|---|---|---:|---:|---:|---:|---:|",
            ]
        )
        for warning in warning_records:
            summary_lines.append(
                "| {warning_code} | {regime} | {horizon} | {affected_draws} | "
                "{total_draws} | {threshold_value:.6f} | {valid_draws_share:.6f} |".format(
                    warning_code=warning["warning_code"],
                    regime=warning["regime"],
                    horizon=warning["horizon"],
                    affected_draws=warning["affected_draws"],
                    total_draws=warning["total_draws"],
                    threshold_value=warning["threshold_value"],
                    valid_draws_share=warning["valid_draws_share"],
                )
            )
    else:
        summary_lines.append("- No Phase 6 warnings triggered.")

    summary_lines.extend(["", "## Notes"])
    if failure_reason is not None:
        summary_lines.append(f"- Failure reason: {failure_reason}")
    for warning in phase2_warnings:
        summary_lines.append(f"- Phase 2 warning: {warning}")
    for note in phase3_notes:
        summary_lines.append(f"- Phase 3 note: {note}")
    if failure_reason is None and not phase2_warnings and not phase3_notes:
        summary_lines.append("- No upstream warnings or additional Phase 6 notes recorded.")
    summary_md_path.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")

    return Phase6ERPTResult(
        phase6_status=phase6_status,
        failure_reason=failure_reason,
        selected_transition_window=selected_transition_window,
        artifact_paths={
            "erpt_results_json": results_json_path,
            "erpt_draws_npz": draws_npz_path,
            "erpt_summary_tables_csv": summary_csv_path,
            "erpt_warning_log_csv": warning_csv_path,
            "erpt_summary_md": summary_md_path,
        },
    )
