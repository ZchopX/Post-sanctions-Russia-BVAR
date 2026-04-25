"""Structural IRF generation from reduced-form VAR draws."""

from __future__ import annotations

import numpy as np


def build_var_companion_matrix(
    *, coefficient_matrix: np.ndarray, variable_count: int, lag_order: int
) -> np.ndarray:
    """Build the VAR companion matrix from one coefficient draw."""
    if variable_count <= 0:
        raise ValueError("variable_count must be >= 1.")
    if lag_order <= 0:
        raise ValueError("lag_order must be >= 1.")

    coefficients = np.asarray(coefficient_matrix, dtype=float)
    expected_shape = (1 + (variable_count * lag_order), variable_count)
    if coefficients.shape != expected_shape:
        raise ValueError(
            "coefficient_matrix must have shape "
            f"{expected_shape} for the provided variable_count and lag_order."
        )

    state_dimension = variable_count * lag_order
    companion = np.zeros((state_dimension, state_dimension), dtype=float)
    for lag_index in range(lag_order):
        row_start = 1 + (lag_index * variable_count)
        row_stop = row_start + variable_count
        lag_block = coefficients[row_start:row_stop, :].T
        column_start = lag_index * variable_count
        column_stop = column_start + variable_count
        companion[:variable_count, column_start:column_stop] = lag_block

    if lag_order > 1:
        companion[variable_count:, :-variable_count] = np.eye(
            variable_count * (lag_order - 1), dtype=float
        )
    return companion


def generate_structural_irfs(
    *,
    coefficient_matrix: np.ndarray,
    impact_matrix: np.ndarray,
    lag_order: int,
    horizon: int,
) -> np.ndarray:
    """Generate structural IRFs for all variables and shocks from horizon 0..horizon."""
    if horizon < 0:
        raise ValueError("horizon must be >= 0.")

    impact = np.asarray(impact_matrix, dtype=float)
    if impact.ndim != 2 or impact.shape[0] != impact.shape[1]:
        raise ValueError("impact_matrix must be a square two-dimensional array.")

    variable_count = impact.shape[0]
    companion = build_var_companion_matrix(
        coefficient_matrix=coefficient_matrix,
        variable_count=variable_count,
        lag_order=lag_order,
    )
    selector = np.zeros((variable_count, variable_count * lag_order), dtype=float)
    selector[:, :variable_count] = np.eye(variable_count, dtype=float)

    irfs = np.empty((horizon + 1, variable_count, variable_count), dtype=float)
    companion_power = np.eye(variable_count * lag_order, dtype=float)
    injector = selector.T
    for horizon_index in range(horizon + 1):
        irfs[horizon_index] = selector @ companion_power @ injector @ impact
        companion_power = companion @ companion_power
    return irfs
