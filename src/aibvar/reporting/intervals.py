"""Shared interval summarization helpers for reporting surfaces."""

from __future__ import annotations

from typing import Any

import numpy as np


INTERVAL_LOWER_PERCENTILE = 16.0
POINT_ESTIMATE_PERCENTILE = 50.0
INTERVAL_UPPER_PERCENTILE = 84.0


def summarize_draw_vector(draw_values: np.ndarray) -> dict[str, Any]:
    """Summarize one draw vector into the shared p16/p50/p84 contract."""
    values = np.asarray(draw_values, dtype=float)
    if values.ndim == 0:
        values = values.reshape(1)
    finite_values = values[np.isfinite(values)]
    total_draw_count = int(values.shape[0])
    valid_draw_count = int(finite_values.shape[0])
    valid_draws_share = (
        0.0 if total_draw_count == 0 else float(valid_draw_count / total_draw_count)
    )
    if valid_draw_count == 0:
        return {
            "point_estimate": None,
            "interval_lower": None,
            "interval_upper": None,
            "total_draw_count": total_draw_count,
            "valid_draw_count": valid_draw_count,
            "valid_draws_share": valid_draws_share,
        }
    quantiles = np.percentile(
        finite_values,
        [
            POINT_ESTIMATE_PERCENTILE,
            INTERVAL_LOWER_PERCENTILE,
            INTERVAL_UPPER_PERCENTILE,
        ],
    )
    return {
        "point_estimate": float(quantiles[0]),
        "interval_lower": float(quantiles[1]),
        "interval_upper": float(quantiles[2]),
        "total_draw_count": total_draw_count,
        "valid_draw_count": valid_draw_count,
        "valid_draws_share": valid_draws_share,
    }


def summarize_draw_path(draw_surface: np.ndarray) -> dict[str, np.ndarray]:
    """Summarize one draw-by-horizon surface into p16/p50/p84 paths."""
    values = np.asarray(draw_surface, dtype=float)
    if values.ndim != 2:
        raise ValueError("draw_surface must be a 2D draw-by-horizon array.")
    horizon_count = int(values.shape[1])
    point_estimate = np.full(horizon_count, np.nan, dtype=float)
    interval_lower = np.full(horizon_count, np.nan, dtype=float)
    interval_upper = np.full(horizon_count, np.nan, dtype=float)
    valid_draw_count = np.zeros(horizon_count, dtype=int)
    total_draw_count = int(values.shape[0])

    for horizon_index in range(horizon_count):
        summary = summarize_draw_vector(values[:, horizon_index])
        valid_draw_count[horizon_index] = int(summary["valid_draw_count"])
        if summary["point_estimate"] is None:
            continue
        point_estimate[horizon_index] = float(summary["point_estimate"])
        interval_lower[horizon_index] = float(summary["interval_lower"])
        interval_upper[horizon_index] = float(summary["interval_upper"])

    return {
        "point_estimate": point_estimate,
        "interval_lower": interval_lower,
        "interval_upper": interval_upper,
        "valid_draw_count": valid_draw_count,
        "total_draw_count": np.full(horizon_count, total_draw_count, dtype=int),
    }
