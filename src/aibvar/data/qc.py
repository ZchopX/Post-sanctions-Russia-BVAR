"""Phase 2 QC checks and artifact materialization."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd

from aibvar._config import (
    parse_month_end,
    read_exchange_rate_variant_spec,
    read_optional,
    read_required,
)
from aibvar.data.ingest import ingest_primary_workbook
from aibvar.data.seasonality import SeasonalityResult, apply_seasonality_policy
from aibvar.data.stationarity import (
    StationarityDiagnosticsResult,
    run_stationarity_diagnostics,
)
from aibvar.data.transform import filter_raw_data_to_sample_window, transform_raw_data


FINAL_PANEL_COLUMNS: tuple[str, ...] = ("date", "pi", "i", "y", "ex")


@dataclass(frozen=True)
class Phase2DataLayerResult:
    """Phase 2 run output summary."""

    final_panel: pd.DataFrame
    warnings: list[str]
    artifact_paths: dict[str, Path]


def _detect_outliers(frame: pd.DataFrame, zscore_threshold: float) -> pd.DataFrame:
    records: list[dict[str, Any]] = []
    for variable in ("pi", "i", "y", "ex"):
        series = frame[variable]
        clean = series.dropna()
        if clean.shape[0] < 2:
            continue
        std = float(clean.std(ddof=0))
        if std == 0.0:
            continue
        mean = float(clean.mean())
        zscores = (clean - mean) / std
        flagged = zscores[zscores.abs() > zscore_threshold]
        for index, zscore in flagged.items():
            records.append(
                {
                    "variable": variable,
                    "date": frame.loc[index, "date"],
                    "value": float(frame.loc[index, variable]),
                    "zscore": float(zscore),
                }
            )
    if not records:
        return pd.DataFrame(columns=["variable", "date", "value", "zscore"])
    outlier_frame = pd.DataFrame.from_records(records)
    return outlier_frame.sort_values(["variable", "date"], kind="stable").reset_index(drop=True)


def _select_contiguous_complete_case(frame: pd.DataFrame) -> pd.DataFrame:
    complete_case = frame.dropna(subset=["pi", "i", "y", "ex"]).copy()
    complete_case = complete_case.sort_values("date", kind="stable").reset_index(drop=True)
    if complete_case.empty:
        raise ValueError("No complete-case rows are available after Phase 2 transforms.")

    month_index = complete_case["date"].dt.year * 12 + complete_case["date"].dt.month
    breaks = month_index.diff().fillna(1).ne(1)
    complete_case["segment_id"] = breaks.cumsum()

    segment_stats = (
        complete_case.groupby("segment_id")
        .agg(segment_length=("date", "size"), segment_end=("date", "max"))
        .reset_index()
    )
    segment_stats = segment_stats.sort_values(
        ["segment_length", "segment_end"], ascending=[False, False], kind="stable"
    )
    chosen_segment_id = int(segment_stats.iloc[0]["segment_id"])
    panel = complete_case[complete_case["segment_id"] == chosen_segment_id].copy()
    return panel.loc[:, list(FINAL_PANEL_COLUMNS)].reset_index(drop=True)


def _json_default(value: Any) -> Any:
    if isinstance(value, (pd.Timestamp,)):
        return value.isoformat()
    if isinstance(value, (np.floating, np.integer)):
        return value.item()
    raise TypeError(f"Unsupported type for JSON serialization: {type(value)}")


def _render_markdown_report(
    *,
    raw_metadata: Mapping[str, Any],
    transform_log: Mapping[str, Any],
    seasonality_result: SeasonalityResult,
    stationarity_result: StationarityDiagnosticsResult,
    working_frame: pd.DataFrame,
    final_panel: pd.DataFrame,
    missingness: list[dict[str, Any]],
    outliers: pd.DataFrame,
    warnings: list[str],
) -> str:
    lines: list[str] = []
    lines.append("# Phase 2 Data QC Report")
    lines.append("")
    lines.append("## Source Snapshot")
    lines.append(f"- Workbook: `{raw_metadata['source_workbook']}`")
    lines.append(f"- Sheet: `{raw_metadata['source_sheet']}`")
    lines.append(f"- SHA256: `{raw_metadata['source_sha256']}`")
    lines.append(f"- Source rows: `{raw_metadata['source_row_count']}`")
    lines.append(f"- Source columns: `{raw_metadata['source_column_count']}`")
    lines.append("")
    lines.append("## Transformation Summary")
    lines.append(f"- Sample window: `{transform_log['sample_window']['start']}` to `{transform_log['sample_window']['end']}`")
    lines.append(f"- Rows after sample filter: `{transform_log['rows_after_sample_filter']}`")
    lines.append(f"- Rows after transform: `{transform_log['rows_after_transform']}`")
    lines.append(
        "- Exchange-rate variant: "
        f"`{transform_log['exchange_rate_variant']}` via "
        f"`{transform_log['selected_exchange_rate_source_column']}`"
    )
    lines.append(
        "- Exchange-rate formula: "
        f"`{transform_log['selected_exchange_rate_formula']}`"
    )
    lines.append(
        "- Positive-direction interpretation: "
        f"{transform_log['selected_exchange_rate_positive_direction']}"
    )
    lines.append(f"- Strict missing policy: {transform_log['strict_missing_policy']}")
    brent_transform = (
        transform_log.get("exogenous_series", {}).get("brent")
        if isinstance(transform_log.get("exogenous_series"), Mapping)
        else None
    )
    if isinstance(brent_transform, Mapping):
        lines.append(
            "- Supplementary Brent exogenous artifact: "
            f"`100 * Delta log(Brent)` with readiness "
            f"`{brent_transform['branch_readiness_status']}`."
        )
    lines.append("")
    if isinstance(brent_transform, Mapping):
        lines.append("## Supplementary Exogenous Series")
        lines.append(
            f"- Formula: `{brent_transform['formula']}`"
        )
        lines.append(
            "- Coverage: "
            f"`{brent_transform['sample_start_date'] or 'NA'}` to "
            f"`{brent_transform['sample_end_date'] or 'NA'}`"
        )
        lines.append(
            "- Missing rows after transform: "
            f"`{brent_transform['missing_count_after_transform']}`"
        )
        lines.append(
            "- Non-positive Brent values set to `NA` before log: "
            f"`{brent_transform['non_positive_values_set_to_na_before_log']}`"
        )
        lines.append("")
    lines.append("## Raw Seasonality Policy Exclusions")
    lines.append("| series | status | reason |")
    lines.append("|---|---|---|")
    for record in seasonality_result.policy_exclusion_records:
        lines.append(
            "| {series} | {status} | {reason} |".format(
                series=record["series"],
                status=record["decision_status"],
                reason=record["policy_reason"],
            )
        )
    lines.append("")
    lines.append("## Raw Seasonality Diagnostics")
    lines.append("| series | status | backend | adjusted | diagnostic | p_value |")
    lines.append("|---|---|---|---:|---|---:|")
    for decision in seasonality_result.initial_detection_records:
        lines.append(
            "| {series} | {status} | {backend} | {adjusted} | {diagnostic} | {p_value} |".format(
                series=decision["series"],
                status=decision["decision_status"],
                backend=decision["backend_used"],
                adjusted=str(decision["adjustment_applied"]).lower(),
                diagnostic=decision["diagnostic_name"] or "NA",
                p_value="NA"
                if decision["p_value"] is None
                else f"{float(decision['p_value']):.4f}",
            )
        )
    lines.append("")
    lines.append("## Residual Seasonality Diagnostics")
    lines.append("| series | status | backend | diagnostic | p_value |")
    lines.append("|---|---|---|---|---:|")
    for decision in seasonality_result.residual_detection_records:
        lines.append(
            "| {series} | {status} | {backend} | {diagnostic} | {p_value} |".format(
                series=decision["series"],
                status=decision["decision_status"],
                backend=decision["backend_used"],
                diagnostic=decision["diagnostic_name"] or "NA",
                p_value="NA"
                if decision["p_value"] is None
                else f"{float(decision['p_value']):.4f}",
            )
        )
    lines.append("")
    lines.append("## Missingness")
    lines.append("| variable | missing_count | missing_share |")
    lines.append("|---|---:|---:|")
    for row in missingness:
        lines.append(
            f"| {row['variable']} | {row['missing_count']} | {row['missing_share']:.4f} |"
        )
    lines.append("")
    lines.append("## Outlier Flags (Detect-Only)")
    lines.append("- Method: `zscore`")
    if outliers.empty:
        lines.append("- No outliers detected at configured threshold.")
    else:
        lines.append("| variable | date | value | zscore |")
        lines.append("|---|---|---:|---:|")
        for _, outlier in outliers.iterrows():
            lines.append(
                f"| {outlier['variable']} | {outlier['date'].date().isoformat()} | "
                f"{outlier['value']:.6f} | {outlier['zscore']:.4f} |"
            )
    lines.append("")
    lines.append("## Stationarity Diagnostics")
    lines.append("| series | combined_status | adf_p_value | kpss_p_value | warning |")
    lines.append("|---|---|---:|---:|---|")
    for record in stationarity_result.summary_records:
        lines.append(
            "| {series} | {status} | {adf_p_value} | {kpss_p_value} | {warning} |".format(
                series=record["series"],
                status=record["combined_status"],
                adf_p_value="NA"
                if record["adf_p_value"] is None
                else f"{float(record['adf_p_value']):.4f}",
                kpss_p_value="NA"
                if record["kpss_p_value"] is None
                else f"{float(record['kpss_p_value']):.4f}",
                warning=record["warning"] or "",
            )
        )
    lines.append("")
    lines.append("## Coverage")
    coverage_start = final_panel["date"].min().date().isoformat()
    coverage_end = final_panel["date"].max().date().isoformat()
    lines.append(f"- Working transformed rows: `{working_frame.shape[0]}`")
    lines.append(f"- Complete-case contiguous rows: `{final_panel.shape[0]}`")
    lines.append(f"- Effective contiguous coverage: `{coverage_start}` to `{coverage_end}`")
    lines.append("")
    lines.append("## Warnings")
    if warnings:
        for warning in warnings:
            lines.append(f"- {warning}")
    else:
        lines.append("- No QC warnings triggered.")
    lines.append("")
    return "\n".join(lines)


def run_phase2_data_layer(
    *,
    config: Mapping[str, Any],
    artifacts_data_dir: Path,
    project_root: Path | None = None,
) -> Phase2DataLayerResult:
    """Execute Phase 2 ingestion, transformation, seasonality, QC, and artifact writes."""
    artifacts_data_dir.mkdir(parents=True, exist_ok=True)

    ingestion = ingest_primary_workbook(config=config, project_root=project_root)
    exchange_rate_spec = read_exchange_rate_variant_spec(config)
    sample_filtered_raw_frame, _, _ = filter_raw_data_to_sample_window(
        raw_frame=ingestion.raw_frame,
        config=config,
    )
    seasonality = apply_seasonality_policy(raw_frame=sample_filtered_raw_frame, config=config)
    transform = transform_raw_data(
        raw_frame=seasonality.adjusted_raw_frame,
        config=config,
        already_sample_filtered=True,
        input_row_count_override=int(ingestion.raw_frame.shape[0]),
        brent_raw_frame=ingestion.brent_raw_frame,
    )

    working_frame = transform.transformed_frame.copy()
    missing_columns = [column for column in FINAL_PANEL_COLUMNS if column not in working_frame]
    if missing_columns:
        raise ValueError(f"Missing required transformed columns for QC: {missing_columns}")

    missingness: list[dict[str, Any]] = []
    total_rows = int(working_frame.shape[0])
    for variable in ("pi", "i", "y", "ex"):
        missing_count = int(working_frame[variable].isna().sum())
        missingness.append(
            {
                "variable": variable,
                "missing_count": missing_count,
                "missing_share": (missing_count / total_rows) if total_rows else 0.0,
            }
        )

    threshold_value = read_optional(config, "data.qc.outlier_zscore_threshold", 3.0)
    if not isinstance(threshold_value, (int, float)) or float(threshold_value) <= 0.0:
        raise ValueError("Config key 'data.qc.outlier_zscore_threshold' must be > 0.")
    outliers = _detect_outliers(frame=working_frame, zscore_threshold=float(threshold_value))

    final_panel = _select_contiguous_complete_case(frame=working_frame)
    stationarity = run_stationarity_diagnostics(final_panel=final_panel, config=config)
    configured_sample_end = parse_month_end(
        value=str(read_required(config, "data.sample_end")),
        config_key="data.sample_end",
    )
    coverage_end = pd.Timestamp(final_panel["date"].max())

    warnings = list(seasonality.warnings)
    if coverage_end < configured_sample_end:
        warnings.append(
            "QC_WARNING_SAMPLE_END_SHORTFALL: complete-case contiguous sample ends at "
            f"{coverage_end.date().isoformat()} before configured sample_end "
            f"{configured_sample_end.date().isoformat()}."
        )

    report_text = _render_markdown_report(
        raw_metadata=ingestion.metadata,
        transform_log=transform.transform_log,
        seasonality_result=seasonality,
        stationarity_result=stationarity,
        working_frame=working_frame,
        final_panel=final_panel,
        missingness=missingness,
        outliers=outliers,
        warnings=warnings,
    )

    transformed_panel_path = artifacts_data_dir / "transformed_panel.csv"
    exogenous_series_path = artifacts_data_dir / "exogenous_series.csv"
    report_path = artifacts_data_dir / "data_qc_report.md"
    raw_metadata_path = artifacts_data_dir / "raw_snapshot_metadata.json"
    transform_log_path = artifacts_data_dir / "transform_log.json"

    final_panel.to_csv(transformed_panel_path, index=False)
    if transform.exogenous_frame is None:
        raise ValueError("Phase 2 requires Brent supplementary exogenous series output.")
    transform.exogenous_frame.to_csv(exogenous_series_path, index=False)
    report_path.write_text(report_text, encoding="utf-8")

    raw_metadata_payload = {
        **dict(ingestion.metadata),
        "exchange_rate_variant": str(exchange_rate_spec["exchange_rate_variant"]),
        "selected_exchange_rate_source_column": str(exchange_rate_spec["source_column"]),
        "selected_exchange_rate_formula": str(exchange_rate_spec["formula"]),
        "selected_exchange_rate_positive_direction": str(
            exchange_rate_spec["positive_direction"]
        ),
        "effective_panel_rows": int(final_panel.shape[0]),
        "effective_panel_start": final_panel["date"].min(),
        "effective_panel_end": final_panel["date"].max(),
        "warnings": warnings,
    }
    raw_metadata_path.write_text(
        json.dumps(raw_metadata_payload, indent=2, default=_json_default),
        encoding="utf-8",
    )

    transform_log_payload = {
        **dict(transform.transform_log),
        "seasonality_decisions": seasonality.initial_detection_records,
        "seasonality_warnings": seasonality.warnings,
        "raw_seasonality": {
            "backend_provenance": seasonality.backend_provenance,
            "policy_exclusion_records": seasonality.policy_exclusion_records,
            "initial_detection_records": seasonality.initial_detection_records,
            "residual_detection_records": seasonality.residual_detection_records,
        },
        "stationarity_diagnostics": {
            "summary_records": stationarity.summary_records,
            "test_records": stationarity.test_records,
        },
        "qc": {
            "missingness": missingness,
            "outlier_method": read_optional(config, "data.qc.outlier_method", "zscore"),
            "outlier_zscore_threshold": float(threshold_value),
            "outlier_count": int(outliers.shape[0]),
        },
    }
    transform_log_path.write_text(
        json.dumps(transform_log_payload, indent=2, default=_json_default),
        encoding="utf-8",
    )

    artifact_paths = {
        "transformed_panel": transformed_panel_path,
        "exogenous_series": exogenous_series_path,
        "data_qc_report": report_path,
        "raw_snapshot_metadata": raw_metadata_path,
        "transform_log": transform_log_path,
    }
    return Phase2DataLayerResult(
        final_panel=final_panel,
        warnings=warnings,
        artifact_paths=artifact_paths,
    )
