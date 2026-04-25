"""Deterministic structural candidate scoring and selection helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

import numpy as np

from aibvar.structural.fevd import FEVD_DOMINANCE_HORIZON, compute_fevd_shares
from aibvar.structural.irf import generate_structural_irfs
from aibvar.structural.sign_restrictions import (
    REQUIRED_VARIABLE_ORDER,
    SHOCK_ORDER,
    SignRestrictionCandidate,
    SignRestrictionSearchResult,
)
from aibvar.structural.stability import evaluate_irf_stability


@dataclass(frozen=True)
class StructuralCandidateScore:
    """Deterministic FEVD-based candidate score for one admissible stable rotation."""

    score: float
    own_target_share_sum: float
    primary_cross_loading_penalty: float
    secondary_cross_loading_penalty: float
    fx_demand_separation_gap: float
    target_shares: dict[str, float]
    penalty_shares: dict[str, float]


@dataclass(frozen=True)
class StructuralCandidateEvaluation:
    """One admissible candidate after IRF generation, stability, and selection scoring."""

    candidate: SignRestrictionCandidate
    irfs: np.ndarray
    stability_result: Any
    score: StructuralCandidateScore | None


@dataclass(frozen=True)
class StructuralDrawSelectionResult:
    """Selected candidate outcome for one reduced-form draw."""

    selected_irfs: np.ndarray | None
    selected_candidate: StructuralCandidateEvaluation | None
    candidate_count: int
    stable_candidate_count: int
    attempts_used: int
    refinement_attempted: bool
    search_order_metadata: dict[str, Any]


def _build_structural_score(irfs: np.ndarray) -> StructuralCandidateScore:
    fevd_shares = compute_fevd_shares(
        accepted_irfs=irfs[np.newaxis, ...],
        horizon=FEVD_DOMINANCE_HORIZON,
        variable_names=REQUIRED_VARIABLE_ORDER,
        shock_names=SHOCK_ORDER,
    )[0]
    variable_index = {
        variable_name: variable_position
        for variable_position, variable_name in enumerate(REQUIRED_VARIABLE_ORDER)
    }
    shock_index = {
        shock_name: shock_position for shock_position, shock_name in enumerate(SHOCK_ORDER)
    }
    target_shares = {
        "supply_to_pi": float(fevd_shares[variable_index["pi"], shock_index["supply"]]),
        "monetary_to_i": float(fevd_shares[variable_index["i"], shock_index["monetary"]]),
        "demand_to_y": float(fevd_shares[variable_index["y"], shock_index["demand"]]),
        "fx_to_ex": float(fevd_shares[variable_index["ex"], shock_index["fx"]]),
    }
    penalty_shares = {
        "fx_to_y": float(fevd_shares[variable_index["y"], shock_index["fx"]]),
        "demand_to_ex": float(fevd_shares[variable_index["ex"], shock_index["demand"]]),
        "supply_to_y": float(fevd_shares[variable_index["y"], shock_index["supply"]]),
        "monetary_to_y": float(fevd_shares[variable_index["y"], shock_index["monetary"]]),
        "supply_to_ex": float(fevd_shares[variable_index["ex"], shock_index["supply"]]),
        "monetary_to_ex": float(fevd_shares[variable_index["ex"], shock_index["monetary"]]),
    }
    own_target_share_sum = float(sum(target_shares.values()))
    primary_cross_loading_penalty = float(
        penalty_shares["fx_to_y"] + penalty_shares["demand_to_ex"]
    )
    secondary_cross_loading_penalty = float(
        penalty_shares["supply_to_y"]
        + penalty_shares["monetary_to_y"]
        + penalty_shares["supply_to_ex"]
        + penalty_shares["monetary_to_ex"]
    )
    return StructuralCandidateScore(
        score=float(
            own_target_share_sum
            - primary_cross_loading_penalty
            - (0.25 * secondary_cross_loading_penalty)
        ),
        own_target_share_sum=own_target_share_sum,
        primary_cross_loading_penalty=primary_cross_loading_penalty,
        secondary_cross_loading_penalty=secondary_cross_loading_penalty,
        fx_demand_separation_gap=float(
            target_shares["fx_to_ex"]
            + target_shares["demand_to_y"]
            - penalty_shares["fx_to_y"]
            - penalty_shares["demand_to_ex"]
        ),
        target_shares=target_shares,
        penalty_shares=penalty_shares,
    )


def _search_candidates_from_result(
    search_result: SignRestrictionSearchResult,
) -> tuple[SignRestrictionCandidate, ...]:
    if search_result.admissible_candidates:
        return tuple(search_result.admissible_candidates)
    if not search_result.accepted or search_result.impact_matrix is None:
        return tuple()
    column_permutation = (
        tuple(search_result.column_permutation)
        if search_result.column_permutation is not None
        else tuple(range(len(SHOCK_ORDER)))
    )
    column_signs = (
        tuple(search_result.column_signs)
        if search_result.column_signs is not None
        else tuple(1 for _ in SHOCK_ORDER)
    )
    return (
        SignRestrictionCandidate(
            impact_matrix=np.asarray(search_result.impact_matrix, dtype=float),
            column_permutation=column_permutation,
            column_signs=column_signs,
            shock_names=tuple(search_result.shock_names),
            search_stage="legacy_first_admissible",
            search_rank=1,
            attempt_index=max(int(search_result.attempts_used), 1),
        ),
    )


def select_structural_rotation_for_draw(
    *,
    coefficient_matrix: np.ndarray,
    lag_order: int,
    horizon: int,
    search_result: SignRestrictionSearchResult,
    generate_irfs_fn: Callable[..., np.ndarray] | None = None,
    evaluate_stability_fn: Callable[..., Any] | None = None,
) -> StructuralDrawSelectionResult:
    """Select the best admissible-and-stable structural rotation for one draw."""
    if generate_irfs_fn is None:
        generate_irfs_fn = generate_structural_irfs
    if evaluate_stability_fn is None:
        evaluate_stability_fn = evaluate_irf_stability

    admissible_candidates = _search_candidates_from_result(search_result)
    candidate_evaluations: list[StructuralCandidateEvaluation] = []
    for candidate in admissible_candidates:
        irfs = generate_irfs_fn(
            coefficient_matrix=coefficient_matrix,
            impact_matrix=candidate.impact_matrix,
            lag_order=lag_order,
            horizon=horizon,
        )
        stability_result = evaluate_stability_fn(irfs, required_horizon=48)
        candidate_evaluations.append(
            StructuralCandidateEvaluation(
                candidate=candidate,
                irfs=irfs,
                stability_result=stability_result,
                score=_build_structural_score(irfs) if stability_result.passed else None,
            )
        )

    stable_candidates = [
        evaluation
        for evaluation in candidate_evaluations
        if evaluation.score is not None and evaluation.stability_result.passed
    ]
    if not stable_candidates:
        return StructuralDrawSelectionResult(
            selected_irfs=None,
            selected_candidate=None,
            candidate_count=len(admissible_candidates),
            stable_candidate_count=0,
            attempts_used=search_result.attempts_used,
            refinement_attempted=search_result.refinement_attempted,
            search_order_metadata=dict(search_result.search_order_metadata),
        )

    selected_candidate = sorted(
        stable_candidates,
        key=lambda evaluation: (
            -float(evaluation.score.score),
            int(evaluation.candidate.search_rank),
            int(evaluation.candidate.attempt_index),
        ),
    )[0]
    return StructuralDrawSelectionResult(
        selected_irfs=selected_candidate.irfs,
        selected_candidate=selected_candidate,
        candidate_count=len(admissible_candidates),
        stable_candidate_count=len(stable_candidates),
        attempts_used=search_result.attempts_used,
        refinement_attempted=search_result.refinement_attempted,
        search_order_metadata=dict(search_result.search_order_metadata),
    )
