"""Phase 6 ERPT metrics from persisted structural IRFs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

from aibvar.reporting.intervals import summarize_draw_vector


ERPT_ASSUMPTION_REFERENCE = (
    ".agent/references/Phase6_ERPT_Mechanics_Assumption_2026-03-15.md"
)
LOCKED_REPORT_HORIZONS: tuple[int, ...] = (3, 6, 12, 24, 48)
METRIC_TYPE_MERPT = "merpt"
METRIC_TYPE_CUMULATIVE_ERPT = "cumulative_erpt"


@dataclass(frozen=True)
class ERPTComputationResult:
    """Draw-level ERPT outputs for one required regime."""

    report_horizons: tuple[int, ...]
    cumulative_pi: np.ndarray
    cumulative_ex: np.ndarray
    absolute_cumulative_ex: np.ndarray
    merpt_draws: np.ndarray
    cumulative_erpt_draws: np.ndarray
    cumulative_validity_mask: np.ndarray
    cumulative_thresholds: np.ndarray


def validate_report_horizons(report_horizons: Sequence[int]) -> tuple[int, ...]:
    """Validate the locked Phase 6 report horizons."""
    normalized = tuple(int(value) for value in report_horizons)
    if normalized != LOCKED_REPORT_HORIZONS:
        raise ValueError(
            "Phase 6 requires erpt.report_horizons to equal "
            f"{list(LOCKED_REPORT_HORIZONS)}."
        )
    return normalized


def _build_summary_record(
    *,
    regime: str,
    exchange_rate_variant: str,
    horizon: int,
    metric_type: str,
    valid_values: np.ndarray,
    total_draws: int,
) -> dict[str, Any]:
    summary = summarize_draw_vector(valid_values)
    valid_draws_share = (
        0.0 if total_draws == 0 else float(summary["valid_draw_count"] / total_draws)
    )

    return {
        "regime": regime,
        "exchange_rate_variant": exchange_rate_variant,
        "horizon": int(horizon),
        "metric_type": metric_type,
        "point_estimate": summary["point_estimate"],
        "interval_lower": summary["interval_lower"],
        "interval_upper": summary["interval_upper"],
        "valid_draws_share": valid_draws_share,
    }


def compute_regime_erpt(
    *,
    accepted_irfs: np.ndarray,
    report_horizons: Sequence[int],
    cumulative_denominator_floor_pp: float,
    variable_names: Sequence[str],
    shock_names: Sequence[str],
) -> ERPTComputationResult:
    """Compute draw-level MERPT and cumulative ERPT for one regime."""
    horizons = validate_report_horizons(report_horizons)
    irfs = np.asarray(accepted_irfs, dtype=float)
    if irfs.ndim != 4:
        raise ValueError("accepted_irfs must be a 4D array.")
    if irfs.shape[1] <= max(horizons):
        raise ValueError("accepted_irfs do not extend to the required Phase 6 horizons.")

    variable_order = tuple(str(value) for value in variable_names)
    shock_order = tuple(str(value) for value in shock_names)
    try:
        inflation_index = variable_order.index("pi")
        exchange_rate_index = variable_order.index("ex")
        fx_shock_index = shock_order.index("fx")
    except ValueError as exc:
        raise ValueError(
            "Phase 6 requires variable_names to contain 'pi'/'ex' and shock_names to "
            "contain 'fx'."
        ) from exc

    inflation_response = irfs[:, :, inflation_index, fx_shock_index]
    exchange_rate_response = irfs[:, :, exchange_rate_index, fx_shock_index]
    cumulative_pi_full = np.cumsum(inflation_response, axis=1)
    cumulative_ex_full = np.cumsum(exchange_rate_response, axis=1)

    horizon_index = np.asarray(horizons, dtype=int)
    cumulative_pi = cumulative_pi_full[:, horizon_index]
    cumulative_ex = cumulative_ex_full[:, horizon_index]
    absolute_cumulative_ex = np.abs(cumulative_ex)

    running_max_denominator = np.maximum.accumulate(np.abs(cumulative_ex_full), axis=1)[
        :, horizon_index
    ]
    merpt_draws = np.full(cumulative_pi.shape, np.nan, dtype=float)
    merpt_validity = np.isfinite(cumulative_pi) & np.isfinite(running_max_denominator)
    merpt_validity &= running_max_denominator > 0.0
    merpt_draws[merpt_validity] = (
        cumulative_pi[merpt_validity] / running_max_denominator[merpt_validity]
    )

    cumulative_erpt_draws = np.full(cumulative_pi.shape, np.nan, dtype=float)
    cumulative_validity_mask = np.zeros(cumulative_pi.shape, dtype=bool)
    cumulative_thresholds = np.empty(len(horizons), dtype=float)
    for horizon_position in range(len(horizons)):
        regime_abs_denominator = absolute_cumulative_ex[:, horizon_position]
        finite_denominator = regime_abs_denominator[np.isfinite(regime_abs_denominator)]
        if finite_denominator.size == 0:
            epsilon_h = float(cumulative_denominator_floor_pp)
        else:
            epsilon_h = max(
                float(cumulative_denominator_floor_pp),
                float(np.percentile(finite_denominator, 10.0)),
            )
        cumulative_thresholds[horizon_position] = epsilon_h
        valid_mask = np.isfinite(cumulative_pi[:, horizon_position]) & np.isfinite(
            cumulative_ex[:, horizon_position]
        )
        valid_mask &= regime_abs_denominator >= epsilon_h
        cumulative_validity_mask[:, horizon_position] = valid_mask
        cumulative_erpt_draws[valid_mask, horizon_position] = (
            cumulative_pi[valid_mask, horizon_position]
            / cumulative_ex[valid_mask, horizon_position]
        )

    return ERPTComputationResult(
        report_horizons=horizons,
        cumulative_pi=cumulative_pi,
        cumulative_ex=cumulative_ex,
        absolute_cumulative_ex=absolute_cumulative_ex,
        merpt_draws=merpt_draws,
        cumulative_erpt_draws=cumulative_erpt_draws,
        cumulative_validity_mask=cumulative_validity_mask,
        cumulative_thresholds=cumulative_thresholds,
    )


def build_erpt_summary_records(
    *, regime: str, exchange_rate_variant: str, computation: ERPTComputationResult
) -> list[dict[str, Any]]:
    """Build the Phase 6 summary contract rows for one regime."""
    total_draws = int(computation.merpt_draws.shape[0])
    records: list[dict[str, Any]] = []
    for horizon_position, horizon in enumerate(computation.report_horizons):
        merpt_values = computation.merpt_draws[:, horizon_position]
        merpt_values = merpt_values[np.isfinite(merpt_values)]
        records.append(
            _build_summary_record(
                regime=regime,
                exchange_rate_variant=exchange_rate_variant,
                horizon=horizon,
                metric_type=METRIC_TYPE_MERPT,
                valid_values=merpt_values,
                total_draws=total_draws,
            )
        )

        cumulative_values = computation.cumulative_erpt_draws[:, horizon_position]
        cumulative_values = cumulative_values[
            computation.cumulative_validity_mask[:, horizon_position]
        ]
        records.append(
            _build_summary_record(
                regime=regime,
                exchange_rate_variant=exchange_rate_variant,
                horizon=horizon,
                metric_type=METRIC_TYPE_CUMULATIVE_ERPT,
                valid_values=cumulative_values,
                total_draws=total_draws,
            )
        )
    return records
