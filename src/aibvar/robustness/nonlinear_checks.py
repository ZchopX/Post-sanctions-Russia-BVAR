"""Nonlinear robustness branch helpers for Phase 8.3."""

from __future__ import annotations

from typing import Any, Mapping

import pandas as pd

from aibvar._config import read_required
from aibvar.robustness.core import (
    NONLINEAR_MODE_ALL_LAGS,
    NONLINEAR_MODE_EXCHANGE_RATE_ONLY,
    Phase8BranchComputationResult,
    run_structural_robustness_branch,
)


NONLINEAR_EXCHANGE_RATE_LAGS_BRANCH_ID = "nonlinear_exchange_rate_lags"
NONLINEAR_ALL_LAGS_BRANCH_ID = "nonlinear_all_lags"


def run_exchange_rate_lags_nonlinear_branch(
    *,
    final_panel: pd.DataFrame,
    config: Mapping[str, Any],
    selected_transition_window: int,
    num_draws: int = 100,
) -> Phase8BranchComputationResult:
    """Run the locked core nonlinear branch with squared exchange-rate lags only."""
    return run_structural_robustness_branch(
        final_panel=final_panel,
        config=config,
        selected_transition_window=selected_transition_window,
        branch_id=NONLINEAR_EXCHANGE_RATE_LAGS_BRANCH_ID,
        lag_order=int(read_required(config, "model.baseline_lag")),
        num_draws=num_draws,
        nonlinear_mode=NONLINEAR_MODE_EXCHANGE_RATE_ONLY,
    )


def run_all_lags_nonlinear_branch(
    *,
    final_panel: pd.DataFrame,
    config: Mapping[str, Any],
    selected_transition_window: int,
    num_draws: int = 100,
) -> Phase8BranchComputationResult:
    """Run the broader nonlinear branch with squared lags for all variables."""
    return run_structural_robustness_branch(
        final_panel=final_panel,
        config=config,
        selected_transition_window=selected_transition_window,
        branch_id=NONLINEAR_ALL_LAGS_BRANCH_ID,
        lag_order=int(read_required(config, "model.baseline_lag")),
        num_draws=num_draws,
        nonlinear_mode=NONLINEAR_MODE_ALL_LAGS,
    )
