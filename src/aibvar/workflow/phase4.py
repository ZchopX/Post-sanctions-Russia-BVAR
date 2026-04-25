"""Phase 4 artifact-first structural workflow helpers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from aibvar._config import build_exchange_rate_provenance_from_config, read_required
from aibvar.structural import (
    FEVD_DOMINANCE_HORIZON,
    REQUIRED_VARIABLE_ORDER,
    SHOCK_ORDER,
    evaluate_irf_stability,
    generate_structural_irfs,
    identify_structural_impact,
    select_structural_rotation_for_draw as _select_structural_rotation_for_draw,
)
from aibvar.workflow.runtime_paths import RuntimePaths


PHASE3_ADEQUACY_REFERENCE = (
    ".agent/references/Transition_Window_Hard_Ranking_Filter_2026-03-14.md"
)
PHASE4_SEARCH_REFINEMENT_REFERENCE = (
    ".agent/references/Phase4_Search_Refinement_Assumption_2026-04-14.md"
)


@dataclass(frozen=True)
class Phase3DrawPayload:
    """Persisted Phase 3 reduced-form draws loaded from disk."""

    coefficient_draws: np.ndarray
    covariance_draws: np.ndarray
    variable_names: tuple[str, ...]
    regressor_labels: tuple[str, ...]
    metadata: dict[str, Any]


@dataclass(frozen=True)
class StructuralSurfaceInput:
    """Reduced-form draw surface accepted by the shared structural processor."""

    coefficient_draws: np.ndarray
    covariance_draws: np.ndarray
    variable_names: tuple[str, ...]


@dataclass(frozen=True)
class StructuralSurfaceResult:
    """Phase 4 structural outputs for one baseline or candidate surface."""

    diagnostics_record: dict[str, Any]
    accepted_irfs: np.ndarray
    payload_metadata: dict[str, Any]


def _summary_stats(values: list[float]) -> dict[str, float] | None:
    if not values:
        return None
    return {
        "mean": float(np.mean(values)),
        "min": float(np.min(values)),
        "max": float(np.max(values)),
    }


def select_structural_rotation_for_draw(
    *,
    coefficient_matrix: np.ndarray,
    lag_order: int,
    horizon: int,
    search_result: Any,
) -> Any:
    """Phase 4 wrapper that preserves the local monkeypatch seam used by tests."""
    return _select_structural_rotation_for_draw(
        coefficient_matrix=coefficient_matrix,
        lag_order=lag_order,
        horizon=horizon,
        search_result=search_result,
        generate_irfs_fn=generate_structural_irfs,
        evaluate_stability_fn=evaluate_irf_stability,
    )


def _load_json_file(path: Path) -> dict[str, Any]:
    parsed = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return parsed


def phase3_artifacts_complete(models_dir: Path) -> bool:
    """Check whether the required Phase 3 machine-readable surface exists."""
    transition_candidates_path = models_dir / "transition_window_candidates.json"
    pre_break_draws_path = models_dir / "pre_break_posterior_draws.npz"
    candidate_draw_dir = models_dir / "post_break_candidate_draws"
    if not transition_candidates_path.exists() or not pre_break_draws_path.exists():
        return False

    transition_payload = _load_json_file(transition_candidates_path)
    candidates = transition_payload.get("candidates")
    if not isinstance(candidates, list):
        return False
    for candidate in candidates:
        if not isinstance(candidate, dict):
            return False
        if not candidate.get("feasible", False):
            continue
        transition_window = candidate.get("transition_window")
        if not isinstance(transition_window, int):
            return False
        if not (candidate_draw_dir / f"d_{transition_window}.npz").exists():
            return False
    return True


def load_existing_upstream_context(paths: RuntimePaths) -> tuple[list[str], list[str]]:
    """Load persisted Phase 2 warnings and Phase 3 notes for Phase 4 metadata."""
    phase2_warnings: list[str] = []
    phase3_notes: list[str] = []
    if paths.run_metadata_path.exists():
        metadata = _load_json_file(paths.run_metadata_path)
        raw_phase2_warnings = metadata.get("phase2_warnings", [])
        if isinstance(raw_phase2_warnings, list):
            phase2_warnings = [str(item) for item in raw_phase2_warnings]
        raw_phase3_notes = metadata.get("phase3_notes", [])
        if isinstance(raw_phase3_notes, list):
            phase3_notes = [str(item) for item in raw_phase3_notes]

    if not phase2_warnings:
        raw_metadata_path = paths.run_artifact_dirs["data"] / "raw_snapshot_metadata.json"
        if raw_metadata_path.exists():
            raw_metadata = _load_json_file(raw_metadata_path)
            raw_warnings = raw_metadata.get("warnings", [])
            if isinstance(raw_warnings, list):
                phase2_warnings = [str(item) for item in raw_warnings]
    return phase2_warnings, phase3_notes


def _load_phase3_draw_payload(npz_path: Path) -> Phase3DrawPayload:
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
    return Phase3DrawPayload(
        coefficient_draws=coefficient_draws,
        covariance_draws=covariance_draws,
        variable_names=variable_names,
        regressor_labels=regressor_labels,
        metadata=metadata,
    )


def _stable_draw_seed(
    *, base_seed: int, surface_id: str, transition_window: int | None, draw_index: int
) -> int:
    surface_code = 1 if surface_id == "pre_break" else 2
    transition_code = 0 if transition_window is None else transition_window + 1
    seed_sequence = np.random.SeedSequence(
        [base_seed, surface_code, transition_code, draw_index]
    )
    return int(seed_sequence.generate_state(1, dtype=np.uint32)[0])


def _process_structural_surface(
    *,
    draw_payload: StructuralSurfaceInput,
    config: Mapping[str, Any],
    run_id: str,
    surface_id: str,
    transition_window: int | None,
    adequacy_status: str | None,
    adequacy_threshold_rule: str | None,
    excluded_from_ranking: bool | None,
    phase_name: str = "phase4_identification_irfs",
) -> StructuralSurfaceResult:
    if draw_payload.variable_names != REQUIRED_VARIABLE_ORDER:
        raise ValueError(
            "Phase 4 requires Phase 3 draw payload variable order "
            f"{list(REQUIRED_VARIABLE_ORDER)}."
        )

    lag_order = int(read_required(config, "model.baseline_lag"))
    horizon = int(read_required(config, "structural.irf_horizon"))
    max_attempts = int(read_required(config, "structural.max_rotation_attempts_per_draw"))
    base_seed = int(read_required(config, "random.seed"))
    break_date = str(read_required(config, "model.break_date"))
    reduced_form_draw_count = int(draw_payload.coefficient_draws.shape[0])
    exchange_rate_provenance = build_exchange_rate_provenance_from_config(config)

    accepted_irf_paths: list[np.ndarray] = []
    sign_accepted_draw_count = 0
    stability_pass_draw_count = 0
    sign_rejected_draw_count = 0
    stability_rejected_draw_count = 0
    attempts_used_values: list[float] = []
    admissible_candidate_counts: list[float] = []
    stable_candidate_counts: list[float] = []
    selected_candidate_scores: list[float] = []
    selected_candidate_own_target_sums: list[float] = []
    selected_candidate_primary_penalties: list[float] = []
    selected_candidate_secondary_penalties: list[float] = []
    selected_candidate_fx_to_ex_shares: list[float] = []
    selected_candidate_demand_to_y_shares: list[float] = []
    selected_candidate_fx_to_y_shares: list[float] = []
    selected_candidate_demand_to_ex_shares: list[float] = []
    selected_candidate_fx_demand_gaps: list[float] = []
    refinement_attempted_draw_count = 0
    selected_from_refinement_draw_count = 0

    for draw_index in range(reduced_form_draw_count):
        search_result = identify_structural_impact(
            covariance_matrix=draw_payload.covariance_draws[draw_index],
            variable_names=draw_payload.variable_names,
            seed=_stable_draw_seed(
                base_seed=base_seed,
                surface_id=surface_id,
                transition_window=transition_window,
                draw_index=draw_index,
            ),
            max_attempts=max_attempts,
        )
        attempts_used_values.append(float(search_result.attempts_used))
        admissible_candidate_counts.append(float(search_result.admissible_candidate_count))
        if search_result.refinement_attempted:
            refinement_attempted_draw_count += 1

        if not search_result.accepted or (
            search_result.impact_matrix is None
            and len(search_result.admissible_candidates) == 0
        ):
            sign_rejected_draw_count += 1
            continue

        sign_accepted_draw_count += 1
        selection_result = select_structural_rotation_for_draw(
            coefficient_matrix=draw_payload.coefficient_draws[draw_index],
            lag_order=lag_order,
            horizon=horizon,
            search_result=search_result,
        )
        stable_candidate_counts.append(float(selection_result.stable_candidate_count))
        if selection_result.selected_irfs is None or selection_result.selected_candidate is None:
            stability_rejected_draw_count += 1
            continue

        stability_pass_draw_count += 1
        accepted_irf_paths.append(selection_result.selected_irfs)
        selected_score = selection_result.selected_candidate.score
        if selected_score is not None:
            selected_candidate_scores.append(float(selected_score.score))
            selected_candidate_own_target_sums.append(
                float(selected_score.own_target_share_sum)
            )
            selected_candidate_primary_penalties.append(
                float(selected_score.primary_cross_loading_penalty)
            )
            selected_candidate_secondary_penalties.append(
                float(selected_score.secondary_cross_loading_penalty)
            )
            selected_candidate_fx_to_ex_shares.append(
                float(selected_score.target_shares["fx_to_ex"])
            )
            selected_candidate_demand_to_y_shares.append(
                float(selected_score.target_shares["demand_to_y"])
            )
            selected_candidate_fx_to_y_shares.append(
                float(selected_score.penalty_shares["fx_to_y"])
            )
            selected_candidate_demand_to_ex_shares.append(
                float(selected_score.penalty_shares["demand_to_ex"])
            )
            selected_candidate_fx_demand_gaps.append(
                float(selected_score.fx_demand_separation_gap)
            )
        if selection_result.selected_candidate.candidate.search_stage == "refinement":
            selected_from_refinement_draw_count += 1

    if accepted_irf_paths:
        accepted_irfs = np.stack(accepted_irf_paths, axis=0)
    else:
        accepted_irfs = np.empty(
            (0, horizon + 1, len(REQUIRED_VARIABLE_ORDER), len(SHOCK_ORDER)),
            dtype=float,
        )

    sign_acceptance_rate = (
        sign_accepted_draw_count / reduced_form_draw_count if reduced_form_draw_count else 0.0
    )
    stability_pass_rate = (
        stability_pass_draw_count / reduced_form_draw_count
        if reduced_form_draw_count
        else 0.0
    )
    conditional_stability_pass_rate = (
        stability_pass_draw_count / sign_accepted_draw_count
        if sign_accepted_draw_count
        else 0.0
    )
    selected_candidate_quality_summary = None
    if selected_candidate_scores:
        selected_candidate_quality_summary = {
            "selection_score": _summary_stats(selected_candidate_scores),
            "own_target_share_sum": _summary_stats(selected_candidate_own_target_sums),
            "primary_cross_loading_penalty": _summary_stats(
                selected_candidate_primary_penalties
            ),
            "secondary_cross_loading_penalty": _summary_stats(
                selected_candidate_secondary_penalties
            ),
            "fx_to_ex_share": _summary_stats(selected_candidate_fx_to_ex_shares),
            "demand_to_y_share": _summary_stats(selected_candidate_demand_to_y_shares),
            "fx_to_y_share": _summary_stats(selected_candidate_fx_to_y_shares),
            "demand_to_ex_share": _summary_stats(selected_candidate_demand_to_ex_shares),
            "fx_demand_separation_gap": _summary_stats(
                selected_candidate_fx_demand_gaps
            ),
        }
    diagnostics_record = {
        "surface_id": surface_id,
        "transition_window": transition_window,
        "reduced_form_draw_count": reduced_form_draw_count,
        "sign_accepted_draw_count": sign_accepted_draw_count,
        "sign_acceptance_rate": sign_acceptance_rate,
        "stability_pass_draw_count": stability_pass_draw_count,
        "stability_pass_rate": stability_pass_rate,
        "conditional_stability_pass_rate_given_sign_acceptance": conditional_stability_pass_rate,
        "fully_accepted_structural_draw_count": stability_pass_draw_count,
        "sign_rejected_draw_count": sign_rejected_draw_count,
        "stability_rejected_draw_count": stability_rejected_draw_count,
        "zero_acceptance_flag": stability_pass_draw_count == 0,
        "adequacy_status": adequacy_status,
        "adequacy_threshold_rule": adequacy_threshold_rule,
        "excluded_from_ranking": excluded_from_ranking,
        "rotation_search_summary": {
            "mean_attempts_used": float(np.mean(attempts_used_values))
            if attempts_used_values
            else 0.0,
            "admissible_candidate_total": int(sum(admissible_candidate_counts)),
            "stable_candidate_total": int(sum(stable_candidate_counts)),
            "mean_admissible_candidates_per_draw": float(
                np.mean(admissible_candidate_counts)
            )
            if admissible_candidate_counts
            else 0.0,
            "mean_admissible_candidates_per_sign_accepted_draw": (
                float(sum(admissible_candidate_counts) / sign_accepted_draw_count)
                if sign_accepted_draw_count
                else 0.0
            ),
            "mean_stable_candidates_per_sign_accepted_draw": (
                float(sum(stable_candidate_counts) / sign_accepted_draw_count)
                if sign_accepted_draw_count
                else 0.0
            ),
            "refinement_attempted_draw_count": refinement_attempted_draw_count,
            "selected_from_refinement_draw_count": selected_from_refinement_draw_count,
        },
        "selected_candidate_quality_summary": selected_candidate_quality_summary,
        "rotation_selection_rule": (
            "Best admissible-and-stable candidate by FEVD own-share rewards minus "
            "cross-loading penalties."
        ),
        "rotation_selection_tie_break_rule": (
            "Higher selection score wins; exact ties break by smaller admissible "
            "search_rank and then earlier attempt_index."
        ),
    }
    payload_metadata = {
        **exchange_rate_provenance,
        "run_id": run_id,
        "phase": phase_name,
        "surface_id": surface_id,
        "transition_window": transition_window,
        "lag_order": lag_order,
        "variable_order": list(draw_payload.variable_names),
        "shock_order": list(SHOCK_ORDER),
        "break_date": break_date,
        "seed": base_seed,
        "irf_horizon": horizon,
        "max_rotation_attempts_per_draw": max_attempts,
        "reduced_form_draw_count": reduced_form_draw_count,
        "fully_accepted_structural_draw_count": stability_pass_draw_count,
        "sign_search_assumption_reference": {
            "path": PHASE4_SEARCH_REFINEMENT_REFERENCE,
            "attempt_budget_per_draw": max_attempts,
            "candidate_cap_per_draw": int(min(max_attempts, 8)),
            "refinement_budget_per_draw": int(min(6, max_attempts // 3)),
        },
        "rotation_selection": {
            "fevd_horizon": FEVD_DOMINANCE_HORIZON,
            "objective": (
                "Reward locked own-variable FEVD shares and penalize fx->y plus "
                "demand->ex cross-loading."
            ),
            "tie_break_rule": (
                "Higher selection score wins; exact ties break by smaller admissible "
                "search_rank and then earlier attempt_index."
            ),
        },
    }
    return StructuralSurfaceResult(
        diagnostics_record=diagnostics_record,
        accepted_irfs=accepted_irfs,
        payload_metadata=payload_metadata,
    )


def process_structural_surface(
    *,
    draw_payload: StructuralSurfaceInput,
    config: Mapping[str, Any],
    run_id: str,
    surface_id: str,
    transition_window: int | None,
    adequacy_status: str | None,
    adequacy_threshold_rule: str | None,
    excluded_from_ranking: bool | None,
    phase_name: str = "phase4_identification_irfs",
) -> StructuralSurfaceResult:
    """Process one reduced-form draw surface into accepted structural IRFs."""
    return _process_structural_surface(
        draw_payload=draw_payload,
        config=config,
        run_id=run_id,
        surface_id=surface_id,
        transition_window=transition_window,
        adequacy_status=adequacy_status,
        adequacy_threshold_rule=adequacy_threshold_rule,
        excluded_from_ranking=excluded_from_ranking,
        phase_name=phase_name,
    )


def _write_structural_irf_payload(path: Path, surface_result: StructuralSurfaceResult) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        path,
        accepted_irfs=surface_result.accepted_irfs,
        horizons=np.arange(surface_result.accepted_irfs.shape[1], dtype=int),
        variable_names=np.asarray(REQUIRED_VARIABLE_ORDER),
        shock_names=np.asarray(SHOCK_ORDER),
        metadata_json=np.asarray(
            [json.dumps(surface_result.payload_metadata, ensure_ascii=True)]
        ),
    )


def write_phase4_artifacts(
    *,
    config: Mapping[str, Any],
    paths: RuntimePaths,
    run_id: str,
    phase2_warnings: list[str],
    phase3_notes: list[str],
) -> None:
    """Materialize Phase 4 structural diagnostics and accepted-IRF payloads."""
    irf_dir = paths.run_artifact_dirs["irf"]
    models_dir = paths.run_artifact_dirs["models"]
    exchange_rate_provenance = build_exchange_rate_provenance_from_config(config)
    transition_payload = _load_json_file(models_dir / "transition_window_candidates.json")
    pre_break_payload = _load_phase3_draw_payload(models_dir / "pre_break_posterior_draws.npz")

    surfaces: list[dict[str, Any]] = []
    pre_break_result = _process_structural_surface(
        draw_payload=pre_break_payload,
        config=config,
        run_id=run_id,
        surface_id="pre_break",
        transition_window=None,
        adequacy_status=None,
        adequacy_threshold_rule=None,
        excluded_from_ranking=None,
    )
    _write_structural_irf_payload(irf_dir / "pre_break_structural_irfs.npz", pre_break_result)
    surfaces.append(
        {
            **pre_break_result.diagnostics_record,
            "artifact_path": "pre_break_structural_irfs.npz",
        }
    )

    candidate_output_dir = irf_dir / "post_break_candidate_irfs"
    candidates = transition_payload.get("candidates", [])
    if not isinstance(candidates, list):
        raise ValueError("transition_window_candidates.json must contain a list of candidates.")
    for candidate in candidates:
        if not isinstance(candidate, dict):
            raise ValueError("Each transition-window candidate must be a JSON object.")
        if not candidate.get("feasible", False):
            continue

        transition_window = candidate.get("transition_window")
        if not isinstance(transition_window, int):
            raise ValueError("Feasible transition-window candidate must include integer d.")
        candidate_payload = _load_phase3_draw_payload(
            models_dir / "post_break_candidate_draws" / f"d_{transition_window}.npz"
        )
        candidate_result = _process_structural_surface(
            draw_payload=candidate_payload,
            config=config,
            run_id=run_id,
            surface_id="post_break_candidate",
            transition_window=transition_window,
            adequacy_status=(
                None
                if candidate.get("adequacy_status") is None
                else str(candidate.get("adequacy_status"))
            ),
            adequacy_threshold_rule=(
                None
                if candidate.get("adequacy_threshold_rule") is None
                else str(candidate.get("adequacy_threshold_rule"))
            ),
            excluded_from_ranking=(
                None
                if candidate.get("excluded_from_ranking") is None
                else bool(candidate.get("excluded_from_ranking"))
            ),
        )
        _write_structural_irf_payload(
            candidate_output_dir / f"d_{transition_window}.npz", candidate_result
        )
        surfaces.append(
            {
                **candidate_result.diagnostics_record,
                "artifact_path": f"post_break_candidate_irfs/d_{transition_window}.npz",
            }
        )

    diagnostics_payload = {
        **exchange_rate_provenance,
        "phase": "phase4_identification_irfs",
        "break_date": str(read_required(config, "model.break_date")),
        "lag_order": int(read_required(config, "model.baseline_lag")),
        "variable_order": list(REQUIRED_VARIABLE_ORDER),
        "shock_order": list(SHOCK_ORDER),
        "irf_horizon": int(read_required(config, "structural.irf_horizon")),
        "max_rotation_attempts_per_draw": int(
            read_required(config, "structural.max_rotation_attempts_per_draw")
        ),
        "sign_search_assumption_reference": {
            "path": PHASE4_SEARCH_REFINEMENT_REFERENCE,
            "attempt_budget_per_draw": int(
                read_required(config, "structural.max_rotation_attempts_per_draw")
            ),
            "candidate_cap_per_draw": int(
                min(
                    int(read_required(config, "structural.max_rotation_attempts_per_draw")),
                    8,
                )
            ),
            "refinement_budget_per_draw": int(
                min(
                    6,
                    int(read_required(config, "structural.max_rotation_attempts_per_draw"))
                    // 3,
                )
            ),
        },
        "adequacy_reference": {"path": PHASE3_ADEQUACY_REFERENCE},
        "phase2_warnings": phase2_warnings,
        "phase3_notes": phase3_notes,
        "surfaces": surfaces,
    }
    (irf_dir / "irf_diagnostics.json").write_text(
        json.dumps(diagnostics_payload, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )

    summary_lines = [
        "# Phase 4 IRF Diagnostics",
        "",
        "This summary is rendered from the machine-readable Phase 4 workflow artifacts.",
        "",
        "## Run Surface",
        "- Phase: `phase4_identification_irfs`",
        f"- Break date: `{diagnostics_payload['break_date']}`",
        f"- Lag order: `{diagnostics_payload['lag_order']}`",
        f"- Variable order: `{', '.join(diagnostics_payload['variable_order'])}`",
        f"- Shock order: `{', '.join(diagnostics_payload['shock_order'])}`",
        f"- IRF horizon: `{diagnostics_payload['irf_horizon']}`",
        f"- Exchange-rate variant: `{exchange_rate_provenance['exchange_rate_variant']}`",
        f"- Exchange-rate source: `{exchange_rate_provenance['exchange_rate_source_column']}`",
        f"- Exchange-rate formula: `{exchange_rate_provenance['exchange_rate_formula']}`",
        (
            "- Positive-`ex` interpretation: "
            f"{exchange_rate_provenance['exchange_rate_positive_direction']}"
        ),
        f"- Sign-search assumption provenance: `{PHASE4_SEARCH_REFINEMENT_REFERENCE}`",
        f"- Candidate adequacy provenance: `{PHASE3_ADEQUACY_REFERENCE}`",
        "",
        "## Structural Surface Diagnostics",
        (
            "| surface_id | d | reduced_form_draws | sign_accepted | sign_rate | "
            "stability_pass | stability_rate | fully_accepted | adequacy_status | "
            "excluded_from_ranking | zero_acceptance |"
        ),
        "|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|",
    ]
    for surface in surfaces:
        summary_lines.append(
            "| {surface_id} | {transition_window} | {reduced_form_draw_count} | "
            "{sign_accepted_draw_count} | {sign_acceptance_rate:.4f} | "
            "{stability_pass_draw_count} | {stability_pass_rate:.4f} | "
            "{fully_accepted_structural_draw_count} | {adequacy_status} | "
            "{excluded_from_ranking} | {zero_acceptance_flag} |".format(
                surface_id=surface["surface_id"],
                transition_window=surface["transition_window"]
                if surface["transition_window"] is not None
                else -1,
                reduced_form_draw_count=surface["reduced_form_draw_count"],
                sign_accepted_draw_count=surface["sign_accepted_draw_count"],
                sign_acceptance_rate=surface["sign_acceptance_rate"],
                stability_pass_draw_count=surface["stability_pass_draw_count"],
                stability_pass_rate=surface["stability_pass_rate"],
                fully_accepted_structural_draw_count=surface[
                    "fully_accepted_structural_draw_count"
                ],
                adequacy_status=surface["adequacy_status"] or "NA",
                excluded_from_ranking=(
                    "NA"
                    if surface["excluded_from_ranking"] is None
                    else str(surface["excluded_from_ranking"]).lower()
                ),
                zero_acceptance_flag=str(surface["zero_acceptance_flag"]).lower(),
            )
        )
    summary_lines.extend(
        [
            "",
            "## Supplementary Identification Quality",
            (
                "| surface_id | d | mean_attempts | mean_admissible_candidates | "
                "mean_stable_candidates | selected_score_mean | fx_to_ex_mean | "
                "demand_to_y_mean | fx_to_y_mean | demand_to_ex_mean |"
            ),
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for surface in surfaces:
        rotation_search_summary = surface.get("rotation_search_summary") or {}
        quality_summary = surface.get("selected_candidate_quality_summary") or {}
        summary_lines.append(
            "| {surface_id} | {transition_window} | {mean_attempts} | "
            "{mean_admissible} | {mean_stable} | {selected_score_mean} | "
            "{fx_to_ex_mean} | {demand_to_y_mean} | {fx_to_y_mean} | "
            "{demand_to_ex_mean} |".format(
                surface_id=surface["surface_id"],
                transition_window=surface["transition_window"]
                if surface["transition_window"] is not None
                else -1,
                mean_attempts=f"{rotation_search_summary.get('mean_attempts_used', 0.0):.4f}",
                mean_admissible=(
                    f"{rotation_search_summary.get('mean_admissible_candidates_per_sign_accepted_draw', 0.0):.4f}"
                ),
                mean_stable=(
                    f"{rotation_search_summary.get('mean_stable_candidates_per_sign_accepted_draw', 0.0):.4f}"
                ),
                selected_score_mean=(
                    "NA"
                    if quality_summary.get("selection_score") is None
                    else f"{quality_summary['selection_score']['mean']:.4f}"
                ),
                fx_to_ex_mean=(
                    "NA"
                    if quality_summary.get("fx_to_ex_share") is None
                    else f"{quality_summary['fx_to_ex_share']['mean']:.4f}"
                ),
                demand_to_y_mean=(
                    "NA"
                    if quality_summary.get("demand_to_y_share") is None
                    else f"{quality_summary['demand_to_y_share']['mean']:.4f}"
                ),
                fx_to_y_mean=(
                    "NA"
                    if quality_summary.get("fx_to_y_share") is None
                    else f"{quality_summary['fx_to_y_share']['mean']:.4f}"
                ),
                demand_to_ex_mean=(
                    "NA"
                    if quality_summary.get("demand_to_ex_share") is None
                    else f"{quality_summary['demand_to_ex_share']['mean']:.4f}"
                ),
            )
        )
    summary_lines.extend(["", "## Notes"])
    if phase2_warnings:
        for warning in phase2_warnings:
            summary_lines.append(f"- Phase 2 warning: {warning}")
    if phase3_notes:
        for note in phase3_notes:
            summary_lines.append(f"- Phase 3 note: {note}")
    if not phase2_warnings and not phase3_notes:
        summary_lines.append("- No upstream warnings or notes recorded.")
    (irf_dir / "irf_diagnostics.md").write_text(
        "\n".join(summary_lines) + "\n",
        encoding="utf-8",
    )
