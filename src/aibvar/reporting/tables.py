"""Phase 10 reporting table normalization helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

import pandas as pd


ERPT_TABLE_COLUMNS: list[str] = [
    "regime",
    "exchange_rate_variant",
    "horizon",
    "metric_type",
    "point_estimate",
    "interval_lower",
    "interval_upper",
    "valid_draws_share",
]
PERSISTENCE_TABLE_COLUMNS: list[str] = [
    "regime",
    "exchange_rate_variant",
    "metric_type",
    "point_estimate",
    "interval_lower",
    "interval_upper",
    "valid_draws_share",
]
EXTENSION_TABLE_COLUMNS: list[str] = [
    "surface_type",
    "window_length",
    "anchor_id",
    "anchor_source",
    "anchor_end_date",
    "window_start_date",
    "window_end_date",
    "exchange_rate_variant",
    "horizon",
    "horizon_role",
    "is_primary_horizon",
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
EXTENSION_SUMMARY_TABLE_COLUMNS: list[str] = [
    "surface_type",
    "window_length",
    "anchor_id",
    "anchor_source",
    "anchor_end_date",
    "window_start_date",
    "window_end_date",
    "exchange_rate_variant",
    "horizon",
    "metric_type",
    "point_estimate",
    "interval_lower",
    "interval_upper",
    "valid_draws_share",
    "status",
]
ROBUSTNESS_TABLE_COLUMNS: list[str] = [
    "branch_id",
    "status",
    "failure_reason",
    "selected_transition_window",
    "artifact_path",
]
IRF_DIAGNOSTICS_TABLE_COLUMNS: list[str] = [
    "surface_id",
    "transition_window",
    "artifact_path",
    "reduced_form_draw_count",
    "sign_accepted_draw_count",
    "sign_acceptance_rate",
    "stability_pass_draw_count",
    "stability_pass_rate",
    "conditional_stability_pass_rate_given_sign_acceptance",
    "fully_accepted_structural_draw_count",
    "sign_rejected_draw_count",
    "stability_rejected_draw_count",
    "zero_acceptance_flag",
    "adequacy_status",
    "adequacy_threshold_rule",
    "excluded_from_ranking",
]
MONETARY_IDENTIFICATION_TABLE_COLUMNS: list[str] = [
    "table_section",
    "label",
    "owner_draw_count",
    "owner_draw_share",
    "point_estimate",
    "interval_lower",
    "interval_upper",
    "mean_share",
    "median_share",
    "min_share",
    "max_share",
    "pass_draw_count",
    "pass_draw_share",
]


def _frame_from_records(
    *, records: list[dict[str, Any]], columns: list[str]
) -> pd.DataFrame:
    return pd.DataFrame(records, columns=columns)


def build_erpt_table(phase6_results: Mapping[str, Any]) -> pd.DataFrame:
    """Normalize Phase 6 summary rows into the Phase 10 ERPT table."""
    records = [
        {
            column: record.get(column)
            for column in ERPT_TABLE_COLUMNS
        }
        for record in phase6_results["summary_records"]
        if record.get("regime") in {"pre_break", "post_break_selected"}
    ]
    return _frame_from_records(records=records, columns=ERPT_TABLE_COLUMNS)


def build_persistence_table(phase7_results: Mapping[str, Any]) -> pd.DataFrame:
    """Normalize Phase 7 summary rows into the Phase 10 persistence table."""
    records = [
        {
            "regime": record.get("regime"),
            "exchange_rate_variant": phase7_results.get("exchange_rate_variant"),
            "metric_type": record.get("metric_type"),
            "point_estimate": record.get("point_estimate"),
            "interval_lower": record.get("interval_lower"),
            "interval_upper": record.get("interval_upper"),
            "valid_draws_share": record.get("valid_draws_share"),
        }
        for record in phase7_results["summary_records"]
        if record.get("regime") in {"pre_break", "post_break_selected"}
    ]
    return _frame_from_records(records=records, columns=PERSISTENCE_TABLE_COLUMNS)


def build_extension_table(phase9_results: Mapping[str, Any] | None) -> pd.DataFrame:
    """Normalize Phase 9 rolling and anchor rows into one explicit extension table."""
    records: list[dict[str, Any]] = []
    if phase9_results is None:
        return _frame_from_records(records=records, columns=EXTENSION_TABLE_COLUMNS)

    for row in phase9_results["rolling_persistence"]["records"]:
        records.append(
            {
                "surface_type": "rolling_persistence",
                "window_length": row.get("window_length"),
                "anchor_id": None,
                "anchor_source": None,
                "anchor_end_date": None,
                "window_start_date": row.get("window_start_date"),
                "window_end_date": row.get("window_end_date"),
                "exchange_rate_variant": row.get("exchange_rate_variant"),
                "horizon": None,
                "horizon_role": None,
                "is_primary_horizon": None,
                "metric_type": row.get("metric_type"),
                "point_estimate": row.get("point_estimate"),
                "observed_sample_value": row.get("observed_sample_value"),
                "point_estimate_source": row.get("point_estimate_source"),
                "interval_lower": row.get("interval_lower"),
                "interval_upper": row.get("interval_upper"),
                "valid_draws_share": row.get("valid_draws_share"),
                "status": row.get("status"),
                "failure_reason": row.get("failure_reason"),
                "available_row_count": row.get("available_row_count"),
                "selected_lag_order": row.get("selected_lag_order"),
            }
        )

    for row in phase9_results["anchor_window_erpt"]["summary_records"]:
        records.append(
            {
                "surface_type": "anchor_window_erpt",
                "window_length": None,
                "anchor_id": row.get("anchor_id"),
                "anchor_source": row.get("anchor_source"),
                "anchor_end_date": row.get("anchor_end_date"),
                "window_start_date": row.get("window_start_date"),
                "window_end_date": row.get("window_end_date"),
                "exchange_rate_variant": row.get("exchange_rate_variant"),
                "horizon": row.get("horizon"),
                "horizon_role": row.get("horizon_role"),
                "is_primary_horizon": row.get("is_primary_horizon"),
                "metric_type": row.get("metric_type"),
                "point_estimate": row.get("point_estimate"),
                "observed_sample_value": None,
                "point_estimate_source": None,
                "interval_lower": row.get("interval_lower"),
                "interval_upper": row.get("interval_upper"),
                "valid_draws_share": row.get("valid_draws_share"),
                "status": row.get("status"),
                "failure_reason": row.get("failure_reason"),
                "available_row_count": None,
                "selected_lag_order": None,
            }
        )

    return _frame_from_records(records=records, columns=EXTENSION_TABLE_COLUMNS)


def build_extension_summary_table(phase9_results: Mapping[str, Any] | None) -> pd.DataFrame:
    """Build the compact Phase 9 summary surface for notebook/report display."""
    records: list[dict[str, Any]] = []
    if phase9_results is None:
        return _frame_from_records(records=records, columns=EXTENSION_SUMMARY_TABLE_COLUMNS)

    rolling = pd.DataFrame(phase9_results["rolling_persistence"]["records"])
    if not rolling.empty:
        completed_rolling = rolling.loc[rolling["status"].eq("COMPLETED")].copy()
        if not completed_rolling.empty:
            completed_rolling["window_end_date"] = pd.to_datetime(
                completed_rolling["window_end_date"], errors="coerce"
            )
            completed_rolling = completed_rolling.dropna(subset=["window_end_date"])
            for window_length in sorted(
                completed_rolling["window_length"].dropna().unique().tolist()
            ):
                window_rows = completed_rolling.loc[
                    completed_rolling["window_length"].eq(window_length)
                    & completed_rolling["metric_type"].isin(
                        ["sum_ar_coefficients", "half_life"]
                    )
                ].copy()
                if window_rows.empty:
                    continue
                latest_rows = (
                    window_rows.sort_values("window_end_date")
                    .groupby("metric_type", as_index=False, sort=True)
                    .tail(1)
                    .sort_values(["metric_type", "window_end_date"], kind="stable")
                )
                for _, row in latest_rows.iterrows():
                    records.append(
                        {
                            "surface_type": "rolling_persistence_latest",
                            "window_length": row.get("window_length"),
                            "anchor_id": None,
                            "anchor_source": None,
                            "anchor_end_date": None,
                            "window_start_date": row.get("window_start_date"),
                            "window_end_date": row.get("window_end_date"),
                            "exchange_rate_variant": row.get("exchange_rate_variant"),
                            "horizon": None,
                            "metric_type": row.get("metric_type"),
                            "point_estimate": row.get("point_estimate"),
                            "interval_lower": row.get("interval_lower"),
                            "interval_upper": row.get("interval_upper"),
                            "valid_draws_share": row.get("valid_draws_share"),
                            "status": row.get("status"),
                        }
                    )

    anchor = pd.DataFrame(phase9_results["anchor_window_erpt"]["summary_records"])
    if not anchor.empty:
        completed_anchor = anchor.loc[
            anchor["status"].eq("COMPLETED") & anchor["is_primary_horizon"].eq(True)
        ].copy()
        if not completed_anchor.empty:
            completed_anchor = completed_anchor.sort_values(
                ["anchor_end_date", "anchor_id", "horizon"],
                kind="stable",
            )
            for _, row in completed_anchor.iterrows():
                records.append(
                    {
                        "surface_type": "anchor_window_erpt_primary",
                        "window_length": None,
                        "anchor_id": row.get("anchor_id"),
                        "anchor_source": row.get("anchor_source"),
                        "anchor_end_date": row.get("anchor_end_date"),
                        "window_start_date": row.get("window_start_date"),
                        "window_end_date": row.get("window_end_date"),
                        "exchange_rate_variant": row.get("exchange_rate_variant"),
                        "horizon": row.get("horizon"),
                        "metric_type": row.get("metric_type"),
                        "point_estimate": row.get("point_estimate"),
                        "interval_lower": row.get("interval_lower"),
                        "interval_upper": row.get("interval_upper"),
                        "valid_draws_share": row.get("valid_draws_share"),
                        "status": row.get("status"),
                    }
                )

    return _frame_from_records(records=records, columns=EXTENSION_SUMMARY_TABLE_COLUMNS)


def build_robustness_table(phase8_results: Mapping[str, Any]) -> pd.DataFrame:
    """Normalize Phase 8 branch rows into the Phase 10 robustness table."""
    records = [
        {
            column: record.get(column)
            for column in ROBUSTNESS_TABLE_COLUMNS
        }
        for record in phase8_results["branch_results"]
    ]
    return _frame_from_records(records=records, columns=ROBUSTNESS_TABLE_COLUMNS)


def build_brent_erpt_table(brent_erpt_results: Mapping[str, Any] | None) -> pd.DataFrame:
    """Normalize optional Brent ERPT summary rows into a Phase 10 table."""
    if brent_erpt_results is None:
        return _frame_from_records(records=[], columns=ERPT_TABLE_COLUMNS)
    records = [
        {
            column: record.get(column)
            for column in ERPT_TABLE_COLUMNS
        }
        for record in brent_erpt_results["summary_records"]
        if record.get("regime") in {"pre_break", "post_break_selected"}
    ]
    return _frame_from_records(records=records, columns=ERPT_TABLE_COLUMNS)


def build_irf_diagnostics_table(phase4_diagnostics: Mapping[str, Any]) -> pd.DataFrame:
    """Normalize Phase 4 diagnostics surfaces into the Phase 10 IRF diagnostics table."""
    records = [
        {
            column: record.get(column)
            for column in IRF_DIAGNOSTICS_TABLE_COLUMNS
        }
        for record in phase4_diagnostics["surfaces"]
    ]
    return _frame_from_records(records=records, columns=IRF_DIAGNOSTICS_TABLE_COLUMNS)


def build_monetary_identification_table(
    monetary_diagnosis: Mapping[str, Any] | None,
) -> pd.DataFrame:
    """Build a compact Phase 10 table for monetary ownership and cross-loadings."""
    if monetary_diagnosis is None:
        return _frame_from_records(
            records=[],
            columns=MONETARY_IDENTIFICATION_TABLE_COLUMNS,
        )

    records: list[dict[str, Any]] = []
    for row in monetary_diagnosis.get("i_owner_distribution", []):
        if not isinstance(row, Mapping):
            continue
        records.append(
            {
                "table_section": "i_owner_distribution",
                "label": row.get("shock_name"),
                "owner_draw_count": row.get("owner_draw_count"),
                "owner_draw_share": row.get("owner_draw_share"),
                "point_estimate": None,
                "interval_lower": None,
                "interval_upper": None,
                "mean_share": None,
                "median_share": None,
                "min_share": None,
                "max_share": None,
                "pass_draw_count": None,
                "pass_draw_share": None,
            }
        )

    monetary_target = monetary_diagnosis.get("monetary_to_i_summary", {})
    if isinstance(monetary_target, Mapping):
        records.append(
            {
                "table_section": "monetary_target",
                "label": "monetary_to_i",
                "owner_draw_count": None,
                "owner_draw_share": None,
                "point_estimate": monetary_target.get("point_estimate"),
                "interval_lower": monetary_target.get("interval_lower"),
                "interval_upper": monetary_target.get("interval_upper"),
                "mean_share": monetary_target.get("mean_share"),
                "median_share": monetary_target.get("median_share"),
                "min_share": monetary_target.get("min_share"),
                "max_share": monetary_target.get("max_share"),
                "pass_draw_count": monetary_target.get("pass_draw_count"),
                "pass_draw_share": monetary_target.get("pass_draw_share"),
            }
        )

    cross_loading_summary = monetary_diagnosis.get("monetary_cross_loading_summary", {})
    if isinstance(cross_loading_summary, Mapping):
        for variable_name, row in cross_loading_summary.items():
            if not isinstance(row, Mapping):
                continue
            records.append(
                {
                    "table_section": "monetary_cross_loading",
                    "label": variable_name,
                    "owner_draw_count": None,
                    "owner_draw_share": None,
                    "point_estimate": row.get("point_estimate"),
                    "interval_lower": row.get("interval_lower"),
                    "interval_upper": row.get("interval_upper"),
                    "mean_share": row.get("mean_share"),
                    "median_share": row.get("median_share"),
                    "min_share": row.get("min_share"),
                    "max_share": row.get("max_share"),
                    "pass_draw_count": None,
                    "pass_draw_share": None,
                }
            )
    return _frame_from_records(
        records=records,
        columns=MONETARY_IDENTIFICATION_TABLE_COLUMNS,
    )


def write_table_artifacts(
    *,
    reports_dir: Path,
    phase6_results: Mapping[str, Any],
    phase7_results: Mapping[str, Any],
    phase8_results: Mapping[str, Any],
    phase4_diagnostics: Mapping[str, Any],
    phase9_results: Mapping[str, Any] | None,
    brent_erpt_results: Mapping[str, Any] | None,
    monetary_identification_diagnosis: Mapping[str, Any] | None = None,
) -> dict[str, Path]:
    """Write all deterministic Phase 10 report tables under `reports/tables/`."""
    tables_dir = reports_dir / "tables"
    tables_dir.mkdir(parents=True, exist_ok=True)

    table_frames = {
        "erpt_table": build_erpt_table(phase6_results),
        "persistence_table": build_persistence_table(phase7_results),
        "extension_table": build_extension_table(phase9_results),
        "extension_summary_table": build_extension_summary_table(phase9_results),
        "robustness_table": build_robustness_table(phase8_results),
        "irf_diagnostics_table": build_irf_diagnostics_table(phase4_diagnostics),
        "monetary_identification_table": build_monetary_identification_table(
            monetary_identification_diagnosis
        ),
    }
    if brent_erpt_results is not None:
        table_frames["brent_erpt_table"] = build_brent_erpt_table(brent_erpt_results)

    artifact_paths: dict[str, Path] = {}
    for table_name, frame in table_frames.items():
        table_path = tables_dir / f"{table_name}.csv"
        frame.to_csv(table_path, index=False)
        artifact_paths[table_name] = table_path
    return artifact_paths
