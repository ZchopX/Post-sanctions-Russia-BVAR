"""Locked impact-only sign restrictions and deterministic rotation search."""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import permutations, product
from typing import Any

import numpy as np


REQUIRED_VARIABLE_ORDER: tuple[str, ...] = ("pi", "i", "y", "ex")
SHOCK_ORDER: tuple[str, ...] = ("supply", "monetary", "demand", "fx")
LOCKED_IMPACT_SIGN_TABLE: dict[str, tuple[int | None, ...]] = {
    "supply": (1, 1, -1, 1),
    "monetary": (-1, 1, -1, -1),
    "demand": (1, None, 1, None),
    "fx": (1, None, 1, 1),
}
MAX_ADMISSIBLE_CANDIDATES_PER_DRAW = 8
MAX_REFINEMENT_ATTEMPTS_PER_DRAW = 6
MAX_REFINEMENT_SEED_CANDIDATES = 3
REFINEMENT_PERTURBATION_SCALES: tuple[float, ...] = (0.20, 0.10, 0.05)


@dataclass(frozen=True)
class SignRestrictionMatch:
    """Accepted shock labeling for one candidate structural impact matrix."""

    impact_matrix: np.ndarray
    column_permutation: tuple[int, ...]
    column_signs: tuple[int, ...]
    shock_names: tuple[str, ...]


@dataclass(frozen=True)
class SignRestrictionCandidate:
    """One admissible structural impact candidate collected during the search."""

    impact_matrix: np.ndarray
    column_permutation: tuple[int, ...]
    column_signs: tuple[int, ...]
    shock_names: tuple[str, ...]
    search_stage: str = "random_search"
    search_rank: int = 1
    attempt_index: int = 1


@dataclass(frozen=True)
class SignRestrictionSearchResult:
    """Search outcome for one reduced-form covariance draw."""

    accepted: bool
    impact_matrix: np.ndarray | None
    column_permutation: tuple[int, ...] | None
    column_signs: tuple[int, ...] | None
    shock_names: tuple[str, ...]
    attempts_used: int
    failure_reason: str | None
    admissible_candidate_count: int = 0
    admissible_candidates: tuple[SignRestrictionCandidate, ...] = ()
    refinement_attempted: bool = False
    search_order_metadata: dict[str, Any] = field(default_factory=dict)


def locked_impact_sign_table(
    variable_names: tuple[str, ...] = REQUIRED_VARIABLE_ORDER,
) -> dict[str, tuple[int | None, ...]]:
    """Return the locked impact sign table in the required variable order."""
    if tuple(variable_names) != REQUIRED_VARIABLE_ORDER:
        raise ValueError(
            "Phase 4 sign restrictions require variable order "
            f"{list(REQUIRED_VARIABLE_ORDER)}."
        )
    return dict(LOCKED_IMPACT_SIGN_TABLE)


def _draw_random_orthogonal_matrix(rng: np.random.Generator, size: int) -> np.ndarray:
    gaussian_matrix = rng.standard_normal(size=(size, size))
    orthogonal_matrix, upper_triangular = np.linalg.qr(gaussian_matrix)
    diagonal_signs = np.sign(np.diag(upper_triangular))
    diagonal_signs[diagonal_signs == 0.0] = 1.0
    return orthogonal_matrix @ np.diag(diagonal_signs)


def _restricted_sign_matches(required_sign: int | None, value: float) -> bool:
    if required_sign is None:
        return True
    if required_sign > 0:
        return bool(value > 0.0)
    return bool(value < 0.0)


def _candidate_fingerprint(impact_matrix: np.ndarray) -> tuple[float, ...]:
    return tuple(np.round(np.asarray(impact_matrix, dtype=float).reshape(-1), decimals=10))


def _impact_seed_priority(impact_matrix: np.ndarray) -> float:
    candidate = np.asarray(impact_matrix, dtype=float)
    return float(
        candidate[0, 0]
        + candidate[1, 1]
        + candidate[2, 2]
        + candidate[3, 3]
        - candidate[2, 3]
        - candidate[3, 2]
    )


def _make_search_candidate(
    *,
    match: SignRestrictionMatch,
    search_stage: str,
    search_rank: int,
    attempt_index: int,
) -> SignRestrictionCandidate:
    return SignRestrictionCandidate(
        impact_matrix=match.impact_matrix,
        column_permutation=match.column_permutation,
        column_signs=match.column_signs,
        shock_names=match.shock_names,
        search_stage=search_stage,
        search_rank=search_rank,
        attempt_index=attempt_index,
    )


def _draw_refinement_rotation(
    rng: np.random.Generator, size: int, *, scale: float
) -> np.ndarray:
    gaussian_matrix = rng.standard_normal(size=(size, size))
    skew_symmetric = gaussian_matrix - gaussian_matrix.T
    local_matrix = np.eye(size, dtype=float) + (scale * skew_symmetric)
    orthogonal_matrix, upper_triangular = np.linalg.qr(local_matrix)
    diagonal_signs = np.sign(np.diag(upper_triangular))
    diagonal_signs[diagonal_signs == 0.0] = 1.0
    return orthogonal_matrix @ np.diag(diagonal_signs)


def match_sign_restricted_impact(
    impact_matrix: np.ndarray, variable_names: tuple[str, ...] = REQUIRED_VARIABLE_ORDER
) -> SignRestrictionMatch | None:
    """Match one candidate impact matrix to the locked sign table, if possible."""
    if tuple(variable_names) != REQUIRED_VARIABLE_ORDER:
        raise ValueError(
            "Phase 4 sign restrictions require variable order "
            f"{list(REQUIRED_VARIABLE_ORDER)}."
        )

    candidate = np.asarray(impact_matrix, dtype=float)
    if candidate.shape != (len(REQUIRED_VARIABLE_ORDER), len(SHOCK_ORDER)):
        raise ValueError(
            "impact_matrix must have shape "
            f"({len(REQUIRED_VARIABLE_ORDER)}, {len(SHOCK_ORDER)})."
        )

    sign_table = locked_impact_sign_table(variable_names)
    for column_permutation in permutations(range(candidate.shape[1])):
        permuted = candidate[:, column_permutation]
        for column_signs in product((1, -1), repeat=permuted.shape[1]):
            adjusted = permuted * np.asarray(column_signs, dtype=float)
            is_match = True
            for shock_index, shock_name in enumerate(SHOCK_ORDER):
                restrictions = sign_table[shock_name]
                for variable_index, required_sign in enumerate(restrictions):
                    if not _restricted_sign_matches(
                        required_sign, float(adjusted[variable_index, shock_index])
                    ):
                        is_match = False
                        break
                if not is_match:
                    break
            if is_match:
                return SignRestrictionMatch(
                    impact_matrix=adjusted,
                    column_permutation=tuple(int(value) for value in column_permutation),
                    column_signs=tuple(int(value) for value in column_signs),
                    shock_names=SHOCK_ORDER,
                )
    return None


def identify_structural_impact(
    *,
    covariance_matrix: np.ndarray,
    variable_names: tuple[str, ...] = REQUIRED_VARIABLE_ORDER,
    seed: int,
    max_attempts: int,
) -> SignRestrictionSearchResult:
    """Run deterministic search and collect bounded admissible candidates."""
    if max_attempts <= 0:
        raise ValueError("max_attempts must be >= 1.")
    if tuple(variable_names) != REQUIRED_VARIABLE_ORDER:
        raise ValueError(
            "Phase 4 sign restrictions require variable order "
            f"{list(REQUIRED_VARIABLE_ORDER)}."
        )

    covariance = np.asarray(covariance_matrix, dtype=float)
    if covariance.shape != (len(REQUIRED_VARIABLE_ORDER), len(REQUIRED_VARIABLE_ORDER)):
        raise ValueError(
            "covariance_matrix must have shape "
            f"({len(REQUIRED_VARIABLE_ORDER)}, {len(REQUIRED_VARIABLE_ORDER)})."
        )
    covariance = 0.5 * (covariance + covariance.T)
    try:
        reduced_form_impact = np.linalg.cholesky(covariance)
    except np.linalg.LinAlgError as exc:
        raise ValueError("covariance_matrix must be symmetric positive definite.") from exc

    candidate_cap = min(MAX_ADMISSIBLE_CANDIDATES_PER_DRAW, max_attempts)
    refinement_budget = min(MAX_REFINEMENT_ATTEMPTS_PER_DRAW, max_attempts // 3)
    random_search_budget = max(1, max_attempts - refinement_budget)
    rng = np.random.default_rng(seed)
    admissible_candidates: list[SignRestrictionCandidate] = []
    seen_candidate_fingerprints: set[tuple[float, ...]] = set()
    attempts_used = 0
    refinement_attempted = False

    for _ in range(random_search_budget):
        rotation = _draw_random_orthogonal_matrix(rng, len(REQUIRED_VARIABLE_ORDER))
        attempts_used += 1
        match = match_sign_restricted_impact(
            reduced_form_impact @ rotation, variable_names=variable_names
        )
        if match is None:
            continue
        fingerprint = _candidate_fingerprint(match.impact_matrix)
        if fingerprint in seen_candidate_fingerprints:
            continue
        seen_candidate_fingerprints.add(fingerprint)
        admissible_candidates.append(
            _make_search_candidate(
                match=match,
                search_stage="random_search",
                search_rank=len(admissible_candidates) + 1,
                attempt_index=attempts_used,
            )
        )
        if len(admissible_candidates) >= candidate_cap:
            break

    if refinement_budget > 0 and admissible_candidates and len(admissible_candidates) < candidate_cap:
        refinement_attempted = True
        seed_candidates = sorted(
            admissible_candidates,
            key=lambda candidate: (
                -_impact_seed_priority(candidate.impact_matrix),
                candidate.search_rank,
            ),
        )[: min(MAX_REFINEMENT_SEED_CANDIDATES, len(admissible_candidates))]
        for refinement_index in range(refinement_budget):
            if len(admissible_candidates) >= candidate_cap:
                break
            seed_candidate = seed_candidates[refinement_index % len(seed_candidates)]
            scale = REFINEMENT_PERTURBATION_SCALES[
                refinement_index % len(REFINEMENT_PERTURBATION_SCALES)
            ]
            attempts_used += 1
            refined_match = match_sign_restricted_impact(
                seed_candidate.impact_matrix
                @ _draw_refinement_rotation(
                    rng,
                    len(REQUIRED_VARIABLE_ORDER),
                    scale=scale,
                ),
                variable_names=variable_names,
            )
            if refined_match is None:
                continue
            fingerprint = _candidate_fingerprint(refined_match.impact_matrix)
            if fingerprint in seen_candidate_fingerprints:
                continue
            seen_candidate_fingerprints.add(fingerprint)
            admissible_candidates.append(
                _make_search_candidate(
                    match=refined_match,
                    search_stage="refinement",
                    search_rank=len(admissible_candidates) + 1,
                    attempt_index=attempts_used,
                )
            )

    if admissible_candidates:
        first_candidate = admissible_candidates[0]
        return SignRestrictionSearchResult(
            accepted=True,
            impact_matrix=first_candidate.impact_matrix,
            column_permutation=first_candidate.column_permutation,
            column_signs=first_candidate.column_signs,
            shock_names=first_candidate.shock_names,
            attempts_used=attempts_used,
            failure_reason=None,
            admissible_candidate_count=len(admissible_candidates),
            admissible_candidates=tuple(admissible_candidates),
            refinement_attempted=refinement_attempted,
            search_order_metadata={
                "search_seed": int(seed),
                "random_search_budget": int(random_search_budget),
                "refinement_budget": int(refinement_budget),
                "candidate_cap": int(candidate_cap),
                "refinement_seed_count": (
                    0
                    if not refinement_attempted
                    else min(MAX_REFINEMENT_SEED_CANDIDATES, len(admissible_candidates))
                ),
                "deduplication_rule": (
                    "Earlier discovered admissible candidate wins exact-matrix duplicates."
                ),
                "quality_tie_break_rule": (
                    "Earlier admissible discovery rank wins exact selection-score ties."
                ),
            },
        )

    return SignRestrictionSearchResult(
        accepted=False,
        impact_matrix=None,
        column_permutation=None,
        column_signs=None,
        shock_names=SHOCK_ORDER,
        attempts_used=attempts_used,
        failure_reason="NO_ACCEPTED_ROTATION_FOUND_WITHIN_MAX_ATTEMPTS",
        admissible_candidate_count=0,
        admissible_candidates=tuple(),
        refinement_attempted=refinement_attempted,
        search_order_metadata={
            "search_seed": int(seed),
            "random_search_budget": int(random_search_budget),
            "refinement_budget": int(refinement_budget),
            "candidate_cap": int(candidate_cap),
            "refinement_seed_count": 0,
            "deduplication_rule": (
                "Earlier discovered admissible candidate wins exact-matrix duplicates."
            ),
            "quality_tie_break_rule": (
                "Earlier admissible discovery rank wins exact selection-score ties."
            ),
        },
    )
