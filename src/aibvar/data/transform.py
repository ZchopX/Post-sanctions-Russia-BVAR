"""Locked Phase 2 transformations for canonical BVAR variables."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np
import pandas as pd

from aibvar._config import parse_month_end, read_exchange_rate_variant_spec, read_required


REQUIRED_RAW_COLUMNS: tuple[str, ...] = (
    "date",
    "cpi_raw",
    "ruonia_raw",
    "activity_raw",
    "neer_raw",
    "rubusd_raw",
    "rubcny_raw",
)
REQUIRED_BRENT_RAW_COLUMNS: tuple[str, ...] = ("date", "brent_raw")


@dataclass(frozen=True)
class TransformResult:
    """Transformed panel and transformation log for reproducibility."""

    transformed_frame: pd.DataFrame
    transform_log: dict[str, Any]
    exogenous_frame: pd.DataFrame | None = None


def filter_raw_data_to_sample_window(
    raw_frame: pd.DataFrame, config: Mapping[str, Any]
) -> tuple[pd.DataFrame, pd.Timestamp, pd.Timestamp]:
    """Trim canonical raw data to the configured sample window."""
    missing_columns = [column for column in REQUIRED_RAW_COLUMNS if column not in raw_frame]
    if missing_columns:
        raise ValueError(f"Raw frame missing required columns: {missing_columns}")
    if not pd.api.types.is_datetime64_any_dtype(raw_frame["date"]):
        raise ValueError("Raw frame column 'date' must be datetime64-like.")

    sample_start = parse_month_end(
        value=read_required(config, "data.sample_start"),
        config_key="data.sample_start",
    )
    sample_end = parse_month_end(
        value=read_required(config, "data.sample_end"),
        config_key="data.sample_end",
    )
    if sample_start > sample_end:
        raise ValueError("Config key 'data.sample_start' must be <= 'data.sample_end'.")

    sample_frame = raw_frame.copy()
    sample_frame = sample_frame[sample_frame["date"].notna()]
    sample_frame = sample_frame.sort_values("date", kind="stable")
    sample_frame = sample_frame[
        (sample_frame["date"] >= sample_start) & (sample_frame["date"] <= sample_end)
    ].reset_index(drop=True)
    return sample_frame, sample_start, sample_end


def transform_raw_data(
    raw_frame: pd.DataFrame,
    config: Mapping[str, Any],
    *,
    already_sample_filtered: bool = False,
    input_row_count_override: int | None = None,
    brent_raw_frame: pd.DataFrame | None = None,
) -> TransformResult:
    """Apply locked formulas to produce pi, i, y, ex with strict missing handling."""
    missing_columns = [column for column in REQUIRED_RAW_COLUMNS if column not in raw_frame]
    if missing_columns:
        raise ValueError(f"Raw frame missing required columns: {missing_columns}")
    if not pd.api.types.is_datetime64_any_dtype(raw_frame["date"]):
        raise ValueError("Raw frame column 'date' must be datetime64-like.")
    if already_sample_filtered:
        sample_frame = raw_frame.copy()
        sample_start = parse_month_end(
            value=read_required(config, "data.sample_start"),
            config_key="data.sample_start",
        )
        sample_end = parse_month_end(
            value=read_required(config, "data.sample_end"),
            config_key="data.sample_end",
        )
        if sample_start > sample_end:
            raise ValueError("Config key 'data.sample_start' must be <= 'data.sample_end'.")
    else:
        sample_frame, sample_start, sample_end = filter_raw_data_to_sample_window(
            raw_frame=raw_frame,
            config=config,
        )

    exchange_rate_spec = read_exchange_rate_variant_spec(config)
    selected_raw_column = str(exchange_rate_spec["raw_frame_column"])
    invalid_mask = (sample_frame[selected_raw_column] <= 0) & sample_frame[selected_raw_column].notna()
    non_positive_replacement_counts = {selected_raw_column: int(invalid_mask.sum())}
    if invalid_mask.any():
        sample_frame.loc[invalid_mask, selected_raw_column] = np.nan

    with np.errstate(divide="ignore", invalid="ignore"):
        transformed = pd.DataFrame(
            {
                "date": sample_frame["date"],
                "pi": sample_frame["cpi_raw"] - 100.0,
                "i": sample_frame["ruonia_raw"],
                "y": sample_frame["activity_raw"],
                "ex": float(exchange_rate_spec["log_diff_multiplier"])
                * np.log(sample_frame[selected_raw_column]).diff(),
            }
        )
    transformed = transformed.sort_values("date", kind="stable").reset_index(drop=True)

    exogenous_frame: pd.DataFrame | None = None
    if brent_raw_frame is not None:
        missing_brent_columns = [
            column for column in REQUIRED_BRENT_RAW_COLUMNS if column not in brent_raw_frame
        ]
        if missing_brent_columns:
            raise ValueError(
                "Brent raw frame missing required columns: "
                f"{missing_brent_columns}"
            )
        if not pd.api.types.is_datetime64_any_dtype(brent_raw_frame["date"]):
            raise ValueError("Brent raw frame column 'date' must be datetime64-like.")

        brent_sample_frame = brent_raw_frame.copy()
        brent_sample_frame = brent_sample_frame[brent_sample_frame["date"].notna()]
        brent_sample_frame = brent_sample_frame.sort_values("date", kind="stable")
        brent_sample_frame = brent_sample_frame[
            (brent_sample_frame["date"] >= sample_start)
            & (brent_sample_frame["date"] <= sample_end)
        ].reset_index(drop=True)

        invalid_brent_mask = (
            (brent_sample_frame["brent_raw"] <= 0) & brent_sample_frame["brent_raw"].notna()
        )
        if invalid_brent_mask.any():
            brent_sample_frame.loc[invalid_brent_mask, "brent_raw"] = np.nan

        with np.errstate(divide="ignore", invalid="ignore"):
            exogenous_frame = pd.DataFrame(
                {
                    "date": brent_sample_frame["date"],
                    "brent_exog": 100.0 * np.log(brent_sample_frame["brent_raw"]).diff(),
                }
            )
        exogenous_frame = exogenous_frame.sort_values("date", kind="stable").reset_index(
            drop=True
        )

        brent_non_missing = exogenous_frame["brent_exog"].dropna()
        transform_log_exogenous = {
            "formula": "100 * Delta log(Brent)",
            "raw_series_input": "brent_raw",
            "transform_key": str(
                read_required(config, "robustness.brent_exogenous.transform")
            ),
            "rows_after_sample_filter": int(brent_sample_frame.shape[0]),
            "rows_after_transform": int(exogenous_frame.shape[0]),
            "missing_count_after_transform": int(exogenous_frame["brent_exog"].isna().sum()),
            "non_missing_row_count": int(brent_non_missing.shape[0]),
            "non_positive_values_set_to_na_before_log": int(invalid_brent_mask.sum()),
            "sample_start_date": (
                None
                if exogenous_frame.empty
                else exogenous_frame["date"].min().date().isoformat()
            ),
            "sample_end_date": (
                None
                if exogenous_frame.empty
                else exogenous_frame["date"].max().date().isoformat()
            ),
            "branch_readiness_status": (
                "READY" if not brent_non_missing.empty else "UNAVAILABLE_AFTER_TRANSFORM"
            ),
        }
    else:
        transform_log_exogenous = None

    transform_log = {
        "sample_window": {
            "start": sample_start.date().isoformat(),
            "end": sample_end.date().isoformat(),
        },
        "formulas": {
            "pi": "CPI - 100",
            "i": "RUONIA",
            "y": "IND",
            "ex": str(exchange_rate_spec["formula"]),
        },
        "raw_series_inputs": {
            "pi": "cpi_raw (seasonally adjusted upstream when policy applies)",
            "i": "ruonia_raw (never seasonally adjusted by policy)",
            "y": "activity_raw (seasonally adjusted upstream when policy applies)",
            "ex": f"{selected_raw_column} (never seasonally adjusted by policy)",
        },
        "exchange_rate_variant": str(exchange_rate_spec["exchange_rate_variant"]),
        "selected_exchange_rate_source_column": str(exchange_rate_spec["source_column"]),
        "selected_exchange_rate_raw_frame_column": selected_raw_column,
        "selected_exchange_rate_formula": str(exchange_rate_spec["formula"]),
        "selected_exchange_rate_positive_direction": str(
            exchange_rate_spec["positive_direction"]
        ),
        "input_rows": (
            int(input_row_count_override)
            if input_row_count_override is not None
            else int(raw_frame.shape[0])
        ),
        "rows_after_sample_filter": int(sample_frame.shape[0]),
        "rows_after_transform": int(transformed.shape[0]),
        "missing_counts_after_transform": {
            "pi": int(transformed["pi"].isna().sum()),
            "i": int(transformed["i"].isna().sum()),
            "y": int(transformed["y"].isna().sum()),
            "ex": int(transformed["ex"].isna().sum()),
        },
        "non_positive_values_set_to_na_before_log": non_positive_replacement_counts,
        "strict_missing_policy": "No interpolation, no forward-fill, no backward-fill.",
    }
    if transform_log_exogenous is not None:
        transform_log["exogenous_series"] = {"brent": transform_log_exogenous}
    return TransformResult(
        transformed_frame=transformed,
        transform_log=transform_log,
        exogenous_frame=exogenous_frame,
    )
