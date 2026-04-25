"""Lag-robustness branch execution helpers for Phase 8.3."""

from __future__ import annotations

from typing import Any, Mapping

import pandas as pd

from aibvar._config import read_required
from aibvar.robustness.core import Phase8BranchComputationResult, run_structural_robustness_branch


def run_lag_robustness_branch(
    *,
    final_panel: pd.DataFrame,
    config: Mapping[str, Any],
    selected_transition_window: int,
    lag_order: int,
    num_draws: int = 100,
) -> Phase8BranchComputationResult:
    """Run one alternative-lag robustness branch using the shared branch engine."""
    configured_lags = read_required(config, "model.robustness_lags")
    if not isinstance(configured_lags, list) or any(
        not isinstance(item, int) for item in configured_lags
    ):
        raise ValueError("Config key 'model.robustness_lags' must be a list of integers.")
    if lag_order not in configured_lags:
        raise ValueError(
            "lag_order must be one of the configured robustness lags. "
            f"Received lag_order={lag_order} with configured lags={configured_lags}."
        )

    return run_structural_robustness_branch(
        final_panel=final_panel,
        config=config,
        selected_transition_window=selected_transition_window,
        branch_id=f"lag_p{lag_order}",
        lag_order=lag_order,
        num_draws=num_draws,
    )


def run_all_lag_robustness_branches(
    *,
    final_panel: pd.DataFrame,
    config: Mapping[str, Any],
    selected_transition_window: int,
    num_draws: int = 100,
) -> list[Phase8BranchComputationResult]:
    """Run the locked Phase 8 lag branches in configured order."""
    configured_lags = read_required(config, "model.robustness_lags")
    if not isinstance(configured_lags, list) or any(
        not isinstance(item, int) for item in configured_lags
    ):
        raise ValueError("Config key 'model.robustness_lags' must be a list of integers.")
    return [
        run_lag_robustness_branch(
            final_panel=final_panel,
            config=config,
            selected_transition_window=selected_transition_window,
            lag_order=int(lag_order),
            num_draws=num_draws,
        )
        for lag_order in configured_lags
    ]
