"""Phase 5 transition-window scoring and selection helpers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd

from aibvar._config import build_exchange_rate_provenance_from_config, read_required
from aibvar.model.bvar import build_var_design_matrix
from aibvar.model.break_link import (
    LOCKED_TRANSITION_WINDOW_CANDIDATES,
    get_transition_window_candidates,
    slice_post_break_candidate,
)
from aibvar.workflow.runtime_paths import RuntimePaths


PHASE3_ADEQUACY_REFERENCE = (
    ".agent/references/Transition_Window_Hard_Ranking_Filter_2026-03-14.md"
)
PHASE5_SCORING_REFERENCE = (
    ".agent/references/Phase5_Transition_Scoring_Assumption_2026-03-15.md"
)
SELECTION_STATUS_SELECTED = "SELECTED"
SELECTION_STATUS_FAILED_NO_RANK_ELIGIBLE = "FAILED_NO_RANK_ELIGIBLE_CANDIDATES"


@dataclass(frozen=True)
class Phase3ReducedFormDrawPayload:
    """Persisted Phase 3 reduced-form candidate draws loaded from disk."""

    coefficient_draws: np.ndarray
    covariance_draws: np.ndarray
    variable_names: tuple[str, ...]
    regressor_labels: tuple[str, ...]
    metadata: dict[str, Any]


@dataclass(frozen=True)
class Phase5SelectionResult:
    """Phase 5 output summary for workflow orchestration."""

    selection_status: str
    selected_transition_window: int | None
    artifact_paths: dict[str, Path]


def _load_json_file(path: Path) -> dict[str, Any]:
    parsed = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return parsed


def _load_phase3_draw_payload(npz_path: Path) -> Phase3ReducedFormDrawPayload:
    with np.load(npz_path, allow_pickle=False) as payload:
        coefficient_draws = np.asarray(payload["coefficient_draws"], dtype=float)
        covariance_draws = np.asarray(payload["covariance_draws"], dtype=float)
        variable_names = tuple(str(value) for value in payload["variable_names"].tolist())
        regressor_labels = tuple(
            str(value) for value in payload["regressor_labels"].tolist()
        )
        metadata = json.loads(str(payload["metadata_json"][0]))

    if coefficient_draws.ndim != 3:
        raise ValueError(f"coefficient_draws must be 3D in payload: {npz_path}")
    if covariance_draws.ndim != 3:
        raise ValueError(f"covariance_draws must be 3D in payload: {npz_path}")
    if coefficient_draws.shape[0] != covariance_draws.shape[0]:
        raise ValueError(f"draw-count mismatch in payload: {npz_path}")
    return Phase3ReducedFormDrawPayload(
        coefficient_draws=coefficient_draws,
        covariance_draws=covariance_draws,
        variable_names=variable_names,
        regressor_labels=regressor_labels,
        metadata=metadata,
    )


def phase5_input_artifacts_complete(
    *, data_dir: Path, models_dir: Path, irf_dir: Path
) -> bool:
    """Check whether the required persisted Phase 5 input artifacts already exist."""
    return (
        (data_dir / "transformed_panel.csv").exists()
        and (models_dir / "transition_window_candidates.json").exists()
        and (models_dir / "post_break_candidate_draws").exists()
        and (irf_dir / "irf_diagnostics.json").exists()
    )


def phase5_artifacts_complete(models_dir: Path) -> bool:
    """Check whether the Phase 5 selection artifacts already exist."""
    return (
        (models_dir / "transition_window_selection.json").exists()
        and (models_dir / "transition_window_selection.md").exists()
    )


def evaluate_candidate_fit_proxy(
    *,
    final_panel: pd.DataFrame,
    config: Mapping[str, Any],
    draw_payload_path: Path,
    transition_window: int,
) -> float:
    """Compute the current-execution posterior-mean mean log-density fit proxy."""
    draw_payload = _load_phase3_draw_payload(draw_payload_path)
    candidate_sample = slice_post_break_candidate(
        final_panel=final_panel,
        config=config,
        transition_window=transition_window,
    )
    lag_order = int(read_required(config, "model.baseline_lag"))
    design = build_var_design_matrix(sample=candidate_sample, lag_order=lag_order)

    coefficient_mean = np.mean(draw_payload.coefficient_draws, axis=0)
    covariance_mean = np.mean(draw_payload.covariance_draws, axis=0)
    covariance_mean = 0.5 * (covariance_mean + covariance_mean.T)
    sign, logdet = np.linalg.slogdet(covariance_mean)
    if sign <= 0.0:
        raise ValueError(
            "Posterior-mean covariance must remain positive definite for Phase 5 scoring."
        )

    residuals = design.response_matrix - (design.design_matrix @ coefficient_mean)
    solved = np.linalg.solve(covariance_mean, residuals.T).T
    quadratic = np.sum(residuals * solved, axis=1)
    variable_count = residuals.shape[1]
    log_density = -0.5 * (
        variable_count * np.log(2.0 * np.pi) + logdet + quadratic
    )
    return float(np.mean(log_density))


def join_phase5_candidate_records(
    *,
    phase3_candidates: list[dict[str, Any]],
    phase4_surfaces: list[dict[str, Any]],
    fit_proxy_by_window: Mapping[int, float],
) -> list[dict[str, Any]]:
    """Join persisted Phase 3 and Phase 4 candidate diagnostics into Phase 5 records."""
    phase4_by_window: dict[int, dict[str, Any]] = {}
    for surface in phase4_surfaces:
        if not isinstance(surface, dict):
            raise ValueError("Phase 4 candidate surfaces must be JSON objects.")
        if surface.get("surface_id") != "post_break_candidate":
            continue
        transition_window = surface.get("transition_window")
        if not isinstance(transition_window, int):
            raise ValueError("Phase 4 candidate surfaces must carry integer d values.")
        if transition_window in phase4_by_window:
            raise ValueError(f"Duplicate Phase 4 diagnostics for d={transition_window}.")
        phase4_by_window[transition_window] = surface

    joined_records: list[dict[str, Any]] = []
    for candidate in phase3_candidates:
        if not isinstance(candidate, dict):
            raise ValueError("Phase 3 candidate records must be JSON objects.")
        transition_window = candidate.get("transition_window")
        if not isinstance(transition_window, int):
            raise ValueError("Phase 3 candidate records must carry integer d values.")

        feasible = bool(candidate.get("feasible"))
        excluded_from_ranking = bool(candidate.get("excluded_from_ranking"))
        rank_eligible = feasible and not excluded_from_ranking
        failure_reason = (
            None if candidate.get("failure_reason") is None else str(candidate["failure_reason"])
        )
        selection_notes: list[str] = []
        sign_acceptance_rate: float | None = None
        conditional_stability_rate: float | None = None
        fully_accepted_draw_count: int | None = None
        no_fully_accepted_structural_draws: bool | None = None
        fit_proxy_value: float | None = None
        rotation_search_summary: dict[str, Any] | None = None
        selected_candidate_quality_summary: dict[str, Any] | None = None
        supplementary_identification_note: str | None = None

        if feasible:
            if transition_window not in phase4_by_window:
                raise ValueError(
                    "Missing Phase 4 diagnostics for feasible transition window "
                    f"d={transition_window}."
                )
            if transition_window not in fit_proxy_by_window:
                raise ValueError(
                    "Missing Phase 5 fit proxy for feasible transition window "
                    f"d={transition_window}."
                )
            surface = phase4_by_window[transition_window]
            sign_acceptance_rate = float(surface["sign_acceptance_rate"])
            conditional_stability_rate = float(
                surface["conditional_stability_pass_rate_given_sign_acceptance"]
            )
            fully_accepted_draw_count = int(surface["fully_accepted_structural_draw_count"])
            no_fully_accepted_structural_draws = bool(surface["zero_acceptance_flag"])
            fit_proxy_value = float(fit_proxy_by_window[transition_window])
            rotation_search_summary = surface.get("rotation_search_summary")
            selected_candidate_quality_summary = surface.get(
                "selected_candidate_quality_summary"
            )
            if selected_candidate_quality_summary is not None:
                supplementary_identification_note = (
                    "NON_AUTHORITATIVE_PHASE4_IDENTIFICATION_QUALITY"
                )
            if int(surface["sign_accepted_draw_count"]) == 0:
                conditional_stability_rate = 0.0
                selection_notes.append(
                    "PHASE5_CONDITIONAL_STABILITY_FORCED_ZERO: no accepted sign draws."
                )

        joined_records.append(
            {
                "transition_window": transition_window,
                "feasible": feasible,
                "adequacy_status": str(candidate["adequacy_status"]),
                "adequacy_threshold_rule": str(candidate["adequacy_threshold_rule"]),
                "excluded_from_ranking": excluded_from_ranking,
                "rank_eligible": rank_eligible,
                "fit_proxy_value": fit_proxy_value,
                "sign_acceptance_rate": sign_acceptance_rate,
                "conditional_stability_pass_rate_given_sign_acceptance": conditional_stability_rate,
                "fully_accepted_structural_draw_count": fully_accepted_draw_count,
                "no_fully_accepted_structural_draws": no_fully_accepted_structural_draws,
                "z_pred": None,
                "z_sign": None,
                "z_stab": None,
                "composite_score": None,
                "rank": None,
                "selected": False,
                "selection_note": " | ".join(selection_notes) if selection_notes else None,
                "failure_reason": failure_reason,
                "candidate_start_date": candidate.get("candidate_start_date"),
                "candidate_end_date": candidate.get("candidate_end_date"),
                "raw_post_break_rows": int(candidate["raw_post_break_rows"]),
                "effective_rows_after_lags": int(candidate["effective_rows_after_lags"]),
                "regressors_per_equation": int(candidate["regressors_per_equation"]),
                "rotation_search_summary": rotation_search_summary,
                "selected_candidate_quality_summary": selected_candidate_quality_summary,
                "supplementary_identification_note": supplementary_identification_note,
                "shadow_score": None,
                "shadow_rank": None,
            }
        )

    unexpected_phase4_windows = sorted(
        window
        for window in phase4_by_window
        if window not in {int(candidate["transition_window"]) for candidate in phase3_candidates}
    )
    if unexpected_phase4_windows:
        raise ValueError(
            "Phase 4 diagnostics contain unexpected transition windows: "
            f"{unexpected_phase4_windows}"
        )
    return joined_records


def score_transition_window_candidates(
    candidate_records: list[dict[str, Any]],
) -> dict[str, Any]:
    """Apply the locked Phase 5 equal-weight standardized scoring rule."""
    if not candidate_records:
        raise ValueError("Phase 5 requires at least one candidate record.")

    scored_records = [dict(record) for record in candidate_records]
    eligible_records = [record for record in scored_records if bool(record["rank_eligible"])]
    feasible_records = [record for record in scored_records if bool(record["feasible"])]

    standardization = {
        "rank_eligible_transition_windows": [
            int(record["transition_window"]) for record in eligible_records
        ],
        "component_statistics": {},
        "zero_variance_components": [],
        "null_score_behavior": (
            "No rank-eligible standardization baseline exists; z-scores and composite "
            "scores remain null for all candidates."
        ),
        "tie_break_rule": "Smaller transition window d wins exact composite-score ties.",
    }

    if not eligible_records:
        return {
            "selection_status": SELECTION_STATUS_FAILED_NO_RANK_ELIGIBLE,
            "selection_failure_reason": (
                "No feasible Phase 3 candidates remain eligible for ranking after applying "
                "persisted adequacy metadata."
            ),
            "selected_transition_window": None,
            "standardization": standardization,
            "supplementary_identification_diagnostics": {
                "non_authoritative": True,
                "shadow_ranking_rule": (
                    "Rank-eligible candidates are shadow-ranked by the Phase 4 mean selected-"
                    "candidate score; this never affects the official selection."
                ),
                "shadow_ranked_transition_windows": [],
            },
            "candidates": scored_records,
        }

    component_map = {
        "z_pred": "fit_proxy_value",
        "z_sign": "sign_acceptance_rate",
        "z_stab": "conditional_stability_pass_rate_given_sign_acceptance",
    }
    for score_field, raw_field in component_map.items():
        eligible_values = np.asarray(
            [float(record[raw_field]) for record in eligible_records], dtype=float
        )
        component_mean = float(np.mean(eligible_values))
        component_std = float(np.std(eligible_values, ddof=0))
        standardization["component_statistics"][score_field] = {
            "raw_field": raw_field,
            "mean": component_mean,
            "std": component_std,
        }
        if component_std == 0.0:
            standardization["zero_variance_components"].append(score_field)
            for record in feasible_records:
                record[score_field] = 0.0
            continue
        for record in feasible_records:
            record[score_field] = (
                float(record[raw_field]) - component_mean
            ) / component_std

    for record in feasible_records:
        record["composite_score"] = (
            float(record["z_pred"]) + float(record["z_sign"]) + float(record["z_stab"])
        ) / 3.0

    ranked_records = sorted(
        eligible_records,
        key=lambda record: (-float(record["composite_score"]), int(record["transition_window"])),
    )
    for rank, record in enumerate(ranked_records, start=1):
        record["rank"] = rank

    selected_record = ranked_records[0]
    selected_record["selected"] = True
    shadow_ranked_records = sorted(
        [
            record
            for record in eligible_records
            if isinstance(record.get("selected_candidate_quality_summary"), dict)
            and isinstance(record["selected_candidate_quality_summary"].get("selection_score"), dict)
            and record["selected_candidate_quality_summary"]["selection_score"].get("mean")
            is not None
        ],
        key=lambda record: (
            -float(record["selected_candidate_quality_summary"]["selection_score"]["mean"]),
            int(record["transition_window"]),
        ),
    )
    for rank, record in enumerate(shadow_ranked_records, start=1):
        record["shadow_score"] = float(
            record["selected_candidate_quality_summary"]["selection_score"]["mean"]
        )
        record["shadow_rank"] = rank
    return {
        "selection_status": SELECTION_STATUS_SELECTED,
        "selection_failure_reason": None,
        "selected_transition_window": int(selected_record["transition_window"]),
        "standardization": standardization,
        "supplementary_identification_diagnostics": {
            "non_authoritative": True,
            "shadow_ranking_rule": (
                "Rank-eligible candidates are shadow-ranked by the Phase 4 mean selected-"
                "candidate score; this never affects the official selection."
            ),
            "shadow_ranked_transition_windows": [
                int(record["transition_window"]) for record in shadow_ranked_records
            ],
        },
        "candidates": scored_records,
    }


def write_phase5_artifacts(
    *,
    config: Mapping[str, Any],
    paths: RuntimePaths,
    run_id: str,
    phase2_warnings: list[str],
    phase3_notes: list[str],
) -> Phase5SelectionResult:
    """Materialize Phase 5 selection artifacts from persisted upstream surfaces."""
    data_dir = paths.run_artifact_dirs["data"]
    models_dir = paths.run_artifact_dirs["models"]
    irf_dir = paths.run_artifact_dirs["irf"]
    if not phase5_input_artifacts_complete(
        data_dir=data_dir, models_dir=models_dir, irf_dir=irf_dir
    ):
        raise FileNotFoundError("Phase 5 requires persisted Phase 2-4 input artifacts.")
    exchange_rate_provenance = build_exchange_rate_provenance_from_config(config)

    expected_candidates = get_transition_window_candidates(config)
    if expected_candidates != LOCKED_TRANSITION_WINDOW_CANDIDATES:
        raise ValueError(
            "Phase 5 requires the locked transition-window candidate set "
            f"{list(LOCKED_TRANSITION_WINDOW_CANDIDATES)}."
        )

    transition_payload = _load_json_file(models_dir / "transition_window_candidates.json")
    phase3_candidates = transition_payload.get("candidates")
    if not isinstance(phase3_candidates, list):
        raise ValueError("transition_window_candidates.json must contain a candidate list.")
    candidate_set = tuple(int(value) for value in transition_payload["candidate_set"])
    if candidate_set != expected_candidates:
        raise ValueError(
            "Phase 5 requires the persisted candidate set to match the locked config."
        )

    transformed_panel = pd.read_csv(data_dir / "transformed_panel.csv", parse_dates=["date"])
    if list(transformed_panel.columns) != ["date", "pi", "i", "y", "ex"]:
        raise ValueError(
            "Phase 5 requires transformed_panel.csv columns ['date', 'pi', 'i', 'y', 'ex']."
        )

    fit_proxy_by_window: dict[int, float] = {}
    for candidate in phase3_candidates:
        if not isinstance(candidate, dict):
            raise ValueError("Phase 3 candidate records must be JSON objects.")
        if not bool(candidate.get("feasible")):
            continue
        transition_window = int(candidate["transition_window"])
        draw_payload_path = (
            models_dir / "post_break_candidate_draws" / f"d_{transition_window}.npz"
        )
        if not draw_payload_path.exists():
            raise FileNotFoundError(
                "Missing Phase 3 draw payload for feasible transition window "
                f"d={transition_window}."
            )
        fit_proxy_by_window[transition_window] = evaluate_candidate_fit_proxy(
            final_panel=transformed_panel,
            config=config,
            draw_payload_path=draw_payload_path,
            transition_window=transition_window,
        )

    irf_diagnostics = _load_json_file(irf_dir / "irf_diagnostics.json")
    phase4_surfaces = irf_diagnostics.get("surfaces")
    if not isinstance(phase4_surfaces, list):
        raise ValueError("irf_diagnostics.json must contain a surfaces list.")

    candidate_records = join_phase5_candidate_records(
        phase3_candidates=phase3_candidates,
        phase4_surfaces=phase4_surfaces,
        fit_proxy_by_window=fit_proxy_by_window,
    )
    if [record["transition_window"] for record in candidate_records] != list(expected_candidates):
        raise ValueError("Phase 5 candidate ordering must remain locked.")

    scoring_payload = score_transition_window_candidates(candidate_records)
    selection_payload = {
        **exchange_rate_provenance,
        "phase": "phase5_transition_window_selection",
        "run_id": run_id,
        "break_date": str(read_required(config, "model.break_date")),
        "lag_order": int(read_required(config, "model.baseline_lag")),
        "candidate_set": list(expected_candidates),
        "selection_status": scoring_payload["selection_status"],
        "selection_failure_reason": scoring_payload["selection_failure_reason"],
        "selected_transition_window": scoring_payload["selected_transition_window"],
        "selection_assumption_reference": {"path": PHASE5_SCORING_REFERENCE},
        "adequacy_reference": {"path": PHASE3_ADEQUACY_REFERENCE},
        "phase2_warnings": phase2_warnings,
        "phase3_notes": phase3_notes,
        "standardization": scoring_payload["standardization"],
        "supplementary_identification_diagnostics": scoring_payload[
            "supplementary_identification_diagnostics"
        ],
        "candidates": scoring_payload["candidates"],
    }

    selection_json_path = models_dir / "transition_window_selection.json"
    selection_md_path = models_dir / "transition_window_selection.md"
    selection_json_path.write_text(
        json.dumps(selection_payload, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )

    summary_lines = [
        "# Phase 5 Transition Window Selection",
        "",
        "This summary is rendered from the machine-readable Phase 5 selection artifact.",
        "",
        "## Run Surface",
        "- Phase: `phase5_transition_window_selection`",
        f"- Break date: `{selection_payload['break_date']}`",
        f"- Lag order: `{selection_payload['lag_order']}`",
        f"- Candidate set: `{', '.join(str(value) for value in selection_payload['candidate_set'])}`",
        f"- Selection status: `{selection_payload['selection_status']}`",
        f"- Selected transition window: `{selection_payload['selected_transition_window']}`",
        f"- Exchange-rate variant: `{exchange_rate_provenance['exchange_rate_variant']}`",
        f"- Exchange-rate source: `{exchange_rate_provenance['exchange_rate_source_column']}`",
        f"- Exchange-rate formula: `{exchange_rate_provenance['exchange_rate_formula']}`",
        (
            "- Positive-`ex` interpretation: "
            f"{exchange_rate_provenance['exchange_rate_positive_direction']}"
        ),
        f"- Scoring assumption provenance: `{PHASE5_SCORING_REFERENCE}`",
        f"- Candidate adequacy provenance: `{PHASE3_ADEQUACY_REFERENCE}`",
        "",
        "## Ranked Candidates",
        (
            "| d | feasible | adequacy_status | excluded_from_ranking | rank_eligible | "
            "fit_proxy | sign_rate | stability_rate | z_pred | z_sign | z_stab | "
            "composite_score | rank | selected | failure_reason | selection_note |"
        ),
        "|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for candidate in selection_payload["candidates"]:
        summary_lines.append(
            "| {transition_window} | {feasible} | {adequacy_status} | "
            "{excluded_from_ranking} | {rank_eligible} | {fit_proxy_value} | "
            "{sign_acceptance_rate} | {conditional_stability_pass_rate_given_sign_acceptance} | "
            "{z_pred} | {z_sign} | {z_stab} | {composite_score} | {rank} | "
            "{selected} | {failure_reason} | {selection_note} |".format(
                transition_window=candidate["transition_window"],
                feasible=str(candidate["feasible"]).lower(),
                adequacy_status=candidate["adequacy_status"],
                excluded_from_ranking=str(candidate["excluded_from_ranking"]).lower(),
                rank_eligible=str(candidate["rank_eligible"]).lower(),
                fit_proxy_value=(
                    "NA"
                    if candidate["fit_proxy_value"] is None
                    else f"{candidate['fit_proxy_value']:.6f}"
                ),
                sign_acceptance_rate=(
                    "NA"
                    if candidate["sign_acceptance_rate"] is None
                    else f"{candidate['sign_acceptance_rate']:.6f}"
                ),
                conditional_stability_pass_rate_given_sign_acceptance=(
                    "NA"
                    if candidate[
                        "conditional_stability_pass_rate_given_sign_acceptance"
                    ]
                    is None
                    else (
                        f"{candidate['conditional_stability_pass_rate_given_sign_acceptance']:.6f}"
                    )
                ),
                z_pred=(
                    "NA" if candidate["z_pred"] is None else f"{candidate['z_pred']:.6f}"
                ),
                z_sign=(
                    "NA" if candidate["z_sign"] is None else f"{candidate['z_sign']:.6f}"
                ),
                z_stab=(
                    "NA" if candidate["z_stab"] is None else f"{candidate['z_stab']:.6f}"
                ),
                composite_score=(
                    "NA"
                    if candidate["composite_score"] is None
                    else f"{candidate['composite_score']:.6f}"
                ),
                rank="NA" if candidate["rank"] is None else candidate["rank"],
                selected=str(candidate["selected"]).lower(),
                failure_reason=candidate["failure_reason"] or "",
                selection_note=candidate["selection_note"] or "",
            )
        )
    summary_lines.extend(
        [
            "",
            "## Supplementary Identification Context",
            "- This section is non-authoritative and cannot change the official selected `d`.",
            (
                "| d | rank_eligible | mean_admissible_candidates | shadow_score | "
                "shadow_rank | fx_to_ex_mean | demand_to_y_mean | fx_to_y_mean | "
                "demand_to_ex_mean | note |"
            ),
            "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        ]
    )
    for candidate in selection_payload["candidates"]:
        rotation_search_summary = candidate.get("rotation_search_summary") or {}
        quality_summary = candidate.get("selected_candidate_quality_summary") or {}
        summary_lines.append(
            "| {transition_window} | {rank_eligible} | {mean_admissible} | "
            "{shadow_score} | {shadow_rank} | {fx_to_ex_mean} | {demand_to_y_mean} | "
            "{fx_to_y_mean} | {demand_to_ex_mean} | {note} |".format(
                transition_window=candidate["transition_window"],
                rank_eligible=str(candidate["rank_eligible"]).lower(),
                mean_admissible=(
                    "NA"
                    if not rotation_search_summary
                    else (
                        f"{rotation_search_summary.get('mean_admissible_candidates_per_sign_accepted_draw', 0.0):.6f}"
                    )
                ),
                shadow_score=(
                    "NA"
                    if candidate["shadow_score"] is None
                    else f"{candidate['shadow_score']:.6f}"
                ),
                shadow_rank="NA"
                if candidate["shadow_rank"] is None
                else candidate["shadow_rank"],
                fx_to_ex_mean=(
                    "NA"
                    if quality_summary.get("fx_to_ex_share") is None
                    else f"{quality_summary['fx_to_ex_share']['mean']:.6f}"
                ),
                demand_to_y_mean=(
                    "NA"
                    if quality_summary.get("demand_to_y_share") is None
                    else f"{quality_summary['demand_to_y_share']['mean']:.6f}"
                ),
                fx_to_y_mean=(
                    "NA"
                    if quality_summary.get("fx_to_y_share") is None
                    else f"{quality_summary['fx_to_y_share']['mean']:.6f}"
                ),
                demand_to_ex_mean=(
                    "NA"
                    if quality_summary.get("demand_to_ex_share") is None
                    else f"{quality_summary['demand_to_ex_share']['mean']:.6f}"
                ),
                note=candidate.get("supplementary_identification_note") or "",
            )
        )
    summary_lines.extend(["", "## Notes"])
    if selection_payload["selection_failure_reason"] is not None:
        summary_lines.append(f"- Selection failure: {selection_payload['selection_failure_reason']}")
    zero_variance_components = selection_payload["standardization"][
        "zero_variance_components"
    ]
    if zero_variance_components:
        summary_lines.append(
            "- Zero-variance z-score fallback applied to: "
            + ", ".join(zero_variance_components)
        )
    for warning in phase2_warnings:
        summary_lines.append(f"- Phase 2 warning: {warning}")
    for note in phase3_notes:
        summary_lines.append(f"- Phase 3 note: {note}")
    if (
        selection_payload["selection_failure_reason"] is None
        and not zero_variance_components
        and not phase2_warnings
        and not phase3_notes
    ):
        summary_lines.append("- No additional selection notes recorded.")
    selection_md_path.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")

    return Phase5SelectionResult(
        selection_status=str(selection_payload["selection_status"]),
        selected_transition_window=selection_payload["selected_transition_window"],
        artifact_paths={
            "transition_window_selection_json": selection_json_path,
            "transition_window_selection_md": selection_md_path,
        },
    )
