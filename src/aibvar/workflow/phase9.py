"""Phase 9 rolling persistence and anchor-window ERPT workflow helpers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd

from aibvar._config import (
    load_run_metadata_exchange_rate_provenance,
    parse_month_end,
    read_required,
)
from aibvar.metrics.erpt import (
    LOCKED_REPORT_HORIZONS,
    METRIC_TYPE_CUMULATIVE_ERPT,
    METRIC_TYPE_MERPT,
    build_erpt_summary_records,
    compute_regime_erpt,
)
from aibvar.metrics.persistence import (
    METRIC_TYPE_AR1_COEFFICIENT,
    METRIC_TYPE_SUM_AR_COEFFICIENTS,
    compute_half_life,
    fit_autoregression,
    select_bic_autoregression,
    simulate_recursive_wild_bootstrap_series,
)
from aibvar.model.bvar import VARIABLE_ORDER, VARSample, fit_fixed_sample_bvar
from aibvar.reporting.intervals import summarize_draw_vector
from aibvar.reporting.warnings import (
    build_denominator_warning_rows,
    build_effective_sample_warning_rows,
)
from aibvar.workflow.phase4 import StructuralSurfaceInput, process_structural_surface
from aibvar.workflow.runtime_paths import RuntimePaths


PHASE9_PHASE_NAME = "phase9_rolling_persistence_and_anchor_erpt"
PHASE9_STATUS_COMPLETED = "COMPLETED"
PHASE9_STATUS_COMPLETED_PARTIAL_OUTPUTS = "COMPLETED_PARTIAL_OUTPUTS"
PHASE9_STATUS_FAILED_NO_EXTENSION_OUTPUTS = "FAILED_NO_EXTENSION_OUTPUTS"
ROLLING_STATUS_COMPLETED = "COMPLETED"
ROLLING_STATUS_SKIPPED_INSUFFICIENT_TRAILING_ROWS = "SKIPPED_INSUFFICIENT_TRAILING_ROWS"
ROLLING_STATUS_FAILED_ESTIMATION_ERROR = "FAILED_ESTIMATION_ERROR"
ANCHOR_STATUS_COMPLETED = "COMPLETED"
ANCHOR_STATUS_SKIPPED_ANCHOR_DATE_NOT_IN_PANEL = "SKIPPED_ANCHOR_DATE_NOT_IN_PANEL"
ANCHOR_STATUS_SKIPPED_INSUFFICIENT_TRAILING_ROWS = "SKIPPED_INSUFFICIENT_TRAILING_ROWS"
ANCHOR_STATUS_FAILED_ZERO_STRUCTURAL_DRAWS = "FAILED_ZERO_STRUCTURAL_DRAWS"
ANCHOR_STATUS_FAILED_ESTIMATION_ERROR = "FAILED_ESTIMATION_ERROR"
EXPECTED_TRANSFORMED_PANEL_COLUMNS: list[str] = ["date", "pi", "i", "y", "ex"]
ROLLING_METRIC_HALF_LIFE = "half_life"
ROLLING_METRIC_TYPES: tuple[str, ...] = (
    METRIC_TYPE_AR1_COEFFICIENT,
    METRIC_TYPE_SUM_AR_COEFFICIENTS,
    ROLLING_METRIC_HALF_LIFE,
)
PRIMARY_EXTENSION_HORIZONS: tuple[int, ...] = (3, 6, 12)
ROLLING_CSV_COLUMNS: list[str] = [
    "window_length",
    "window_start_date",
    "window_end_date",
    "exchange_rate_variant",
    "metric_type",
    "point_estimate",
    "observed_sample_value",
    "point_estimate_source",
    "interval_lower",
    "interval_upper",
    "valid_draws_share",
    "status",
    "failure_reason",
    "available_row_count",
    "selected_lag_order",
]
ANCHOR_SUMMARY_CSV_COLUMNS: list[str] = [
    "anchor_id",
    "anchor_source",
    "anchor_end_date",
    "window_start_date",
    "window_end_date",
    "status",
    "failure_reason",
    "exchange_rate_variant",
    "horizon",
    "horizon_role",
    "is_primary_horizon",
    "metric_type",
    "point_estimate",
    "interval_lower",
    "interval_upper",
    "valid_draws_share",
]
ANCHOR_WARNING_CSV_COLUMNS: list[str] = [
    "anchor_id",
    "anchor_source",
    "anchor_end_date",
    "window_start_date",
    "window_end_date",
    "status",
    "horizon_role",
    "is_primary_horizon",
    "warning_code",
    "regime",
    "horizon",
    "affected_draws",
    "total_draws",
    "affected_share",
    "threshold_value",
    "valid_draws",
    "valid_draws_share",
    "abs_cum_ex_summary",
    "timestamp",
]


@dataclass(frozen=True)
class Phase9ExtensionResult:
    """Phase 9 output summary for workflow orchestration."""

    phase9_status: str
    failure_reason: str | None
    artifact_paths: dict[str, Path]


def _load_json_file(path: Path) -> dict[str, Any]:
    parsed = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return parsed


def _load_transformed_panel(path: Path) -> pd.DataFrame:
    panel = pd.read_csv(path, parse_dates=["date"])
    if list(panel.columns) != EXPECTED_TRANSFORMED_PANEL_COLUMNS:
        raise ValueError(
            "Phase 9 requires transformed_panel.csv columns "
            f"{EXPECTED_TRANSFORMED_PANEL_COLUMNS}."
        )
    if panel.empty:
        raise ValueError("Phase 9 requires a non-empty transformed panel.")
    return panel.sort_values("date", kind="stable").reset_index(drop=True)


def _forward_slash_relative_path(base_dir: Path, target_path: Path) -> str:
    return target_path.relative_to(base_dir).as_posix()


def _phase9_seed(*, base_seed: int, namespace: int, value: int) -> int:
    seed_sequence = np.random.SeedSequence([int(base_seed), int(namespace), int(value)])
    return int(seed_sequence.generate_state(1, dtype=np.uint32)[0])


def _summarize_persistence_draws(
    draw_values: np.ndarray,
) -> tuple[float | None, float | None, float | None, float]:
    summary = summarize_draw_vector(np.asarray(draw_values, dtype=float))
    return (
        summary["point_estimate"],
        summary["interval_lower"],
        summary["interval_upper"],
        float(summary["valid_draws_share"]),
    )


def _build_anchor_draw_payload_keys(anchor_id: str) -> dict[str, str]:
    anchor_key = _sanitize_anchor_key(anchor_id)
    return {
        "merpt": f"merpt_{anchor_key}",
        "cumulative_erpt": f"cumulative_erpt_{anchor_key}",
        "cumulative_validity_mask": f"cumulative_validity_mask_{anchor_key}",
        "cumulative_thresholds": f"cumulative_thresholds_{anchor_key}",
    }


def _build_anchor_horizon_metadata(horizon: int) -> dict[str, Any]:
    is_primary_horizon = int(horizon) in PRIMARY_EXTENSION_HORIZONS
    return {
        "horizon_role": "primary" if is_primary_horizon else "secondary",
        "is_primary_horizon": bool(is_primary_horizon),
    }


def _write_contract_csv(
    *, csv_path: Path, rows: list[dict[str, Any]], columns: list[str]
) -> None:
    pd.DataFrame(rows, columns=columns).to_csv(csv_path, index=False)


def _write_empty_anchor_draw_payload(
    *,
    anchor_draw_arrays: dict[str, np.ndarray],
    draw_payload_keys: Mapping[str, str],
    report_horizon_count: int,
) -> None:
    anchor_draw_arrays[draw_payload_keys["merpt"]] = np.empty(
        (0, report_horizon_count), dtype=float
    )
    anchor_draw_arrays[draw_payload_keys["cumulative_erpt"]] = np.empty(
        (0, report_horizon_count), dtype=float
    )
    anchor_draw_arrays[draw_payload_keys["cumulative_validity_mask"]] = np.empty(
        (0, report_horizon_count), dtype=bool
    )
    anchor_draw_arrays[draw_payload_keys["cumulative_thresholds"]] = np.empty(
        report_horizon_count, dtype=float
    )


def _build_rolling_metric_rows(
    *,
    window_length: int,
    window_start_date: pd.Timestamp | None,
    window_end_date: pd.Timestamp,
    exchange_rate_variant: str,
    status: str,
    failure_reason: str | None,
    available_row_count: int,
    selected_lag_order: int | None,
    point_estimates: Mapping[str, float | None],
    observed_sample_values: Mapping[str, float | None],
    interval_bounds: Mapping[str, tuple[float | None, float | None]],
    valid_draws_share_by_metric: Mapping[str, float],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for metric_type in ROLLING_METRIC_TYPES:
        interval_lower, interval_upper = interval_bounds[metric_type]
        rows.append(
            {
                "window_length": int(window_length),
                "window_start_date": (
                    None if window_start_date is None else window_start_date.date().isoformat()
                ),
                "window_end_date": window_end_date.date().isoformat(),
                "exchange_rate_variant": exchange_rate_variant,
                "metric_type": metric_type,
                "point_estimate": point_estimates[metric_type],
                "observed_sample_value": observed_sample_values[metric_type],
                "point_estimate_source": (
                    None
                    if point_estimates[metric_type] is None
                    else "bootstrap_median"
                ),
                "interval_lower": interval_lower,
                "interval_upper": interval_upper,
                "status": status,
                "failure_reason": failure_reason,
                "available_row_count": int(available_row_count),
                "selected_lag_order": selected_lag_order,
                "valid_draws_share": valid_draws_share_by_metric[metric_type],
            }
        )
    return rows


def _build_empty_anchor_summary_records(
    *,
    anchor_id: str,
    anchor_source: str,
    anchor_end_date: pd.Timestamp,
    window_start_date: pd.Timestamp | None,
    window_end_date: pd.Timestamp | None,
    exchange_rate_variant: str,
    status: str,
    failure_reason: str | None,
    report_horizons: tuple[int, ...],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for horizon in report_horizons:
        for metric_type in (METRIC_TYPE_MERPT, METRIC_TYPE_CUMULATIVE_ERPT):
            rows.append(
                {
                    "anchor_id": anchor_id,
                    "anchor_source": anchor_source,
                    "anchor_end_date": anchor_end_date.date().isoformat(),
                    "window_start_date": (
                        None if window_start_date is None else window_start_date.date().isoformat()
                    ),
                    "window_end_date": (
                        None if window_end_date is None else window_end_date.date().isoformat()
                    ),
                    "status": status,
                    "failure_reason": failure_reason,
                    "exchange_rate_variant": exchange_rate_variant,
                    "horizon": int(horizon),
                    **_build_anchor_horizon_metadata(horizon),
                    "metric_type": metric_type,
                    "point_estimate": None,
                    "interval_lower": None,
                    "interval_upper": None,
                    "valid_draws_share": 0.0,
                }
            )
    return rows


def build_anchor_registry(
    *, transformed_panel: pd.DataFrame, config: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """Build the ordered Phase 9 anchor registry from config plus the panel max date."""
    raw_fixed_anchor_end_dates = read_required(
        config, "phase9.anchor_erpt.fixed_anchor_end_dates"
    )
    include_latest_available_anchor = bool(
        read_required(config, "phase9.anchor_erpt.include_latest_available_anchor")
    )
    anchor_by_date: dict[pd.Timestamp, dict[str, Any]] = {}
    for raw_anchor_end_date in raw_fixed_anchor_end_dates:
        normalized_anchor_end_date = parse_month_end(
            value=str(raw_anchor_end_date),
            config_key="phase9.anchor_erpt.fixed_anchor_end_dates",
        )
        if normalized_anchor_end_date in anchor_by_date:
            continue
        month_label = normalized_anchor_end_date.strftime("%Y-%m")
        anchor_by_date[normalized_anchor_end_date] = {
            "anchor_id": f"anchor_{month_label.replace('-', '_')}",
            "anchor_source": "fixed",
            "anchor_end_date": normalized_anchor_end_date,
        }

    if include_latest_available_anchor:
        latest_available_anchor = pd.Timestamp(transformed_panel["date"].max())
        latest_available_anchor = latest_available_anchor.to_period("M").to_timestamp("M")
        if latest_available_anchor not in anchor_by_date:
            anchor_by_date[latest_available_anchor] = {
                "anchor_id": "latest_available",
                "anchor_source": "latest_available",
                "anchor_end_date": latest_available_anchor,
            }

    return [
        anchor_by_date[anchor_end_date]
        for anchor_end_date in sorted(anchor_by_date.keys())
    ]


def _build_rolling_persistence_surface(
    *,
    transformed_panel: pd.DataFrame,
    config: Mapping[str, Any],
    exchange_rate_variant: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rolling_window_lengths = tuple(
        int(value) for value in read_required(config, "phase9.rolling_persistence.windows")
    )
    bootstrap_replications = int(
        read_required(config, "phase9.rolling_persistence.bootstrap_replications")
    )
    p_max = int(read_required(config, "persistence.p_max"))
    base_seed = int(read_required(config, "random.seed"))

    rolling_statuses: list[dict[str, Any]] = []
    rolling_csv_rows: list[dict[str, Any]] = []
    for window_length in rolling_window_lengths:
        for end_index, window_end_date in enumerate(
            transformed_panel["date"].tolist(), start=1
        ):
            window_end_timestamp = pd.Timestamp(window_end_date)
            available_row_count = int(end_index)
            start_index = end_index - window_length
            if start_index < 0:
                failure_reason = (
                    "INSUFFICIENT_TRAILING_ROWS: rolling window requires "
                    f"{window_length} rows but only {available_row_count} are available."
                )
                metric_rows = _build_rolling_metric_rows(
                    window_length=window_length,
                    window_start_date=None,
                    window_end_date=window_end_timestamp,
                    exchange_rate_variant=exchange_rate_variant,
                    status=ROLLING_STATUS_SKIPPED_INSUFFICIENT_TRAILING_ROWS,
                    failure_reason=failure_reason,
                    available_row_count=available_row_count,
                    selected_lag_order=None,
                    point_estimates={metric_type: None for metric_type in ROLLING_METRIC_TYPES},
                    observed_sample_values={
                        metric_type: None for metric_type in ROLLING_METRIC_TYPES
                    },
                    interval_bounds={
                        metric_type: (None, None) for metric_type in ROLLING_METRIC_TYPES
                    },
                    valid_draws_share_by_metric={
                        metric_type: 0.0 for metric_type in ROLLING_METRIC_TYPES
                    },
                )
                rolling_statuses.append(
                    {
                        "window_length": int(window_length),
                        "window_start_date": None,
                        "window_end_date": window_end_timestamp.date().isoformat(),
                        "status": ROLLING_STATUS_SKIPPED_INSUFFICIENT_TRAILING_ROWS,
                        "failure_reason": failure_reason,
                        "available_row_count": available_row_count,
                        "selected_lag_order": None,
                    }
                )
                rolling_csv_rows.extend(metric_rows)
                continue

            window_panel = transformed_panel.iloc[start_index:end_index].reset_index(drop=True)
            window_start_date = pd.Timestamp(window_panel["date"].iloc[0])
            inflation_series = window_panel["pi"].to_numpy(dtype=float)
            try:
                ar1_fit = fit_autoregression(inflation_series, lag_order=1)
                selected_fit = select_bic_autoregression(inflation_series, p_max=p_max)
                ar1_coefficient = float(ar1_fit.coefficients[0])
                sum_ar_coefficients = float(np.sum(selected_fit.coefficients))
                half_life = compute_half_life(ar1_coefficient)

                ar1_draws = np.empty(bootstrap_replications, dtype=float)
                sum_ar_draws = np.empty(bootstrap_replications, dtype=float)
                half_life_draws = np.empty(bootstrap_replications, dtype=float)
                bootstrap_seed_base = _phase9_seed(
                    base_seed=base_seed,
                    namespace=91 + window_length,
                    value=int(window_end_timestamp.year * 100 + window_end_timestamp.month),
                )
                for replication_index in range(bootstrap_replications):
                    bootstrap_series = simulate_recursive_wild_bootstrap_series(
                        observed_series=inflation_series,
                        selected_fit=selected_fit,
                        seed=bootstrap_seed_base + replication_index,
                    )
                    bootstrap_selected_fit = select_bic_autoregression(
                        bootstrap_series, p_max=p_max
                    )
                    bootstrap_ar1_fit = fit_autoregression(bootstrap_series, lag_order=1)
                    bootstrap_ar1_coefficient = float(bootstrap_ar1_fit.coefficients[0])
                    bootstrap_half_life = compute_half_life(bootstrap_ar1_coefficient)
                    ar1_draws[replication_index] = bootstrap_ar1_coefficient
                    sum_ar_draws[replication_index] = float(
                        np.sum(bootstrap_selected_fit.coefficients)
                    )
                    half_life_draws[replication_index] = (
                        np.nan if bootstrap_half_life is None else bootstrap_half_life
                    )

                (
                    ar1_point_estimate,
                    ar1_interval_lower,
                    ar1_interval_upper,
                    ar1_valid_draws_share,
                ) = _summarize_persistence_draws(ar1_draws)
                (
                    lag_sum_point_estimate,
                    lag_sum_interval_lower,
                    lag_sum_interval_upper,
                    lag_sum_valid_draws_share,
                ) = _summarize_persistence_draws(sum_ar_draws)
                (
                    half_life_point_estimate,
                    half_life_interval_lower,
                    half_life_interval_upper,
                    half_life_valid_draws_share,
                ) = _summarize_persistence_draws(half_life_draws)

                metric_rows = _build_rolling_metric_rows(
                    window_length=window_length,
                    window_start_date=window_start_date,
                    window_end_date=window_end_timestamp,
                    exchange_rate_variant=exchange_rate_variant,
                    status=ROLLING_STATUS_COMPLETED,
                    failure_reason=None,
                    available_row_count=available_row_count,
                    selected_lag_order=int(selected_fit.lag_order),
                    point_estimates={
                        METRIC_TYPE_AR1_COEFFICIENT: ar1_point_estimate,
                        METRIC_TYPE_SUM_AR_COEFFICIENTS: lag_sum_point_estimate,
                        ROLLING_METRIC_HALF_LIFE: half_life_point_estimate,
                    },
                    observed_sample_values={
                        METRIC_TYPE_AR1_COEFFICIENT: ar1_coefficient,
                        METRIC_TYPE_SUM_AR_COEFFICIENTS: sum_ar_coefficients,
                        ROLLING_METRIC_HALF_LIFE: half_life,
                    },
                    interval_bounds={
                        METRIC_TYPE_AR1_COEFFICIENT: (
                            ar1_interval_lower,
                            ar1_interval_upper,
                        ),
                        METRIC_TYPE_SUM_AR_COEFFICIENTS: (
                            lag_sum_interval_lower,
                            lag_sum_interval_upper,
                        ),
                        ROLLING_METRIC_HALF_LIFE: (
                            half_life_interval_lower,
                            half_life_interval_upper,
                        ),
                    },
                    valid_draws_share_by_metric={
                        METRIC_TYPE_AR1_COEFFICIENT: ar1_valid_draws_share,
                        METRIC_TYPE_SUM_AR_COEFFICIENTS: lag_sum_valid_draws_share,
                        ROLLING_METRIC_HALF_LIFE: half_life_valid_draws_share,
                    },
                )
                rolling_statuses.append(
                    {
                        "window_length": int(window_length),
                        "window_start_date": window_start_date.date().isoformat(),
                        "window_end_date": window_end_timestamp.date().isoformat(),
                        "status": ROLLING_STATUS_COMPLETED,
                        "failure_reason": None,
                        "available_row_count": available_row_count,
                        "selected_lag_order": int(selected_fit.lag_order),
                    }
                )
                rolling_csv_rows.extend(metric_rows)
            except Exception as exc:
                failure_reason = f"{type(exc).__name__}: {exc}"
                metric_rows = _build_rolling_metric_rows(
                    window_length=window_length,
                    window_start_date=window_start_date,
                    window_end_date=window_end_timestamp,
                    exchange_rate_variant=exchange_rate_variant,
                    status=ROLLING_STATUS_FAILED_ESTIMATION_ERROR,
                    failure_reason=failure_reason,
                    available_row_count=available_row_count,
                    selected_lag_order=None,
                    point_estimates={metric_type: None for metric_type in ROLLING_METRIC_TYPES},
                    observed_sample_values={
                        metric_type: None for metric_type in ROLLING_METRIC_TYPES
                    },
                    interval_bounds={
                        metric_type: (None, None) for metric_type in ROLLING_METRIC_TYPES
                    },
                    valid_draws_share_by_metric={
                        metric_type: 0.0 for metric_type in ROLLING_METRIC_TYPES
                    },
                )
                rolling_statuses.append(
                    {
                        "window_length": int(window_length),
                        "window_start_date": window_start_date.date().isoformat(),
                        "window_end_date": window_end_timestamp.date().isoformat(),
                        "status": ROLLING_STATUS_FAILED_ESTIMATION_ERROR,
                        "failure_reason": failure_reason,
                        "available_row_count": available_row_count,
                        "selected_lag_order": None,
                    }
                )
                rolling_csv_rows.extend(metric_rows)

    return rolling_statuses, rolling_csv_rows


def _sanitize_anchor_key(anchor_id: str) -> str:
    return "".join(character if character.isalnum() else "_" for character in anchor_id)


def _selected_anchor_horizon_positions(
    phase9_report_horizons: tuple[int, ...],
) -> list[int]:
    full_horizons = list(LOCKED_REPORT_HORIZONS)
    return [full_horizons.index(horizon) for horizon in phase9_report_horizons]


def _load_phase9_continuity_inputs(paths: RuntimePaths) -> dict[str, Any]:
    continuity_inputs: dict[str, Any] = {
        "required_input_artifacts": ["data/transformed_panel.csv"],
        "optional_continuity_artifacts_present": [],
    }

    selection_path = paths.run_artifact_dirs["models"] / "transition_window_selection.json"
    if selection_path.exists():
        selection_payload = _load_json_file(selection_path)
        continuity_inputs["optional_continuity_artifacts_present"].append(
            "models/transition_window_selection.json"
        )
        continuity_inputs["transition_window_selection"] = {
            "selection_status": selection_payload.get("selection_status"),
            "selected_transition_window": selection_payload.get(
                "selected_transition_window"
            ),
            "artifact_path": "models/transition_window_selection.json",
        }

    erpt_path = paths.run_artifact_dirs["erpt"] / "erpt_results.json"
    if erpt_path.exists():
        erpt_payload = _load_json_file(erpt_path)
        continuity_inputs["optional_continuity_artifacts_present"].append(
            "erpt/erpt_results.json"
        )
        continuity_inputs["phase6_erpt"] = {
            "phase6_status": erpt_payload.get("phase6_status"),
            "selected_transition_window": erpt_payload.get("selected_transition_window"),
            "artifact_path": "erpt/erpt_results.json",
        }

    persistence_path = paths.run_artifact_dirs["persistence"] / "persistence_results.json"
    if persistence_path.exists():
        persistence_payload = _load_json_file(persistence_path)
        continuity_inputs["optional_continuity_artifacts_present"].append(
            "persistence/persistence_results.json"
        )
        continuity_inputs["phase7_persistence"] = {
            "phase7_status": persistence_payload.get("phase7_status"),
            "selected_transition_window": persistence_payload.get(
                "selected_transition_window"
            ),
            "artifact_path": "persistence/persistence_results.json",
        }

    return continuity_inputs


def _build_anchor_window_surface(
    *,
    transformed_panel: pd.DataFrame,
    config: Mapping[str, Any],
    run_id: str,
    exchange_rate_provenance: Mapping[str, str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, np.ndarray]]:
    trailing_window_months = int(read_required(config, "phase9.anchor_erpt.trailing_window_months"))
    phase9_report_horizons = tuple(
        int(value) for value in read_required(config, "phase9.anchor_erpt.report_horizons")
    )
    full_report_horizons = tuple(
        int(value) for value in read_required(config, "erpt.report_horizons")
    )
    cumulative_denominator_floor_pp = float(
        read_required(config, "erpt.cumulative_denominator_floor_pp")
    )
    lag_order = int(read_required(config, "model.baseline_lag"))
    posterior_draws = int(read_required(config, "model.posterior_draws"))
    base_seed = int(read_required(config, "random.seed"))
    anchor_registry = build_anchor_registry(transformed_panel=transformed_panel, config=config)
    selected_horizon_positions = _selected_anchor_horizon_positions(phase9_report_horizons)

    anchor_statuses: list[dict[str, Any]] = []
    anchor_summary_records: list[dict[str, Any]] = []
    anchor_warning_records: list[dict[str, Any]] = []
    anchor_draw_arrays: dict[str, np.ndarray] = {
        "report_horizons": np.asarray(phase9_report_horizons, dtype=int),
        "anchor_ids": np.asarray([anchor["anchor_id"] for anchor in anchor_registry]),
    }
    timestamp = datetime.now(tz=timezone.utc).isoformat()

    panel_index_by_date = {
        pd.Timestamp(date_value): position
        for position, date_value in enumerate(transformed_panel["date"].tolist())
    }
    for anchor in anchor_registry:
        anchor_id = str(anchor["anchor_id"])
        anchor_source = str(anchor["anchor_source"])
        anchor_end_date = pd.Timestamp(anchor["anchor_end_date"])
        draw_payload_keys = _build_anchor_draw_payload_keys(anchor_id)

        if anchor_end_date not in panel_index_by_date:
            failure_reason = (
                "ANCHOR_DATE_NOT_IN_PANEL: transformed panel does not contain "
                f"{anchor_end_date.date().isoformat()}."
            )
            anchor_statuses.append(
                {
                    "anchor_id": anchor_id,
                    "anchor_source": anchor_source,
                    "anchor_end_date": anchor_end_date.date().isoformat(),
                    "window_start_date": None,
                    "window_end_date": None,
                    "status": ANCHOR_STATUS_SKIPPED_ANCHOR_DATE_NOT_IN_PANEL,
                    "failure_reason": failure_reason,
                    "available_row_count": None,
                    "reduced_form_draw_count": 0,
                    "accepted_structural_draw_count": 0,
                    "draw_payload_keys": draw_payload_keys,
                }
            )
            anchor_summary_records.extend(
                _build_empty_anchor_summary_records(
                    anchor_id=anchor_id,
                    anchor_source=anchor_source,
                    anchor_end_date=anchor_end_date,
                    window_start_date=None,
                    window_end_date=None,
                    exchange_rate_variant=exchange_rate_provenance[
                        "exchange_rate_variant"
                    ],
                    status=ANCHOR_STATUS_SKIPPED_ANCHOR_DATE_NOT_IN_PANEL,
                    failure_reason=failure_reason,
                    report_horizons=phase9_report_horizons,
                )
            )
            _write_empty_anchor_draw_payload(
                anchor_draw_arrays=anchor_draw_arrays,
                draw_payload_keys=draw_payload_keys,
                report_horizon_count=len(phase9_report_horizons),
            )
            continue

        end_index = int(panel_index_by_date[anchor_end_date]) + 1
        start_index = end_index - trailing_window_months
        if start_index < 0:
            failure_reason = (
                "INSUFFICIENT_TRAILING_ROWS: anchor window requires "
                f"{trailing_window_months} rows but only {end_index} are available."
            )
            anchor_statuses.append(
                {
                    "anchor_id": anchor_id,
                    "anchor_source": anchor_source,
                    "anchor_end_date": anchor_end_date.date().isoformat(),
                    "window_start_date": None,
                    "window_end_date": anchor_end_date.date().isoformat(),
                    "status": ANCHOR_STATUS_SKIPPED_INSUFFICIENT_TRAILING_ROWS,
                    "failure_reason": failure_reason,
                    "available_row_count": int(end_index),
                    "reduced_form_draw_count": 0,
                    "accepted_structural_draw_count": 0,
                    "draw_payload_keys": draw_payload_keys,
                }
            )
            anchor_summary_records.extend(
                _build_empty_anchor_summary_records(
                    anchor_id=anchor_id,
                    anchor_source=anchor_source,
                    anchor_end_date=anchor_end_date,
                    window_start_date=None,
                    window_end_date=anchor_end_date,
                    exchange_rate_variant=exchange_rate_provenance[
                        "exchange_rate_variant"
                    ],
                    status=ANCHOR_STATUS_SKIPPED_INSUFFICIENT_TRAILING_ROWS,
                    failure_reason=failure_reason,
                    report_horizons=phase9_report_horizons,
                )
            )
            _write_empty_anchor_draw_payload(
                anchor_draw_arrays=anchor_draw_arrays,
                draw_payload_keys=draw_payload_keys,
                report_horizon_count=len(phase9_report_horizons),
            )
            continue

        window_panel = transformed_panel.iloc[start_index:end_index].reset_index(drop=True)
        window_start_date = pd.Timestamp(window_panel["date"].iloc[0])
        window_end_date = pd.Timestamp(window_panel["date"].iloc[-1])
        try:
            fit_result = fit_fixed_sample_bvar(
                sample=VARSample(
                    panel=window_panel.loc[:, ["date", *VARIABLE_ORDER]].copy(),
                    variable_names=VARIABLE_ORDER,
                ),
                lag_order=lag_order,
                seed=_phase9_seed(
                    base_seed=base_seed,
                    namespace=109,
                    value=int(anchor_end_date.year * 100 + anchor_end_date.month),
                ),
                num_draws=posterior_draws,
            )
            structural_surface = process_structural_surface(
                draw_payload=StructuralSurfaceInput(
                    coefficient_draws=fit_result.draws.coefficient_draws,
                    covariance_draws=fit_result.draws.covariance_draws,
                    variable_names=fit_result.draws.variable_names,
                ),
                config=config,
                run_id=run_id,
                surface_id=anchor_id,
                transition_window=None,
                adequacy_status=None,
                adequacy_threshold_rule=None,
                excluded_from_ranking=None,
                phase_name=PHASE9_PHASE_NAME,
            )
            computation = compute_regime_erpt(
                accepted_irfs=structural_surface.accepted_irfs,
                report_horizons=full_report_horizons,
                cumulative_denominator_floor_pp=cumulative_denominator_floor_pp,
                variable_names=fit_result.draws.variable_names,
                shock_names=structural_surface.payload_metadata["shock_order"],
            )
            reduced_form_draw_count = int(fit_result.draws.coefficient_draws.shape[0])
            accepted_structural_draw_count = int(structural_surface.accepted_irfs.shape[0])
            anchor_status = (
                ANCHOR_STATUS_COMPLETED
                if accepted_structural_draw_count > 0
                else ANCHOR_STATUS_FAILED_ZERO_STRUCTURAL_DRAWS
            )
            failure_reason = None
            if accepted_structural_draw_count == 0:
                failure_reason = (
                    "ZERO_ACCEPTED_STRUCTURAL_DRAWS: anchor window produced no accepted "
                    f"structural draws for {anchor_id}."
                )

            filtered_summary_records = [
                {
                    **record,
                    "anchor_id": anchor_id,
                    "anchor_source": anchor_source,
                    "anchor_end_date": anchor_end_date.date().isoformat(),
                    "window_start_date": window_start_date.date().isoformat(),
                    "window_end_date": window_end_date.date().isoformat(),
                    "status": anchor_status,
                    "failure_reason": failure_reason,
                    **_build_anchor_horizon_metadata(int(record["horizon"])),
                }
                for record in build_erpt_summary_records(
                    regime=anchor_id,
                    exchange_rate_variant=exchange_rate_provenance[
                        "exchange_rate_variant"
                    ],
                    computation=computation,
                )
                if int(record["horizon"]) in phase9_report_horizons
            ]
            filtered_absolute_cumulative_ex = computation.absolute_cumulative_ex[
                :, selected_horizon_positions
            ]
            filtered_validity_mask = computation.cumulative_validity_mask[
                :, selected_horizon_positions
            ]
            filtered_thresholds = computation.cumulative_thresholds[selected_horizon_positions]
            filtered_warning_records = build_denominator_warning_rows(
                regime=anchor_id,
                report_horizons=phase9_report_horizons,
                absolute_cumulative_ex=filtered_absolute_cumulative_ex,
                cumulative_validity_mask=filtered_validity_mask,
                cumulative_thresholds=filtered_thresholds,
                timestamp=timestamp,
            )
            filtered_warning_records.extend(
                build_effective_sample_warning_rows(
                    regime=anchor_id,
                    report_horizons=phase9_report_horizons,
                    absolute_cumulative_ex=filtered_absolute_cumulative_ex,
                    cumulative_validity_mask=filtered_validity_mask,
                    cumulative_thresholds=filtered_thresholds,
                    timestamp=timestamp,
                )
            )
            anchor_warning_records.extend(
                [
                    {
                        **warning_record,
                        "anchor_id": anchor_id,
                        "anchor_source": anchor_source,
                        "anchor_end_date": anchor_end_date.date().isoformat(),
                        "window_start_date": window_start_date.date().isoformat(),
                        "window_end_date": window_end_date.date().isoformat(),
                        "status": anchor_status,
                        **_build_anchor_horizon_metadata(int(warning_record["horizon"])),
                    }
                    for warning_record in filtered_warning_records
                ]
            )
            anchor_summary_records.extend(filtered_summary_records)
            anchor_statuses.append(
                {
                    "anchor_id": anchor_id,
                    "anchor_source": anchor_source,
                    "anchor_end_date": anchor_end_date.date().isoformat(),
                    "window_start_date": window_start_date.date().isoformat(),
                    "window_end_date": window_end_date.date().isoformat(),
                    "status": anchor_status,
                    "failure_reason": failure_reason,
                    "available_row_count": int(window_panel.shape[0]),
                    "reduced_form_draw_count": reduced_form_draw_count,
                    "accepted_structural_draw_count": accepted_structural_draw_count,
                    "draw_payload_keys": draw_payload_keys,
                }
            )
            anchor_draw_arrays[draw_payload_keys["merpt"]] = computation.merpt_draws[
                :, selected_horizon_positions
            ]
            anchor_draw_arrays[draw_payload_keys["cumulative_erpt"]] = (
                computation.cumulative_erpt_draws[:, selected_horizon_positions]
            )
            anchor_draw_arrays[draw_payload_keys["cumulative_validity_mask"]] = (
                filtered_validity_mask
            )
            anchor_draw_arrays[draw_payload_keys["cumulative_thresholds"]] = filtered_thresholds
        except Exception as exc:
            failure_reason = f"{type(exc).__name__}: {exc}"
            anchor_statuses.append(
                {
                    "anchor_id": anchor_id,
                    "anchor_source": anchor_source,
                    "anchor_end_date": anchor_end_date.date().isoformat(),
                    "window_start_date": window_start_date.date().isoformat(),
                    "window_end_date": window_end_date.date().isoformat(),
                    "status": ANCHOR_STATUS_FAILED_ESTIMATION_ERROR,
                    "failure_reason": failure_reason,
                    "available_row_count": int(window_panel.shape[0]),
                    "reduced_form_draw_count": 0,
                    "accepted_structural_draw_count": 0,
                    "draw_payload_keys": draw_payload_keys,
                }
            )
            anchor_summary_records.extend(
                _build_empty_anchor_summary_records(
                    anchor_id=anchor_id,
                    anchor_source=anchor_source,
                    anchor_end_date=anchor_end_date,
                    window_start_date=window_start_date,
                    window_end_date=window_end_date,
                    exchange_rate_variant=exchange_rate_provenance[
                        "exchange_rate_variant"
                    ],
                    status=ANCHOR_STATUS_FAILED_ESTIMATION_ERROR,
                    failure_reason=failure_reason,
                    report_horizons=phase9_report_horizons,
                )
            )
            _write_empty_anchor_draw_payload(
                anchor_draw_arrays=anchor_draw_arrays,
                draw_payload_keys=draw_payload_keys,
                report_horizon_count=len(phase9_report_horizons),
            )

    return anchor_statuses, anchor_summary_records, anchor_warning_records, anchor_draw_arrays


def _phase9_status_has_partial_gaps(
    *,
    rolling_statuses: list[dict[str, Any]],
    anchor_statuses: list[dict[str, Any]],
) -> bool:
    return any(
        status_record["status"] != ROLLING_STATUS_COMPLETED
        for status_record in rolling_statuses
    ) or any(
        status_record["status"] != ANCHOR_STATUS_COMPLETED
        for status_record in anchor_statuses
    )


def write_phase9_artifacts(
    *,
    config: Mapping[str, Any],
    paths: RuntimePaths,
    run_id: str,
    phase2_warnings: list[str],
    phase3_notes: list[str],
) -> Phase9ExtensionResult:
    """Materialize Phase 9 rolling persistence and anchor-window ERPT outputs."""
    reports_dir = paths.run_artifact_dirs["reports"]
    extension_dir = reports_dir / "phase9_extension"
    extension_dir.mkdir(parents=True, exist_ok=True)
    exchange_rate_provenance = load_run_metadata_exchange_rate_provenance(
        paths.run_metadata_path
    )

    transformed_panel = _load_transformed_panel(
        paths.run_artifact_dirs["data"] / "transformed_panel.csv"
    )
    continuity_inputs = _load_phase9_continuity_inputs(paths)
    rolling_statuses, rolling_csv_rows = _build_rolling_persistence_surface(
        transformed_panel=transformed_panel,
        config=config,
        exchange_rate_variant=exchange_rate_provenance["exchange_rate_variant"],
    )
    (
        anchor_statuses,
        anchor_summary_records,
        anchor_warning_records,
        anchor_draw_arrays,
    ) = _build_anchor_window_surface(
        transformed_panel=transformed_panel,
        config=config,
        run_id=run_id,
        exchange_rate_provenance=exchange_rate_provenance,
    )

    rolling_completed_count = sum(
        status_record["status"] == ROLLING_STATUS_COMPLETED for status_record in rolling_statuses
    )
    anchor_completed_count = sum(
        status_record["status"] == ANCHOR_STATUS_COMPLETED for status_record in anchor_statuses
    )
    rolling_incomplete_count = int(len(rolling_statuses) - rolling_completed_count)
    anchor_incomplete_count = int(len(anchor_statuses) - anchor_completed_count)
    if rolling_completed_count == 0 and anchor_completed_count == 0:
        phase9_status = PHASE9_STATUS_FAILED_NO_EXTENSION_OUTPUTS
        failure_reason = (
            "Phase 9 did not produce any completed rolling persistence windows or "
            "anchor-window ERPT estimates."
        )
    elif _phase9_status_has_partial_gaps(
        rolling_statuses=rolling_statuses,
        anchor_statuses=anchor_statuses,
    ):
        phase9_status = PHASE9_STATUS_COMPLETED_PARTIAL_OUTPUTS
        failure_reason = None
    else:
        phase9_status = PHASE9_STATUS_COMPLETED
        failure_reason = None

    rolling_csv_path = extension_dir / "rolling_persistence_series.csv"
    anchor_summary_csv_path = extension_dir / "anchor_window_erpt_summary_tables.csv"
    anchor_warning_csv_path = extension_dir / "anchor_window_erpt_warning_log.csv"
    anchor_draws_npz_path = extension_dir / "anchor_window_erpt_draws.npz"
    summary_md_path = extension_dir / "phase9_extension_summary.md"
    results_json_path = extension_dir / "phase9_extension_results.json"
    anchor_draw_arrays["metadata_json"] = np.asarray(
        [
            json.dumps(
                {
                    **exchange_rate_provenance,
                    "phase": PHASE9_PHASE_NAME,
                    "run_id": run_id,
                },
                ensure_ascii=True,
            )
        ]
    )

    _write_contract_csv(
        csv_path=rolling_csv_path,
        rows=rolling_csv_rows,
        columns=ROLLING_CSV_COLUMNS,
    )
    _write_contract_csv(
        csv_path=anchor_summary_csv_path,
        rows=anchor_summary_records,
        columns=ANCHOR_SUMMARY_CSV_COLUMNS,
    )
    _write_contract_csv(
        csv_path=anchor_warning_csv_path,
        rows=anchor_warning_records,
        columns=ANCHOR_WARNING_CSV_COLUMNS,
    )
    np.savez_compressed(anchor_draws_npz_path, **anchor_draw_arrays)

    summary_lines = [
        "# Phase 9 Extension Summary",
        "",
        "This summary is rendered from the machine-readable Phase 9 extension artifacts.",
        "",
        "## Phase Status",
        f"- Phase: `{PHASE9_PHASE_NAME}`",
        f"- Status: `{phase9_status}`",
        f"- Exchange-rate variant: `{exchange_rate_provenance['exchange_rate_variant']}`",
        f"- Exchange-rate source: `{exchange_rate_provenance['exchange_rate_source_column']}`",
        f"- Exchange-rate formula: `{exchange_rate_provenance['exchange_rate_formula']}`",
        (
            "- Positive-`ex` interpretation: "
            f"{exchange_rate_provenance['exchange_rate_positive_direction']}"
        ),
        (
            "- Failure reason: none"
            if failure_reason is None
            else f"- Failure reason: `{failure_reason}`"
        ),
        f"- Rolling completed windows: `{rolling_completed_count}`",
        f"- Rolling incomplete windows: `{rolling_incomplete_count}`",
        f"- Anchor ERPT completed windows: `{anchor_completed_count}`",
        f"- Anchor ERPT incomplete windows: `{anchor_incomplete_count}`",
        "",
        "## Rolling Persistence",
        f"- CSV: `{rolling_csv_path.name}`",
        f"- Incomplete rolling windows: `{rolling_incomplete_count}`",
        "",
        "## Anchor-Window ERPT",
        f"- Summary CSV: `{anchor_summary_csv_path.name}`",
        f"- Warning log CSV: `{anchor_warning_csv_path.name}`",
        f"- Draw payload: `{anchor_draws_npz_path.name}`",
        f"- Incomplete anchors: `{anchor_incomplete_count}`",
        "",
        "## Notes",
    ]
    if phase9_status == PHASE9_STATUS_COMPLETED_PARTIAL_OUTPUTS:
        summary_lines.append(
            "- Some configured rolling windows were skipped or failed and/or some anchor-window ERPT surfaces were skipped or failed, but remaining completed extension outputs are still usable for descriptive Phase 10 reporting."
        )
    elif phase9_status == PHASE9_STATUS_FAILED_NO_EXTENSION_OUTPUTS:
        summary_lines.append(
            "- No extension surfaces completed; machine-readable artifacts were still written for diagnosis."
        )
    else:
        summary_lines.append("- All configured extension surfaces completed successfully.")
    summary_md_path.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")

    artifact_paths = {
        "results_json": results_json_path,
        "rolling_csv": rolling_csv_path,
        "anchor_summary_csv": anchor_summary_csv_path,
        "anchor_warning_csv": anchor_warning_csv_path,
        "anchor_draws_npz": anchor_draws_npz_path,
        "summary_md": summary_md_path,
    }
    results_payload = {
        **exchange_rate_provenance,
        "phase": PHASE9_PHASE_NAME,
        "phase9_status": phase9_status,
        "failure_reason": failure_reason,
        "run_id": run_id,
        "extension_namespace": "reports/phase9_extension",
        "phase2_warnings": phase2_warnings,
        "phase3_notes": phase3_notes,
        "phase9_config": {
            "rolling_persistence": {
                "windows": list(read_required(config, "phase9.rolling_persistence.windows")),
                "bootstrap_replications": int(
                    read_required(config, "phase9.rolling_persistence.bootstrap_replications")
                ),
            },
            "anchor_erpt": {
                "trailing_window_months": int(
                    read_required(config, "phase9.anchor_erpt.trailing_window_months")
                ),
                "fixed_anchor_end_dates": list(
                    read_required(config, "phase9.anchor_erpt.fixed_anchor_end_dates")
                ),
                "include_latest_available_anchor": bool(
                    read_required(config, "phase9.anchor_erpt.include_latest_available_anchor")
                ),
                "report_horizons": list(
                    read_required(config, "phase9.anchor_erpt.report_horizons")
                ),
            },
        },
        "continuity_inputs": continuity_inputs,
        "artifact_paths": {
            key: _forward_slash_relative_path(paths.run_dir, value)
            for key, value in artifact_paths.items()
        },
        "rolling_persistence": {
            "completed_window_count": int(rolling_completed_count),
            "incomplete_window_count": rolling_incomplete_count,
            "window_statuses": rolling_statuses,
            "records": rolling_csv_rows,
            "record_columns": ROLLING_CSV_COLUMNS,
        },
        "anchor_window_erpt": {
            "completed_anchor_count": int(anchor_completed_count),
            "incomplete_anchor_count": anchor_incomplete_count,
            "primary_report_horizons": [
                int(horizon)
                for horizon in read_required(config, "phase9.anchor_erpt.report_horizons")
                if int(horizon) in PRIMARY_EXTENSION_HORIZONS
            ],
            "secondary_report_horizons": [
                int(horizon)
                for horizon in read_required(config, "phase9.anchor_erpt.report_horizons")
                if int(horizon) not in PRIMARY_EXTENSION_HORIZONS
            ],
            "anchor_registry": [
                {
                    "anchor_id": str(anchor["anchor_id"]),
                    "anchor_source": str(anchor["anchor_source"]),
                    "anchor_end_date": pd.Timestamp(anchor["anchor_end_date"]).date().isoformat(),
                    "draw_payload_keys": _build_anchor_draw_payload_keys(
                        str(anchor["anchor_id"])
                    ),
                }
                for anchor in build_anchor_registry(
                    transformed_panel=transformed_panel,
                    config=config,
                )
            ],
            "anchor_statuses": anchor_statuses,
            "summary_records": anchor_summary_records,
            "summary_record_columns": ANCHOR_SUMMARY_CSV_COLUMNS,
            "warnings": anchor_warning_records,
            "warning_rows": anchor_warning_records,
            "warning_row_columns": ANCHOR_WARNING_CSV_COLUMNS,
        },
    }
    results_json_path.write_text(
        json.dumps(results_payload, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )

    return Phase9ExtensionResult(
        phase9_status=phase9_status,
        failure_reason=failure_reason,
        artifact_paths=artifact_paths,
    )
