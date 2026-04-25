"""Phase 6 warning payload builders."""

from __future__ import annotations

import json
from typing import Any, Sequence

import numpy as np


WARNING_CODE_DENOM_SMALL = "WARN_ERPT_DENOM_SMALL"
WARNING_CODE_EFFECTIVE_SAMPLE = "WARN_ERPT_EFFECTIVE_SAMPLE"


def _summarize_absolute_cumulative_denominator(values: np.ndarray) -> str:
    finite_values = np.asarray(values, dtype=float)
    finite_values = finite_values[np.isfinite(finite_values)]
    if finite_values.size == 0:
        summary = {
            "count": 0,
            "min": None,
            "p10": None,
            "median": None,
            "p90": None,
            "max": None,
        }
    else:
        summary = {
            "count": int(finite_values.size),
            "min": float(np.min(finite_values)),
            "p10": float(np.percentile(finite_values, 10.0)),
            "median": float(np.percentile(finite_values, 50.0)),
            "p90": float(np.percentile(finite_values, 90.0)),
            "max": float(np.max(finite_values)),
        }
    return json.dumps(summary, ensure_ascii=True)


def _build_warning_row(
    *,
    warning_code: str,
    regime: str,
    horizon: int,
    affected_draws: int,
    total_draws: int,
    threshold_value: float,
    absolute_cumulative_denominator: np.ndarray,
    timestamp: str,
) -> dict[str, Any]:
    valid_draws = total_draws - affected_draws
    affected_share = 0.0 if total_draws == 0 else affected_draws / total_draws
    valid_draws_share = 0.0 if total_draws == 0 else valid_draws / total_draws
    return {
        "warning_code": warning_code,
        "regime": regime,
        "horizon": int(horizon),
        "affected_draws": int(affected_draws),
        "total_draws": int(total_draws),
        "affected_share": float(affected_share),
        "threshold_value": float(threshold_value),
        "valid_draws": int(valid_draws),
        "valid_draws_share": float(valid_draws_share),
        "abs_cum_ex_summary": _summarize_absolute_cumulative_denominator(
            absolute_cumulative_denominator
        ),
        "timestamp": timestamp,
    }


def build_denominator_warning_rows(
    *,
    regime: str,
    report_horizons: Sequence[int],
    absolute_cumulative_ex: np.ndarray,
    cumulative_validity_mask: np.ndarray,
    cumulative_thresholds: np.ndarray,
    timestamp: str,
) -> list[dict[str, Any]]:
    """Build `WARN_ERPT_DENOM_SMALL` rows from draw-level validity masks."""
    rows: list[dict[str, Any]] = []
    total_draws = int(absolute_cumulative_ex.shape[0])
    for horizon_position, horizon in enumerate(report_horizons):
        affected_draws = total_draws - int(
            np.sum(cumulative_validity_mask[:, horizon_position], dtype=int)
        )
        if affected_draws <= 0:
            continue
        rows.append(
            _build_warning_row(
                warning_code=WARNING_CODE_DENOM_SMALL,
                regime=regime,
                horizon=int(horizon),
                affected_draws=affected_draws,
                total_draws=total_draws,
                threshold_value=float(cumulative_thresholds[horizon_position]),
                absolute_cumulative_denominator=absolute_cumulative_ex[:, horizon_position],
                timestamp=timestamp,
            )
        )
    return rows


def build_effective_sample_warning_rows(
    *,
    regime: str,
    report_horizons: Sequence[int],
    absolute_cumulative_ex: np.ndarray,
    cumulative_validity_mask: np.ndarray,
    cumulative_thresholds: np.ndarray,
    timestamp: str,
) -> list[dict[str, Any]]:
    """Build `WARN_ERPT_EFFECTIVE_SAMPLE` rows from dropped cumulative ERPT draws."""
    rows: list[dict[str, Any]] = []
    total_draws = int(absolute_cumulative_ex.shape[0])
    for horizon_position, horizon in enumerate(report_horizons):
        valid_draws = int(np.sum(cumulative_validity_mask[:, horizon_position], dtype=int))
        if total_draws == 0 or valid_draws == total_draws:
            continue
        rows.append(
            _build_warning_row(
                warning_code=WARNING_CODE_EFFECTIVE_SAMPLE,
                regime=regime,
                horizon=int(horizon),
                affected_draws=total_draws - valid_draws,
                total_draws=total_draws,
                threshold_value=float(cumulative_thresholds[horizon_position]),
                absolute_cumulative_denominator=absolute_cumulative_ex[:, horizon_position],
                timestamp=timestamp,
            )
        )
    return rows
