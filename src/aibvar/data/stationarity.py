"""Stationarity diagnostics for the final Phase 2 modeled panel."""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np
import pandas as pd
from statsmodels.tsa.stattools import adfuller, kpss

from aibvar._config import read_optional


STATIONARITY_SUPPORTED = "stationary_supported"
NONSTATIONARITY_SUPPORTED = "nonstationary_supported"
MIXED_EVIDENCE = "mixed_evidence"
TEST_UNAVAILABLE = "test_unavailable"
DEFAULT_STATIONARITY_VARIABLES: tuple[str, ...] = ("pi", "i", "y", "ex")


@dataclass(frozen=True)
class StationarityDiagnosticsResult:
    """Normalized ADF and KPSS diagnostics plus joint interpretation summary."""

    summary_records: list[dict[str, Any]]
    test_records: list[dict[str, Any]]


def _run_adf_test(
    *, series_name: str, series: pd.Series, alpha: float
) -> dict[str, Any]:
    clean = pd.to_numeric(series, errors="coerce").dropna()
    base_record: dict[str, Any] = {
        "series": series_name,
        "test_name": "ADF",
        "null_hypothesis": "unit_root_present",
        "alpha": alpha,
        "statistic": None,
        "p_value": None,
        "used_lags": None,
        "nobs": int(clean.shape[0]),
        "critical_values": None,
        "reject_null": None,
        "status": TEST_UNAVAILABLE,
        "warning": None,
    }
    if clean.shape[0] < 8:
        base_record["warning"] = (
            f"Series '{series_name}' has fewer than 8 finite observations for ADF."
        )
        return base_record

    try:
        with warnings.catch_warnings(record=True) as captured_warnings:
            warnings.simplefilter("always")
            statistic, p_value, used_lags, nobs, critical_values, _ = adfuller(
                clean.to_numpy(dtype=float),
                autolag="AIC",
            )
        base_record.update(
            {
                "statistic": float(statistic),
                "p_value": float(p_value),
                "used_lags": int(used_lags),
                "nobs": int(nobs),
                "critical_values": {
                    key: float(value) for key, value in critical_values.items()
                },
                "reject_null": bool(float(p_value) < alpha),
                "status": "computed",
                "warning": "; ".join(
                    str(warning.message) for warning in captured_warnings
                )
                or None,
            }
        )
        return base_record
    except Exception as exc:
        base_record["warning"] = f"{type(exc).__name__}: {exc}"
        return base_record


def _run_kpss_test(
    *, series_name: str, series: pd.Series, alpha: float
) -> dict[str, Any]:
    clean = pd.to_numeric(series, errors="coerce").dropna()
    base_record: dict[str, Any] = {
        "series": series_name,
        "test_name": "KPSS",
        "null_hypothesis": "level_stationary",
        "alpha": alpha,
        "statistic": None,
        "p_value": None,
        "used_lags": None,
        "nobs": int(clean.shape[0]),
        "critical_values": None,
        "reject_null": None,
        "status": TEST_UNAVAILABLE,
        "warning": None,
    }
    if clean.shape[0] < 8:
        base_record["warning"] = (
            f"Series '{series_name}' has fewer than 8 finite observations for KPSS."
        )
        return base_record

    try:
        with warnings.catch_warnings(record=True) as captured_warnings:
            warnings.simplefilter("always")
            statistic, p_value, used_lags, critical_values = kpss(
                clean.to_numpy(dtype=float),
                regression="c",
                nlags="auto",
            )
        base_record.update(
            {
                "statistic": float(statistic),
                "p_value": float(p_value),
                "used_lags": int(used_lags),
                "critical_values": {
                    key: float(value) for key, value in critical_values.items()
                },
                "reject_null": bool(float(p_value) < alpha),
                "status": "computed",
                "warning": "; ".join(
                    str(warning.message) for warning in captured_warnings
                )
                or None,
            }
        )
        return base_record
    except Exception as exc:
        base_record["warning"] = f"{type(exc).__name__}: {exc}"
        return base_record


def run_stationarity_diagnostics(
    *, final_panel: pd.DataFrame, config: Mapping[str, Any]
) -> StationarityDiagnosticsResult:
    """Run report-only ADF and KPSS diagnostics on configured final modeled variables."""
    alpha_value = read_optional(config, "data.qc.stationarity_alpha", 0.05)
    if not isinstance(alpha_value, (int, float)) or not (0.0 < float(alpha_value) < 1.0):
        raise ValueError("Config key 'data.qc.stationarity_alpha' must be between 0 and 1.")
    alpha = float(alpha_value)

    configured_variables = read_optional(
        config,
        "data.qc.stationarity_checked_variables",
        list(DEFAULT_STATIONARITY_VARIABLES),
    )
    if not isinstance(configured_variables, list) or not configured_variables:
        raise ValueError(
            "Config key 'data.qc.stationarity_checked_variables' must be a non-empty list."
        )
    if any(not isinstance(item, str) or not item.strip() for item in configured_variables):
        raise ValueError(
            "Config key 'data.qc.stationarity_checked_variables' must contain non-empty strings."
        )

    missing_columns = [
        variable for variable in configured_variables if variable not in final_panel.columns
    ]
    if missing_columns:
        raise ValueError(
            "Final panel missing stationarity variables required by config: "
            f"{missing_columns}"
        )

    summary_records: list[dict[str, Any]] = []
    test_records: list[dict[str, Any]] = []
    for variable in configured_variables:
        adf_record = _run_adf_test(series_name=variable, series=final_panel[variable], alpha=alpha)
        kpss_record = _run_kpss_test(
            series_name=variable, series=final_panel[variable], alpha=alpha
        )
        test_records.extend([adf_record, kpss_record])

        adf_reject = adf_record["reject_null"]
        kpss_reject = kpss_record["reject_null"]
        if adf_record["status"] != "computed" or kpss_record["status"] != "computed":
            combined_status = TEST_UNAVAILABLE
        elif bool(adf_reject) and not bool(kpss_reject):
            combined_status = STATIONARITY_SUPPORTED
        elif not bool(adf_reject) and bool(kpss_reject):
            combined_status = NONSTATIONARITY_SUPPORTED
        else:
            combined_status = MIXED_EVIDENCE

        warnings_list = [
            warning_text
            for warning_text in (adf_record["warning"], kpss_record["warning"])
            if warning_text
        ]
        summary_records.append(
            {
                "series": variable,
                "combined_status": combined_status,
                "alpha": alpha,
                "finite_observation_count": int(
                    np.isfinite(pd.to_numeric(final_panel[variable], errors="coerce")).sum()
                ),
                "adf_p_value": adf_record["p_value"],
                "adf_reject_null": adf_reject,
                "kpss_p_value": kpss_record["p_value"],
                "kpss_reject_null": kpss_reject,
                "warning": " | ".join(warnings_list) or None,
            }
        )

    return StationarityDiagnosticsResult(
        summary_records=summary_records,
        test_records=test_records,
    )
