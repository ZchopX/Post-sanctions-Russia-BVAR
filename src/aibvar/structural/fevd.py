"""FEVD utilities for Phase 8 robustness checks."""

from __future__ import annotations

from typing import Any, Sequence

import numpy as np

from aibvar.structural.sign_restrictions import REQUIRED_VARIABLE_ORDER, SHOCK_ORDER


FEVD_DOMINANCE_HORIZON = 12
FEVD_DOMINANCE_THRESHOLD = 0.25
LOCKED_FEVD_DOMINANCE_MAPPING: tuple[tuple[str, str], ...] = (
    ("supply", "pi"),
    ("monetary", "i"),
    ("demand", "y"),
    ("fx", "ex"),
)


def _normalize_axis_names(
    *,
    axis_names: Sequence[str],
    required_names: tuple[str, ...],
    field_name: str,
) -> tuple[str, ...]:
    normalized_names = tuple(str(name) for name in axis_names)
    if normalized_names != required_names:
        raise ValueError(
            f"{field_name} must match the locked order {list(required_names)}."
        )
    return normalized_names


def _validate_structural_irf_surface(
    *,
    accepted_irfs: np.ndarray,
    variable_names: Sequence[str],
    shock_names: Sequence[str],
    horizon: int,
) -> np.ndarray:
    irf_surface = np.asarray(accepted_irfs, dtype=float)
    if irf_surface.ndim != 4:
        raise ValueError("accepted_irfs must be a four-dimensional array.")
    if horizon < 0:
        raise ValueError("horizon must be >= 0.")
    if horizon >= irf_surface.shape[1]:
        raise ValueError(
            "horizon must be within the accepted_irfs horizon axis. "
            f"Received horizon={horizon} with axis length {irf_surface.shape[1]}."
        )

    _normalize_axis_names(
        axis_names=variable_names,
        required_names=REQUIRED_VARIABLE_ORDER,
        field_name="variable_names",
    )
    _normalize_axis_names(
        axis_names=shock_names,
        required_names=SHOCK_ORDER,
        field_name="shock_names",
    )

    expected_shape = (len(REQUIRED_VARIABLE_ORDER), len(SHOCK_ORDER))
    if irf_surface.shape[2:] != expected_shape:
        raise ValueError(
            "accepted_irfs must align to the locked variable/shock dimensions "
            f"{expected_shape}."
        )
    return irf_surface


def compute_fevd_shares(
    *,
    accepted_irfs: np.ndarray,
    horizon: int,
    variable_names: Sequence[str] = REQUIRED_VARIABLE_ORDER,
    shock_names: Sequence[str] = SHOCK_ORDER,
) -> np.ndarray:
    """Compute draw-level FEVD shares from accepted structural IRFs through `horizon`."""

    irf_surface = _validate_structural_irf_surface(
        accepted_irfs=accepted_irfs,
        variable_names=variable_names,
        shock_names=shock_names,
        horizon=horizon,
    )
    cumulative_contributions = np.square(irf_surface[:, : horizon + 1, :, :]).sum(axis=1)
    denominator = cumulative_contributions.sum(axis=2, keepdims=True)
    if np.any(denominator <= 0.0):
        raise ValueError(
            "FEVD requires positive cumulative variance contributions for every "
            "draw-variable pair."
        )
    return cumulative_contributions / denominator


def evaluate_locked_fevd_dominance(
    *,
    accepted_irfs: np.ndarray,
    variable_names: Sequence[str] = REQUIRED_VARIABLE_ORDER,
    shock_names: Sequence[str] = SHOCK_ORDER,
    horizon: int = FEVD_DOMINANCE_HORIZON,
    threshold: float = FEVD_DOMINANCE_THRESHOLD,
) -> list[dict[str, Any]]:
    """Evaluate the locked FEVD dominance mapping at the provided horizon and threshold."""

    if threshold <= 0.0:
        raise ValueError("threshold must be > 0.")

    fevd_shares = compute_fevd_shares(
        accepted_irfs=accepted_irfs,
        horizon=horizon,
        variable_names=variable_names,
        shock_names=shock_names,
    )
    variable_index_by_name = {
        variable_name: variable_index
        for variable_index, variable_name in enumerate(REQUIRED_VARIABLE_ORDER)
    }
    shock_index_by_name = {
        shock_name: shock_index for shock_index, shock_name in enumerate(SHOCK_ORDER)
    }

    records: list[dict[str, Any]] = []
    for shock_name, variable_name in LOCKED_FEVD_DOMINANCE_MAPPING:
        share_draws = fevd_shares[
            :, variable_index_by_name[variable_name], shock_index_by_name[shock_name]
        ]
        draw_count = int(share_draws.shape[0])
        passed_mask = share_draws >= threshold
        if draw_count == 0:
            pass_draw_count = 0
            pass_draw_share = None
            min_share = None
            max_share = None
            mean_share = None
            median_share = None
            all_draws_pass = False
        else:
            pass_draw_count = int(np.count_nonzero(passed_mask))
            pass_draw_share = float(pass_draw_count / draw_count)
            min_share = float(np.min(share_draws))
            max_share = float(np.max(share_draws))
            mean_share = float(np.mean(share_draws))
            median_share = float(np.median(share_draws))
            all_draws_pass = bool(np.all(passed_mask))

        records.append(
            {
                "shock_name": shock_name,
                "variable_name": variable_name,
                "horizon": int(horizon),
                "threshold": float(threshold),
                "draw_count": draw_count,
                "pass_draw_count": pass_draw_count,
                "pass_draw_share": pass_draw_share,
                "min_share": min_share,
                "max_share": max_share,
                "mean_share": mean_share,
                "median_share": median_share,
                "all_draws_pass": all_draws_pass,
            }
        )
    return records
