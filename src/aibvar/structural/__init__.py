"""Phase 4 structural identification, IRFs, and stability utilities."""

from __future__ import annotations

from aibvar.structural.fevd import (
    FEVD_DOMINANCE_HORIZON,
    FEVD_DOMINANCE_THRESHOLD,
    LOCKED_FEVD_DOMINANCE_MAPPING,
    compute_fevd_shares,
    evaluate_locked_fevd_dominance,
)
from aibvar.structural.irf import generate_structural_irfs
from aibvar.structural.rotation_selection import (
    StructuralCandidateEvaluation,
    StructuralCandidateScore,
    StructuralDrawSelectionResult,
    select_structural_rotation_for_draw,
)
from aibvar.structural.sign_restrictions import (
    LOCKED_IMPACT_SIGN_TABLE,
    REQUIRED_VARIABLE_ORDER,
    SHOCK_ORDER,
    SignRestrictionCandidate,
    SignRestrictionSearchResult,
    identify_structural_impact,
    locked_impact_sign_table,
    match_sign_restricted_impact,
)
from aibvar.structural.stability import StabilityFilterResult, evaluate_irf_stability

__all__ = [
    "FEVD_DOMINANCE_HORIZON",
    "FEVD_DOMINANCE_THRESHOLD",
    "LOCKED_FEVD_DOMINANCE_MAPPING",
    "LOCKED_IMPACT_SIGN_TABLE",
    "REQUIRED_VARIABLE_ORDER",
    "SHOCK_ORDER",
    "SignRestrictionCandidate",
    "SignRestrictionSearchResult",
    "StabilityFilterResult",
    "StructuralCandidateEvaluation",
    "StructuralCandidateScore",
    "StructuralDrawSelectionResult",
    "compute_fevd_shares",
    "evaluate_irf_stability",
    "evaluate_locked_fevd_dominance",
    "generate_structural_irfs",
    "identify_structural_impact",
    "locked_impact_sign_table",
    "match_sign_restricted_impact",
    "select_structural_rotation_for_draw",
]
