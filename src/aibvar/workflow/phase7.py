"""Phase 7 artifact-first persistence workflow helpers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd

from aibvar._config import load_run_metadata_exchange_rate_provenance, read_required
from aibvar.metrics.lp_validation import (
    METRIC_TYPE_HALF_LIFE,
    PHASE7_ASSUMPTION_REFERENCE,
    PHASE7_METHOD_ASSUMPTION_REFERENCE,
    PERSISTENCE_WARNING_ROW_FIELDS,
    WARNING_CODE_PERSISTENCE_HALF_LIFE_UNDEFINED,
    WARNING_CODE_PERSISTENCE_LP_UNRESOLVED,
    build_lp_validation_unresolved_payload,
    build_persistence_warning_row,
    build_phase7_status,
    slice_phase7_regimes,
    validate_phase7_input_contract,
)
from aibvar.metrics.persistence import (
    METRIC_TYPE_AR1_COEFFICIENT,
    METRIC_TYPE_SUM_AR_COEFFICIENTS,
    AutoregressiveFitResult,
    ObservedRegimePersistence,
    PersistenceBootstrapDraws,
    RegimePersistenceResult,
    build_persistence_summary_records,
    estimate_regime_persistence,
)
from aibvar.workflow.runtime_paths import RuntimePaths


EXPECTED_TRANSFORMED_PANEL_COLUMNS: list[str] = ["date", "pi", "i", "y", "ex"]


@dataclass(frozen=True)
class Phase7PersistenceResult:
    """Phase 7 output summary for workflow orchestration."""

    phase7_status: str
    failure_reason: str | None
    selected_transition_window: int
    artifact_paths: dict[str, Path]


def _load_transformed_panel(path: Path) -> pd.DataFrame:
    panel = pd.read_csv(path, parse_dates=["date"])
    if list(panel.columns) != EXPECTED_TRANSFORMED_PANEL_COLUMNS:
        raise ValueError(
            "Phase 7 requires transformed_panel.csv columns "
            f"{EXPECTED_TRANSFORMED_PANEL_COLUMNS}."
        )
    return panel


def _serialize_fit_result(fit: AutoregressiveFitResult) -> dict[str, Any]:
    return {
        "lag_order": int(fit.lag_order),
        "intercept": float(fit.intercept),
        "coefficients": [float(value) for value in fit.coefficients.tolist()],
        "sample_size": int(fit.sample_size),
        "effective_observations": int(fit.effective_observations),
        "bic": float(fit.bic),
    }


def _serialize_observed_sample(
    observed_sample: ObservedRegimePersistence,
) -> dict[str, Any]:
    return {
        "regime": observed_sample.regime,
        "row_count": int(observed_sample.row_count),
        "ar1_coefficient": float(observed_sample.ar1_coefficient),
        "sum_ar_coefficients": float(observed_sample.sum_ar_coefficients),
        "half_life": (
            None if observed_sample.half_life is None else float(observed_sample.half_life)
        ),
        "selected_lag_order": int(observed_sample.selected_lag_order),
        "ar1_fit": _serialize_fit_result(observed_sample.ar1_fit),
        "selected_ar_fit": _serialize_fit_result(observed_sample.selected_ar_fit),
    }


def _build_empty_bootstrap_draws(
    *, regime: str, base_seed: int
) -> PersistenceBootstrapDraws:
    return PersistenceBootstrapDraws(
        regime=regime,
        replication_count=0,
        base_seed=int(base_seed),
        ar1_coefficient_draws=np.empty(0, dtype=float),
        sum_ar_coefficients_draws=np.empty(0, dtype=float),
        half_life_draws=np.empty(0, dtype=float),
        selected_lag_order_draws=np.empty(0, dtype=int),
    )


def _select_regime_inflation_series(
    *, transformed_panel: pd.DataFrame, regime_status: dict[str, Any]
) -> np.ndarray:
    mask = pd.Series(True, index=transformed_panel.index)
    if regime_status["lower_bound_inclusive"] is not None:
        mask = mask & transformed_panel["date"].ge(
            pd.Timestamp(str(regime_status["lower_bound_inclusive"]))
        )
    if regime_status["upper_bound_exclusive"] is not None:
        mask = mask & transformed_panel["date"].lt(
            pd.Timestamp(str(regime_status["upper_bound_exclusive"]))
        )
    return transformed_panel.loc[mask, "pi"].to_numpy(dtype=float)


def _build_half_life_warning_rows(
    *,
    regime_results: list[RegimePersistenceResult],
    timestamp: str,
) -> list[dict[str, Any]]:
    warning_rows: list[dict[str, Any]] = []
    for regime_result in regime_results:
        half_life_draws = np.asarray(regime_result.bootstrap_draws.half_life_draws, dtype=float)
        total_draws = int(half_life_draws.shape[0])
        if total_draws == 0:
            continue
        valid_draws = int(np.isfinite(half_life_draws).sum())
        affected_draws = total_draws - valid_draws
        if affected_draws == 0:
            continue
        warning_rows.append(
            build_persistence_warning_row(
                warning_code=WARNING_CODE_PERSISTENCE_HALF_LIFE_UNDEFINED,
                regime=regime_result.regime,
                metric_type=METRIC_TYPE_HALF_LIFE,
                affected_draws=affected_draws,
                total_draws=total_draws,
                valid_draws=valid_draws,
                detail=(
                    "Half-life is undefined for bootstrap draws where the fixed AR(1) "
                    "coefficient is outside (0, 1)."
                ),
                timestamp=timestamp,
            )
        )
    return warning_rows


def write_phase7_artifacts(
    *,
    config: Mapping[str, Any],
    paths: RuntimePaths,
    run_id: str,
) -> Phase7PersistenceResult:
    """Materialize Phase 7 persistence outputs from persisted Phase 2 and Phase 5 artifacts."""
    persistence_dir = paths.run_artifact_dirs["persistence"]
    persistence_dir.mkdir(parents=True, exist_ok=True)

    input_contract = validate_phase7_input_contract(run_dir=paths.run_dir)
    selected_transition_window = int(input_contract["selected_transition_window"])
    transformed_panel = _load_transformed_panel(
        paths.run_dir / input_contract["required_input_artifacts"][0]
    )
    exchange_rate_provenance = load_run_metadata_exchange_rate_provenance(
        paths.run_metadata_path
    )
    regime_slices = slice_phase7_regimes(
        final_panel=transformed_panel,
        config=config,
        selected_transition_window=selected_transition_window,
    )
    phase7_status, failure_reason, regime_statuses = build_phase7_status(regime_slices)

    timestamp = datetime.now(tz=timezone.utc).isoformat()
    p_max = int(read_required(config, "persistence.p_max"))
    bootstrap_replications = int(read_required(config, "persistence.bootstrap_replications"))
    base_seed = int(read_required(config, "random.seed"))
    lp_validation_payload = build_lp_validation_unresolved_payload(
        run_id=run_id,
        selected_transition_window=selected_transition_window,
    )

    successful_regime_results: list[RegimePersistenceResult] = []
    regime_records: list[dict[str, Any]] = []
    summary_records: list[dict[str, Any]] = []
    for regime_slice, regime_status in zip(regime_slices, regime_statuses, strict=True):
        if regime_slice.ar1_feasible:
            regime_result = estimate_regime_persistence(
                regime_slice=regime_slice,
                inflation_series=_select_regime_inflation_series(
                    transformed_panel=transformed_panel,
                    regime_status=regime_status,
                ),
                p_max=p_max,
                bootstrap_replications=bootstrap_replications,
                base_seed=base_seed,
            )
            successful_regime_results.append(regime_result)
            summary_records.extend(regime_result.summary_records)
            regime_records.append(
                {
                    "regime": regime_result.regime,
                    "estimation_executed": True,
                    "observed_sample": _serialize_observed_sample(
                        regime_result.observed_sample
                    ),
                    "bootstrap_metadata": {
                        "base_seed": int(regime_result.bootstrap_draws.base_seed),
                        "executed_replication_count": int(
                            regime_result.bootstrap_draws.replication_count
                        ),
                        "configured_replication_count": bootstrap_replications,
                    },
                    "status": regime_status,
                    "summary_records": regime_result.summary_records,
                }
            )
            continue

        empty_draws = _build_empty_bootstrap_draws(
            regime=regime_slice.regime,
            base_seed=base_seed,
        )
        empty_summary_records = build_persistence_summary_records(
            regime=regime_slice.regime,
            bootstrap_draws=empty_draws,
        )
        summary_records.extend(empty_summary_records)
        regime_records.append(
            {
                "regime": regime_slice.regime,
                "estimation_executed": False,
                "observed_sample": None,
                "bootstrap_metadata": {
                    "base_seed": int(empty_draws.base_seed),
                    "executed_replication_count": 0,
                    "configured_replication_count": bootstrap_replications,
                },
                "status": regime_status,
                "summary_records": empty_summary_records,
            }
        )

    warning_records = _build_half_life_warning_rows(
        regime_results=successful_regime_results,
        timestamp=timestamp,
    )
    warning_records.append(
        build_persistence_warning_row(
            warning_code=WARNING_CODE_PERSISTENCE_LP_UNRESOLVED,
            regime=None,
            metric_type=None,
            affected_draws=None,
            total_draws=None,
            valid_draws=None,
            detail=str(lp_validation_payload["reason"]),
            timestamp=timestamp,
        )
    )

    results_payload = {
        **exchange_rate_provenance,
        "phase": "phase7_persistence_estimation",
        "run_id": run_id,
        "break_date": str(read_required(config, "model.break_date")),
        "selected_transition_window": selected_transition_window,
        "phase7_status": phase7_status,
        "failure_reason": failure_reason,
        "configured_p_max": p_max,
        "configured_bootstrap_replications": bootstrap_replications,
        "base_seed": base_seed,
        "phase7_assumption_reference": {"path": PHASE7_ASSUMPTION_REFERENCE},
        "phase7_method_assumption_reference": {"path": PHASE7_METHOD_ASSUMPTION_REFERENCE},
        "input_contract": input_contract,
        "regime_statuses": regime_statuses,
        "regime_results": regime_records,
        "summary_records": summary_records,
        "warnings": warning_records,
        "lp_validation": lp_validation_payload,
    }

    results_json_path = persistence_dir / "persistence_results.json"
    draws_npz_path = persistence_dir / "persistence_draws.npz"
    summary_csv_path = persistence_dir / "persistence_summary_tables.csv"
    warning_csv_path = persistence_dir / "persistence_warning_log.csv"
    summary_md_path = persistence_dir / "persistence_summary.md"
    lp_validation_path = persistence_dir / "lp_validation.json"

    results_json_path.write_text(
        json.dumps(results_payload, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    lp_validation_path.write_text(
        json.dumps(lp_validation_payload, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )

    bootstrap_draws_by_regime: dict[str, PersistenceBootstrapDraws] = {
        "pre_break": _build_empty_bootstrap_draws(regime="pre_break", base_seed=base_seed),
        "post_break_selected": _build_empty_bootstrap_draws(
            regime="post_break_selected",
            base_seed=base_seed,
        ),
    }
    for regime_result in successful_regime_results:
        bootstrap_draws_by_regime[regime_result.regime] = regime_result.bootstrap_draws
    np.savez_compressed(
        draws_npz_path,
        ar1_coefficient_pre_break=bootstrap_draws_by_regime["pre_break"].ar1_coefficient_draws,
        ar1_coefficient_post_break_selected=bootstrap_draws_by_regime[
            "post_break_selected"
        ].ar1_coefficient_draws,
        sum_ar_coefficients_pre_break=bootstrap_draws_by_regime[
            "pre_break"
        ].sum_ar_coefficients_draws,
        sum_ar_coefficients_post_break_selected=bootstrap_draws_by_regime[
            "post_break_selected"
        ].sum_ar_coefficients_draws,
        half_life_pre_break=bootstrap_draws_by_regime["pre_break"].half_life_draws,
        half_life_post_break_selected=bootstrap_draws_by_regime[
            "post_break_selected"
        ].half_life_draws,
        selected_lag_order_pre_break=bootstrap_draws_by_regime[
            "pre_break"
        ].selected_lag_order_draws,
        selected_lag_order_post_break_selected=bootstrap_draws_by_regime[
            "post_break_selected"
        ].selected_lag_order_draws,
        metadata_json=np.asarray(
            [
                json.dumps(
                    {
                        **exchange_rate_provenance,
                        "phase": "phase7_persistence_estimation",
                        "run_id": run_id,
                        "break_date": str(read_required(config, "model.break_date")),
                        "selected_transition_window": selected_transition_window,
                        "phase7_status": phase7_status,
                        "configured_p_max": p_max,
                        "configured_bootstrap_replications": bootstrap_replications,
                        "base_seed": base_seed,
                        "per_regime_executed_replication_count": {
                            regime_name: int(draws.replication_count)
                            for regime_name, draws in bootstrap_draws_by_regime.items()
                        },
                        "phase7_assumption_reference": PHASE7_ASSUMPTION_REFERENCE,
                        "phase7_method_assumption_reference": PHASE7_METHOD_ASSUMPTION_REFERENCE,
                    },
                    ensure_ascii=True,
                )
            ]
        ),
    )

    pd.DataFrame(summary_records).to_csv(summary_csv_path, index=False)
    pd.DataFrame(warning_records, columns=PERSISTENCE_WARNING_ROW_FIELDS).to_csv(
        warning_csv_path, index=False
    )

    summary_lines = [
        "# Phase 7 Persistence Summary",
        "",
        "This summary is rendered from the machine-readable Phase 7 persistence artifacts.",
        "",
        "## Run Surface",
        "- Phase: `phase7_persistence_estimation`",
        f"- Break date: `{results_payload['break_date']}`",
        f"- Selected transition window: `{selected_transition_window}`",
        f"- Phase 7 status: `{phase7_status}`",
        f"- Exchange-rate variant: `{exchange_rate_provenance['exchange_rate_variant']}`",
        f"- Exchange-rate source: `{exchange_rate_provenance['exchange_rate_source_column']}`",
        f"- Exchange-rate formula: `{exchange_rate_provenance['exchange_rate_formula']}`",
        (
            "- Positive-`ex` interpretation: "
            f"{exchange_rate_provenance['exchange_rate_positive_direction']}"
        ),
        f"- Phase 7 assumption provenance: `{PHASE7_ASSUMPTION_REFERENCE}`",
        f"- Phase 7 method provenance: `{PHASE7_METHOD_ASSUMPTION_REFERENCE}`",
        "",
        "## Regime Status",
        "| regime | sample_start | sample_end | row_count | ar1_feasible | selected_d | failure_reason |",
        "|---|---|---|---:|---:|---:|---|",
    ]
    for regime_status in regime_statuses:
        summary_lines.append(
            "| {regime} | {sample_start_date} | {sample_end_date} | {row_count} | "
            "{ar1_feasible} | {selected_transition_window} | {failure_reason} |".format(
                regime=regime_status["regime"],
                sample_start_date=regime_status["sample_start_date"] or "NA",
                sample_end_date=regime_status["sample_end_date"] or "NA",
                row_count=regime_status["row_count"],
                ar1_feasible=str(regime_status["ar1_feasible"]).lower(),
                selected_transition_window=(
                    regime_status["selected_transition_window"]
                    if regime_status["selected_transition_window"] is not None
                    else -1
                ),
                failure_reason=regime_status["failure_reason"] or "",
            )
        )

    summary_lines.extend(
        [
            "",
            "## Summary Records",
            "| regime | metric_type | point_estimate | interval_lower | interval_upper | valid_draws_share |",
            "|---|---|---:|---:|---:|---:|",
        ]
    )
    for record in summary_records:
        summary_lines.append(
            "| {regime} | {metric_type} | {point_estimate} | {interval_lower} | "
            "{interval_upper} | {valid_draws_share:.6f} |".format(
                regime=record["regime"],
                metric_type=record["metric_type"],
                point_estimate=(
                    "NA"
                    if record["point_estimate"] is None
                    else f"{record['point_estimate']:.6f}"
                ),
                interval_lower=(
                    "NA"
                    if record["interval_lower"] is None
                    else f"{record['interval_lower']:.6f}"
                ),
                interval_upper=(
                    "NA"
                    if record["interval_upper"] is None
                    else f"{record['interval_upper']:.6f}"
                ),
                valid_draws_share=record["valid_draws_share"],
            )
        )

    summary_lines.extend(["", "## Warning Log"])
    if warning_records:
        summary_lines.extend(
            [
                "| warning_code | regime | metric_type | affected_draws | total_draws | valid_draws_share |",
                "|---|---|---|---:|---:|---:|",
            ]
        )
        for warning in warning_records:
            summary_lines.append(
                "| {warning_code} | {regime} | {metric_type} | {affected_draws} | "
                "{total_draws} | {valid_draws_share} |".format(
                    warning_code=warning["warning_code"],
                    regime=warning["regime"] or "NA",
                    metric_type=warning["metric_type"] or "NA",
                    affected_draws=(
                        "NA"
                        if warning["affected_draws"] is None
                        else warning["affected_draws"]
                    ),
                    total_draws=(
                        "NA" if warning["total_draws"] is None else warning["total_draws"]
                    ),
                    valid_draws_share=(
                        "NA"
                        if warning["valid_draws_share"] is None
                        else f"{warning['valid_draws_share']:.6f}"
                    ),
                )
            )
    else:
        summary_lines.append("- No Phase 7 warnings triggered.")

    summary_lines.extend(["", "## Notes"])
    summary_lines.append(
        "- LP validation status: "
        f"`{lp_validation_payload['lp_validation_status']}` (executed=`false`)."
    )
    if failure_reason is not None:
        summary_lines.append(f"- Failure reason: {failure_reason}")
    if not any(
        warning["warning_code"] == WARNING_CODE_PERSISTENCE_HALF_LIFE_UNDEFINED
        for warning in warning_records
    ):
        summary_lines.append("- No half-life undefined warnings were triggered.")
    summary_md_path.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")

    return Phase7PersistenceResult(
        phase7_status=phase7_status,
        failure_reason=failure_reason,
        selected_transition_window=selected_transition_window,
        artifact_paths={
            "persistence_results_json": results_json_path,
            "persistence_draws_npz": draws_npz_path,
            "persistence_summary_tables_csv": summary_csv_path,
            "persistence_warning_log_csv": warning_csv_path,
            "persistence_summary_md": summary_md_path,
            "lp_validation_json": lp_validation_path,
        },
    )
