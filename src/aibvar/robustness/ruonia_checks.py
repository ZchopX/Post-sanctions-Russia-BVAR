"""RUONIA first-difference robustness branch helpers for Phase 8.3."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping

import pandas as pd

from aibvar._config import read_required
from aibvar.robustness.contracts import PHASE8_RUONIA_PRIOR_DECISION_REFERENCE
from aibvar.robustness.core import Phase8BranchComputationResult, run_structural_robustness_branch


RUONIA_FIRST_DIFFERENCE_BRANCH_ID = "ruonia_first_difference"


def run_ruonia_first_difference_branch(
    *,
    final_panel: pd.DataFrame,
    config: Mapping[str, Any],
    selected_transition_window: int,
    num_draws: int = 100,
) -> Phase8BranchComputationResult:
    """Run the branch that differences RUONIA and resets its own first-lag prior mean to zero."""
    lag_order = int(read_required(config, "model.baseline_lag"))
    result = run_structural_robustness_branch(
        final_panel=final_panel,
        config=config,
        selected_transition_window=selected_transition_window,
        branch_id=RUONIA_FIRST_DIFFERENCE_BRANCH_ID,
        lag_order=lag_order,
        num_draws=num_draws,
        ruonia_first_difference=True,
        ruonia_own_first_lag_prior_mean=0.0,
        extra_specification_metadata={
            "ruonia_prior_decision_reference": {
                "path": PHASE8_RUONIA_PRIOR_DECISION_REFERENCE
            }
        },
    )
    return replace(
        result,
        detail_payload={
            **result.detail_payload,
            "specification": {
                **result.detail_payload["specification"],
                "ruonia_prior_decision_reference": {
                    "path": PHASE8_RUONIA_PRIOR_DECISION_REFERENCE
                },
            },
        },
    )
