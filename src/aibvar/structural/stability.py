"""Locked global stability filter for Phase 4 structural IRFs."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class StabilityFilterResult:
    """Global stability-filter result for one structural draw."""

    passed: bool
    violating_paths: tuple[tuple[int, int], ...]
    failure_reason: str | None


def evaluate_irf_stability(
    irfs: np.ndarray, *, required_horizon: int = 48, threshold_share: float = 0.3
) -> StabilityFilterResult:
    """Apply the locked explosion filter to every shock-variable IRF path."""
    if required_horizon < 0:
        raise ValueError("required_horizon must be >= 0.")
    if threshold_share <= 0.0:
        raise ValueError("threshold_share must be > 0.")

    paths = np.asarray(irfs, dtype=float)
    if paths.ndim != 3:
        raise ValueError("irfs must have shape (horizon, variable, shock).")
    if paths.shape[0] <= required_horizon:
        raise ValueError(
            "irfs does not include the required horizon index "
            f"{required_horizon}."
        )

    violating_paths: list[tuple[int, int]] = []
    terminal_slice = np.abs(paths[required_horizon])
    path_maxima = np.max(np.abs(paths), axis=0)
    for variable_index in range(paths.shape[1]):
        for shock_index in range(paths.shape[2]):
            if terminal_slice[variable_index, shock_index] > (
                threshold_share * path_maxima[variable_index, shock_index]
            ):
                violating_paths.append((variable_index, shock_index))

    if violating_paths:
        return StabilityFilterResult(
            passed=False,
            violating_paths=tuple(violating_paths),
            failure_reason="GLOBAL_STABILITY_FILTER_REJECTED",
        )
    return StabilityFilterResult(
        passed=True,
        violating_paths=tuple(),
        failure_reason=None,
    )
