"""Narrow shared config helpers for repeated boundary parsing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

import pandas as pd


ALLOWED_EXCHANGE_RATE_VARIANTS: tuple[str, ...] = ("baseline", "usdrub", "cnyrub")
CANONICAL_EXCHANGE_RATE_PROVENANCE_KEYS: tuple[str, ...] = (
    "exchange_rate_variant",
    "exchange_rate_source_column",
    "exchange_rate_formula",
    "exchange_rate_positive_direction",
)
_EXCHANGE_RATE_VARIANT_CONFIG_KEYS: dict[str, str] = {
    "baseline": "neer",
    "usdrub": "rubusd",
    "cnyrub": "rubcny",
}
_EXCHANGE_RATE_VARIANT_RAW_COLUMNS: dict[str, str] = {
    "baseline": "neer_raw",
    "usdrub": "rubusd_raw",
    "cnyrub": "rubcny_raw",
}
_EXCHANGE_RATE_VARIANT_LOG_DIFF_MULTIPLIERS: dict[str, float] = {
    "baseline": -100.0,
    "usdrub": 100.0,
    "cnyrub": 100.0,
}
_EXCHANGE_RATE_VARIANT_POSITIVE_DIRECTIONS: dict[str, str] = {
    "baseline": (
        "Positive ex means RUB depreciation; NEER appreciation is inverted by construction."
    ),
    "usdrub": "Positive ex means RUB depreciation; a higher RUBUSD level is a weaker RUB.",
    "cnyrub": "Positive ex means RUB depreciation; a higher RUBCNY level is a weaker RUB.",
}


def read_required(config: Mapping[str, Any], dotted_key: str) -> Any:
    """Read a required dotted config key and raise on missing segments."""
    current: Any = config
    for segment in dotted_key.split("."):
        if not isinstance(current, Mapping) or segment not in current:
            raise ValueError(f"Missing required config key: {dotted_key}")
        current = current[segment]
    return current


def read_optional(
    config: Mapping[str, Any], dotted_key: str, default: Any = None
) -> Any:
    """Read an optional dotted config key and return the provided default if absent."""
    current: Any = config
    for segment in dotted_key.split("."):
        if not isinstance(current, Mapping) or segment not in current:
            return default
        current = current[segment]
    return current


def parse_month_end(value: str, config_key: str) -> pd.Timestamp:
    """Parse a YYYY-MM config value into a month-end timestamp."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Config key '{config_key}' must be a non-empty string.")
    try:
        return pd.Period(value, freq="M").to_timestamp("M")
    except Exception as exc:
        raise ValueError(
            f"Config key '{config_key}' must be in YYYY-MM format. Value: {value}"
        ) from exc


def read_exchange_rate_variant(config: Mapping[str, Any]) -> str:
    """Read and validate the configured exchange-rate variant selector."""
    variant = read_required(config, "model.exchange_rate_variant")
    if not isinstance(variant, str) or not variant.strip():
        raise ValueError("Config key 'model.exchange_rate_variant' must be a non-empty string.")
    normalized_variant = variant.strip()
    if normalized_variant not in ALLOWED_EXCHANGE_RATE_VARIANTS:
        raise ValueError(
            "Config key 'model.exchange_rate_variant' must be one of "
            f"{list(ALLOWED_EXCHANGE_RATE_VARIANTS)}."
        )
    return normalized_variant


def read_exchange_rate_variant_spec(config: Mapping[str, Any]) -> dict[str, Any]:
    """Resolve the configured exchange-rate variant into source and transform details."""
    variant = read_exchange_rate_variant(config)
    config_column_key = _EXCHANGE_RATE_VARIANT_CONFIG_KEYS[variant]
    source_column = read_required(config, f"data.columns.{config_column_key}")
    if not isinstance(source_column, str) or not source_column.strip():
        raise ValueError(
            f"Config key 'data.columns.{config_column_key}' must be a non-empty string."
        )
    multiplier = _EXCHANGE_RATE_VARIANT_LOG_DIFF_MULTIPLIERS[variant]
    formula = f"{multiplier:+.0f} * Delta log({source_column})"
    return {
        "exchange_rate_variant": variant,
        "config_column_key": config_column_key,
        "source_column": source_column,
        "raw_frame_column": _EXCHANGE_RATE_VARIANT_RAW_COLUMNS[variant],
        "log_diff_multiplier": multiplier,
        "formula": formula,
        "positive_direction": _EXCHANGE_RATE_VARIANT_POSITIVE_DIRECTIONS[variant],
    }


def build_exchange_rate_provenance_from_config(
    config: Mapping[str, Any],
) -> dict[str, str]:
    """Build the canonical persisted FX provenance bundle from config."""
    exchange_rate_spec = read_exchange_rate_variant_spec(config)
    return {
        "exchange_rate_variant": str(exchange_rate_spec["exchange_rate_variant"]),
        "exchange_rate_source_column": str(exchange_rate_spec["source_column"]),
        "exchange_rate_formula": str(exchange_rate_spec["formula"]),
        "exchange_rate_positive_direction": str(
            exchange_rate_spec["positive_direction"]
        ),
    }


def read_exchange_rate_provenance(
    payload: Mapping[str, Any], *, source_label: str
) -> dict[str, str]:
    """Read and validate the canonical FX provenance fields from a payload."""
    provenance: dict[str, str] = {}
    for key in CANONICAL_EXCHANGE_RATE_PROVENANCE_KEYS:
        value = payload.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(
                f"{source_label} must contain non-empty string field {key!r}."
            )
        provenance[key] = value
    return provenance


def load_run_metadata_exchange_rate_provenance(
    run_metadata_path: Path,
) -> dict[str, str]:
    """Load canonical FX provenance from persisted run_metadata.json."""
    if not run_metadata_path.exists():
        raise FileNotFoundError(
            "Missing required run metadata for FX provenance: "
            f"{run_metadata_path.as_posix()}"
        )
    parsed = json.loads(run_metadata_path.read_text(encoding="utf-8"))
    if not isinstance(parsed, Mapping):
        raise ValueError(
            "run_metadata.json must contain a JSON object with canonical FX provenance."
        )
    return read_exchange_rate_provenance(
        parsed,
        source_label=str(run_metadata_path.as_posix()),
    )


def assert_exchange_rate_provenance_matches(
    *,
    expected: Mapping[str, Any],
    observed: Mapping[str, Any],
    source_label: str,
) -> None:
    """Fail fast when a phase-local echoed provenance surface drifts from the run-level contract."""
    for key in CANONICAL_EXCHANGE_RATE_PROVENANCE_KEYS:
        if str(observed[key]) != str(expected[key]):
            raise ValueError(
                f"{source_label} contains {key!r}={observed[key]!r}, which does not "
                f"match canonical run metadata value {expected[key]!r}."
            )
