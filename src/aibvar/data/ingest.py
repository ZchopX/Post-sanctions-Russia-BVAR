"""Primary workbook ingestion for Phase 2 data layer."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd

from aibvar._config import read_exchange_rate_variant_spec, read_required


CANONICAL_COLUMN_ORDER: tuple[str, ...] = (
    "date",
    "cpi_raw",
    "ruonia_raw",
    "activity_raw",
    "neer_raw",
    "rubusd_raw",
    "rubcny_raw",
)
SUPPLEMENTARY_BRENT_COLUMN_ORDER: tuple[str, ...] = ("date", "brent_raw")
REQUIRED_CONFIG_COLUMNS: tuple[str, ...] = (
    "date",
    "cpi",
    "ruonia",
    "activity",
    "neer",
    "rubusd",
    "rubcny",
    "brent",
)


@dataclass(frozen=True)
class IngestionResult:
    """Canonical raw data frame and source metadata."""

    raw_frame: pd.DataFrame
    metadata: dict[str, Any]
    brent_raw_frame: pd.DataFrame | None = None


def _sha256_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _normalize_monthly_dates(raw_dates: pd.Series) -> pd.Series:
    parsed_dates = pd.to_datetime(raw_dates, errors="coerce")
    unresolved_mask = parsed_dates.isna() & raw_dates.notna()
    if unresolved_mask.any():
        serial_values = pd.to_numeric(raw_dates.loc[unresolved_mask], errors="coerce")
        parsed_dates.loc[unresolved_mask] = pd.to_datetime(
            serial_values,
            unit="D",
            origin="1899-12-30",
            errors="coerce",
        )

    normalized = parsed_dates.dt.to_period("M").dt.to_timestamp("M")
    return normalized


def ingest_primary_workbook(
    config: Mapping[str, Any], project_root: Path | None = None
) -> IngestionResult:
    """Read the configured primary workbook/sheet and emit canonical raw columns."""
    workbook_value = read_required(config, "data.sources.primary_workbook")
    if not isinstance(workbook_value, str) or not workbook_value.strip():
        raise ValueError("Config key 'data.sources.primary_workbook' must be non-empty.")
    workbook_path = Path(workbook_value)
    if not workbook_path.is_absolute():
        workbook_path = (
            (project_root / workbook_path).resolve()
            if project_root is not None
            else workbook_path.resolve()
        )
    if not workbook_path.exists():
        raise FileNotFoundError(f"Primary workbook not found: {workbook_path}")

    sheet_name = read_required(config, "data.sources.primary_sheet")
    if not isinstance(sheet_name, str) or not sheet_name.strip():
        raise ValueError("Config key 'data.sources.primary_sheet' must be non-empty.")

    raw_mapping = read_required(config, "data.columns")
    if not isinstance(raw_mapping, Mapping):
        raise ValueError("Config key 'data.columns' must be a mapping.")
    column_mapping: dict[str, str] = {}
    for key in REQUIRED_CONFIG_COLUMNS:
        raw_name = raw_mapping.get(key)
        if not isinstance(raw_name, str) or not raw_name.strip():
            raise ValueError(f"Config key 'data.columns.{key}' must be a non-empty string.")
        column_mapping[key] = raw_name
    exchange_rate_spec = read_exchange_rate_variant_spec(config)

    workbook_frame = pd.read_excel(workbook_path, sheet_name=sheet_name)
    missing_non_fx_columns = [
        source_name
        for config_key, source_name in column_mapping.items()
        if config_key not in {"neer", "rubusd", "rubcny"}
        and source_name not in workbook_frame.columns
    ]
    if missing_non_fx_columns:
        raise ValueError(
            "Required source columns are missing in primary sheet "
            f"'{sheet_name}': {missing_non_fx_columns}"
        )
    selected_source_column = str(exchange_rate_spec["source_column"])
    if selected_source_column not in workbook_frame.columns:
        raise ValueError(
            "Selected exchange-rate variant "
            f"'{exchange_rate_spec['exchange_rate_variant']}' requires source column "
            f"'{selected_source_column}' in primary sheet '{sheet_name}', but it was not found."
        )
    missing_optional_fx_columns = [
        source_name
        for config_key, source_name in column_mapping.items()
        if config_key in {"neer", "rubusd", "rubcny"}
        and source_name not in workbook_frame.columns
    ]
    optional_fx_series: dict[str, pd.Series] = {}
    for config_key in ("neer", "rubusd", "rubcny"):
        source_name = column_mapping[config_key]
        raw_column = f"{config_key}_raw"
        if source_name in workbook_frame.columns:
            optional_fx_series[raw_column] = pd.to_numeric(
                workbook_frame[source_name],
                errors="coerce",
            )
            continue
        optional_fx_series[raw_column] = pd.Series(
            np.nan,
            index=workbook_frame.index,
            dtype=float,
        )

    raw_frame = pd.DataFrame(
        {
            "date": _normalize_monthly_dates(workbook_frame[column_mapping["date"]]),
            "cpi_raw": pd.to_numeric(workbook_frame[column_mapping["cpi"]], errors="coerce"),
            "ruonia_raw": pd.to_numeric(
                workbook_frame[column_mapping["ruonia"]], errors="coerce"
            ),
            "activity_raw": pd.to_numeric(
                workbook_frame[column_mapping["activity"]], errors="coerce"
            ),
            "neer_raw": optional_fx_series["neer_raw"],
            "rubusd_raw": optional_fx_series["rubusd_raw"],
            "rubcny_raw": optional_fx_series["rubcny_raw"],
        }
    )
    raw_frame = raw_frame.sort_values("date", kind="stable").reset_index(drop=True)
    brent_raw_frame = pd.DataFrame(
        {
            "date": _normalize_monthly_dates(workbook_frame[column_mapping["date"]]),
            "brent_raw": pd.to_numeric(workbook_frame[column_mapping["brent"]], errors="coerce"),
        }
    )
    brent_raw_frame = brent_raw_frame.sort_values("date", kind="stable").reset_index(
        drop=True
    )

    if raw_frame["date"].notna().sum() == 0:
        raise ValueError("No valid dates were parsed from primary workbook source column.")

    metadata = {
        "source_workbook": str(workbook_path),
        "source_sheet": sheet_name,
        "source_sha256": _sha256_file(workbook_path),
        "source_row_count": int(workbook_frame.shape[0]),
        "source_column_count": int(workbook_frame.shape[1]),
        "canonical_row_count": int(raw_frame.shape[0]),
        "canonical_columns": list(CANONICAL_COLUMN_ORDER),
        "source_fx_columns": {
            "baseline": column_mapping["neer"],
            "usdrub": column_mapping["rubusd"],
            "cnyrub": column_mapping["rubcny"],
        },
        "missing_optional_fx_columns": missing_optional_fx_columns,
        "supplementary_brent_columns": list(SUPPLEMENTARY_BRENT_COLUMN_ORDER),
        "source_brent_column": column_mapping["brent"],
        "supplementary_brent_row_count": int(brent_raw_frame.shape[0]),
        "parsed_date_count": int(raw_frame["date"].notna().sum()),
    }
    return IngestionResult(
        raw_frame=raw_frame,
        metadata=metadata,
        brent_raw_frame=brent_raw_frame,
    )
