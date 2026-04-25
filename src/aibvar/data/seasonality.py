"""Raw-series seasonality diagnostics and adjustment policy for Phase 2."""

from __future__ import annotations

import json
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import pandas as pd

from aibvar._config import read_optional


REQUIRED_RAW_COLUMNS: tuple[str, ...] = (
    "date",
    "cpi_raw",
    "ruonia_raw",
    "activity_raw",
    "neer_raw",
)
SUPPORTED_ELIGIBLE_SERIES: tuple[str, ...] = ("activity_raw", "cpi_raw")
POLICY_EXCLUDED_SERIES: tuple[str, ...] = ("ruonia_raw", "neer_raw")
R_ANALYZE_SCRIPT = """\
args <- commandArgs(trailingOnly = TRUE)
infile <- args[1]
outfile <- args[2]
backend <- args[3]
initial_alpha <- as.numeric(args[4])
residual_alpha <- as.numeric(args[5])

suppressPackageStartupMessages(library(jsonlite))

build_base_result <- function() {
  list(
    adjustment_applied = FALSE,
    initial = list(
      diagnostic_name = NULL,
      statistic = NULL,
      p_value = NULL,
      decision_status = "test_unavailable",
      diagnostic_payload = list()
    ),
    residual = list(
      diagnostic_name = NULL,
      statistic = NULL,
      p_value = NULL,
      decision_status = "test_unavailable",
      diagnostic_payload = list()
    ),
    adjusted = NULL
  )
}

df <- read.csv(infile, stringsAsFactors = FALSE)
vals <- as.numeric(df$value)
date_vals <- as.Date(df$date)
idx <- which(!is.na(vals) & !is.na(date_vals))
result <- build_base_result()
result$adjusted <- vals

if (length(idx) < 24) {
  result$initial$decision_status <- "test_unavailable"
  result$initial$diagnostic_payload <- list(
    reason = "insufficient_observations",
    non_missing_observation_count = length(idx)
  )
  result$residual$decision_status <- "test_unavailable"
  result$residual$diagnostic_payload <- list(
    reason = "insufficient_observations",
    non_missing_observation_count = length(idx)
  )
  write_json(result, outfile, auto_unbox = TRUE, null = "null")
  quit(status = 0)
}

start_year <- as.integer(format(date_vals[idx[1]], "%Y"))
start_month <- as.integer(format(date_vals[idx[1]], "%m"))
ts_vals <- ts(vals[idx], start = c(start_year, start_month), frequency = 12)

if (backend == "tramoseats_rjdemetra") {
  suppressPackageStartupMessages(library(RJDemetra))
  fit <- jtramoseats(ts_vals)
  adjusted <- as.numeric(get_indicators(fit, c("sa"))$sa)
  fit_r <- jSA2R(fit)
  combined_test <- unclass(fit_r$diagnostics$combined_test)
  stable_tests <- combined_test$tests_for_stable_seasonality
  initial_decision <- ifelse(
    identical(combined_test$combined_seasonality_test, "Present"),
    "seasonality_detected",
    "no_seasonality_detected"
  )
  result$initial <- list(
    diagnostic_name = "combined_seasonality_test",
    statistic = NULL,
    p_value = NULL,
    decision_status = initial_decision,
    diagnostic_payload = list(
      combined_seasonality_test = combined_test$combined_seasonality_test,
      stable_tests = stable_tests
    )
  )
  if (initial_decision == "seasonality_detected") {
    result$adjustment_applied <- TRUE
    result$adjusted[idx] <- adjusted
    residual_tests <- fit_r$diagnostics$residuals_test
    row_names <- rownames(residual_tests)
    relevant_rows <- row_names %in% c(
      "Residual seasonality (entire series)",
      "Residual seasonality (last 3 years)"
    )
    relevant_payload <- residual_tests[relevant_rows, , drop = FALSE]
    relevant_p_values <- relevant_payload$P.value[!is.na(relevant_payload$P.value)]
    residual_detected <- length(relevant_p_values) > 0 &&
      any(relevant_p_values < residual_alpha)
    result$residual <- list(
      diagnostic_name = "residual_seasonality_test",
      statistic = NULL,
      p_value = if (length(relevant_p_values) > 0) {
        min(relevant_p_values)
      } else {
        NULL
      },
      decision_status = ifelse(
        residual_detected,
        "residual_seasonality_detected",
        "no_residual_seasonality_detected"
      ),
      diagnostic_payload = list(
        residual_tests = relevant_payload
      )
    )
  } else {
    result$residual$decision_status <- "not_applicable_no_adjustment"
    result$residual$diagnostic_payload <- list(
      reason = "no_initial_seasonality_detected"
    )
  }
} else if (backend == "x13_fallback") {
  suppressPackageStartupMessages(library(seasonal))
  fit <- seas(ts_vals)
  adjusted <- as.numeric(final(fit))
  diagnostics <- udg(fit)
  initial_qs <- diagnostics[["qssori"]]
  initial_p_value <- if (length(initial_qs) >= 2) initial_qs[[2]] else NULL
  initial_decision <- ifelse(
    !is.null(initial_p_value) && initial_p_value < initial_alpha,
    "seasonality_detected",
    "no_seasonality_detected"
  )
  result$initial <- list(
    diagnostic_name = "qssori",
    statistic = if (length(initial_qs) >= 1) initial_qs[[1]] else NULL,
    p_value = initial_p_value,
    decision_status = initial_decision,
    diagnostic_payload = list(
      qssori = initial_qs,
      qsori = diagnostics[["qsori"]],
      seasonal_frequency = diagnostics[["showseasonalfreq"]]
    )
  )
  if (initial_decision == "seasonality_detected") {
    result$adjustment_applied <- TRUE
    result$adjusted[idx] <- adjusted
    residual_qs <- diagnostics[["qssrsd"]]
    residual_p_value <- if (length(residual_qs) >= 2) residual_qs[[2]] else NULL
    residual_detected <- !is.null(residual_p_value) && residual_p_value < residual_alpha
    result$residual <- list(
      diagnostic_name = "qssrsd",
      statistic = if (length(residual_qs) >= 1) residual_qs[[1]] else NULL,
      p_value = residual_p_value,
      decision_status = ifelse(
        residual_detected,
        "residual_seasonality_detected",
        "no_residual_seasonality_detected"
      ),
      diagnostic_payload = list(
        qssrsd = residual_qs,
        qsrsd = diagnostics[["qsrsd"]]
      )
    )
  } else {
    result$residual$decision_status <- "not_applicable_no_adjustment"
    result$residual$diagnostic_payload <- list(
      reason = "no_initial_seasonality_detected"
    )
  }
} else {
  stop("Unsupported seasonality backend: ", backend)
}

write_json(result, outfile, auto_unbox = TRUE, null = "null")
"""


@dataclass(frozen=True)
class SeasonalityResult:
    """Raw-frame adjustment plus normalized initial and residual diagnostics."""

    adjusted_raw_frame: pd.DataFrame
    initial_detection_records: list[dict[str, Any]]
    residual_detection_records: list[dict[str, Any]]
    policy_exclusion_records: list[dict[str, Any]]
    warnings: list[str]
    backend_provenance: dict[str, Any]


def _r_package_available(package_name: str, rscript_cmd: str) -> bool:
    command = [
        rscript_cmd,
        "-e",
        f"suppressPackageStartupMessages(library({package_name})); cat('ok')",
    ]
    try:
        result = subprocess.run(command, text=True, capture_output=True, check=False)
    except FileNotFoundError:
        return False
    return result.returncode == 0


def _resolve_backend(rscript_cmd: str) -> dict[str, Any]:
    available_backends = {
        "rjdemetra": _r_package_available("RJDemetra", rscript_cmd=rscript_cmd),
        "seasonal": _r_package_available("seasonal", rscript_cmd=rscript_cmd),
        "x13binary": _r_package_available("x13binary", rscript_cmd=rscript_cmd),
    }
    if available_backends["rjdemetra"]:
        selected_backend = "tramoseats_rjdemetra"
    elif available_backends["seasonal"] and available_backends["x13binary"]:
        selected_backend = "x13_fallback"
    else:
        selected_backend = "none"
    return {
        "rscript_cmd": rscript_cmd,
        "available_backends": available_backends,
        "selected_backend": selected_backend,
    }


def _run_backend_seasonality_analysis(
    *,
    dates: pd.Series,
    series: pd.Series,
    backend_used: str,
    initial_alpha: float,
    residual_alpha: float,
    rscript_cmd: str,
) -> tuple[pd.Series, dict[str, Any]]:
    payload = pd.DataFrame(
        {
            "date": dates.dt.strftime("%Y-%m-%d"),
            "value": pd.to_numeric(series, errors="coerce"),
        }
    )
    with tempfile.TemporaryDirectory(prefix="aibvar_raw_seasonality_") as temp_dir:
        temp_path = Path(temp_dir)
        input_path = temp_path / "seasonality_input.csv"
        output_path = temp_path / "seasonality_output.json"
        script_path = temp_path / "seasonality_analyze.R"
        payload.to_csv(input_path, index=False)
        script_path.write_text(R_ANALYZE_SCRIPT, encoding="utf-8")

        command = [
            rscript_cmd,
            str(script_path),
            str(input_path),
            str(output_path),
            backend_used,
            str(initial_alpha),
            str(residual_alpha),
        ]
        result = subprocess.run(command, text=True, capture_output=True, check=False)
        if result.returncode != 0:
            details = (result.stderr or result.stdout).strip()
            raise RuntimeError(
                f"Seasonality analysis failed using backend '{backend_used}'. Details: {details}"
            )

        parsed_output = json.loads(output_path.read_text(encoding="utf-8"))
        if not isinstance(parsed_output, dict):
            raise RuntimeError(
                f"Seasonality backend '{backend_used}' returned a non-object payload."
            )

    adjusted_values = pd.to_numeric(parsed_output.get("adjusted", []), errors="coerce")
    if adjusted_values.shape[0] != series.shape[0]:
        raise RuntimeError(
            f"Seasonality backend '{backend_used}' returned {adjusted_values.shape[0]} "
            f"rows for a {series.shape[0]}-row input series."
        )
    adjusted_series = pd.Series(adjusted_values, index=series.index, dtype=float)
    return adjusted_series, parsed_output


def apply_seasonality_policy(raw_frame: pd.DataFrame, config: Mapping[str, Any]) -> SeasonalityResult:
    """Apply raw-series seasonality diagnostics and adjustment before final transforms."""
    missing_columns = [column for column in REQUIRED_RAW_COLUMNS if column not in raw_frame]
    if missing_columns:
        raise ValueError(f"Raw frame missing required columns: {missing_columns}")
    if not pd.api.types.is_datetime64_any_dtype(raw_frame["date"]):
        raise ValueError("Raw frame column 'date' must be datetime64-like.")

    initial_alpha_value = read_optional(config, "data.qc.seasonality_alpha", 0.05)
    if not isinstance(initial_alpha_value, (int, float)) or not (
        0.0 < float(initial_alpha_value) < 1.0
    ):
        raise ValueError("Config key 'data.qc.seasonality_alpha' must be between 0 and 1.")
    initial_alpha = float(initial_alpha_value)

    residual_alpha_value = read_optional(config, "data.qc.residual_seasonality_alpha", 0.05)
    if not isinstance(residual_alpha_value, (int, float)) or not (
        0.0 < float(residual_alpha_value) < 1.0
    ):
        raise ValueError(
            "Config key 'data.qc.residual_seasonality_alpha' must be between 0 and 1."
        )
    residual_alpha = float(residual_alpha_value)

    eligible_series_value = read_optional(
        config,
        "data.qc.raw_seasonality_eligible_series",
        list(SUPPORTED_ELIGIBLE_SERIES),
    )
    if not isinstance(eligible_series_value, list) or not eligible_series_value:
        raise ValueError(
            "Config key 'data.qc.raw_seasonality_eligible_series' must be a non-empty list."
        )
    if any(
        not isinstance(item, str) or item not in SUPPORTED_ELIGIBLE_SERIES
        for item in eligible_series_value
    ):
        raise ValueError(
            "Config key 'data.qc.raw_seasonality_eligible_series' must contain only "
            f"{list(SUPPORTED_ELIGIBLE_SERIES)}."
        )
    if len(set(eligible_series_value)) != len(eligible_series_value):
        raise ValueError(
            "Config key 'data.qc.raw_seasonality_eligible_series' must not contain duplicates."
        )

    rscript_cmd_value = read_optional(config, "data.qc.rscript_cmd", "Rscript")
    if not isinstance(rscript_cmd_value, str) or not rscript_cmd_value.strip():
        raise ValueError("Config key 'data.qc.rscript_cmd' must be a non-empty string.")
    rscript_cmd = rscript_cmd_value

    backend_provenance = _resolve_backend(rscript_cmd=rscript_cmd)
    selected_backend = str(backend_provenance["selected_backend"])
    if selected_backend == "none":
        eligible_with_data = [
            series_name
            for series_name in eligible_series_value
            if int(raw_frame[series_name].dropna().shape[0]) >= 24
        ]
        if eligible_with_data:
            raise RuntimeError(
                "No supported seasonality backend is available for eligible raw series. "
                "Required: RJDemetra primary or X-13 fallback (seasonal + x13binary). "
                f"Eligible series with sufficient data: {eligible_with_data}"
            )

    adjusted_raw_frame = raw_frame.copy()
    initial_detection_records: list[dict[str, Any]] = []
    residual_detection_records: list[dict[str, Any]] = []
    policy_exclusion_records: list[dict[str, Any]] = []
    warnings: list[str] = []

    for series_name in POLICY_EXCLUDED_SERIES:
        policy_exclusion_records.append(
            {
                "series": series_name,
                "decision_status": "policy_excluded",
                "policy_reason": (
                    "Financial/raw-rate input is excluded from seasonal adjustment policy."
                ),
            }
        )

    for series_name in eligible_series_value:
        clean_observation_count = int(raw_frame[series_name].dropna().shape[0])
        if clean_observation_count < 24:
            initial_detection_records.append(
                {
                    "series": series_name,
                    "backend_used": selected_backend,
                    "diagnostic_name": None,
                    "statistic": None,
                    "p_value": None,
                    "decision_alpha": initial_alpha,
                    "decision_status": "test_unavailable",
                    "adjustment_applied": False,
                    "non_missing_observation_count": clean_observation_count,
                    "diagnostic_payload": {"reason": "insufficient_observations"},
                }
            )
            residual_detection_records.append(
                {
                    "series": series_name,
                    "backend_used": selected_backend,
                    "diagnostic_name": None,
                    "statistic": None,
                    "p_value": None,
                    "decision_alpha": residual_alpha,
                    "decision_status": "test_unavailable",
                    "adjustment_applied": False,
                    "non_missing_observation_count": clean_observation_count,
                    "diagnostic_payload": {"reason": "insufficient_observations"},
                }
            )
            continue

        adjusted_series, backend_payload = _run_backend_seasonality_analysis(
            dates=adjusted_raw_frame["date"],
            series=adjusted_raw_frame[series_name],
            backend_used=selected_backend,
            initial_alpha=initial_alpha,
            residual_alpha=residual_alpha,
            rscript_cmd=rscript_cmd,
        )
        adjustment_applied = bool(backend_payload.get("adjustment_applied"))
        if adjustment_applied:
            adjusted_raw_frame[series_name] = adjusted_series
            if selected_backend == "x13_fallback":
                warnings.append(
                    "QC_WARNING_X13_FALLBACK: RJDemetra unavailable; X-13 fallback used for "
                    f"raw series '{series_name}'."
                )

        initial_payload = backend_payload.get("initial", {})
        residual_payload = backend_payload.get("residual", {})
        initial_detection_records.append(
            {
                "series": series_name,
                "backend_used": selected_backend,
                "diagnostic_name": initial_payload.get("diagnostic_name"),
                "statistic": initial_payload.get("statistic"),
                "p_value": initial_payload.get("p_value"),
                "decision_alpha": initial_alpha,
                "decision_status": initial_payload.get("decision_status"),
                "adjustment_applied": adjustment_applied,
                "non_missing_observation_count": clean_observation_count,
                "diagnostic_payload": initial_payload.get("diagnostic_payload", {}),
            }
        )
        residual_detection_records.append(
            {
                "series": series_name,
                "backend_used": selected_backend,
                "diagnostic_name": residual_payload.get("diagnostic_name"),
                "statistic": residual_payload.get("statistic"),
                "p_value": residual_payload.get("p_value"),
                "decision_alpha": residual_alpha,
                "decision_status": residual_payload.get("decision_status"),
                "adjustment_applied": adjustment_applied,
                "non_missing_observation_count": clean_observation_count,
                "diagnostic_payload": residual_payload.get("diagnostic_payload", {}),
            }
        )

    return SeasonalityResult(
        adjusted_raw_frame=adjusted_raw_frame,
        initial_detection_records=initial_detection_records,
        residual_detection_records=residual_detection_records,
        policy_exclusion_records=policy_exclusion_records,
        warnings=warnings,
        backend_provenance={
            **backend_provenance,
            "initial_detection_alpha": initial_alpha,
            "residual_detection_alpha": residual_alpha,
            "eligible_series": list(eligible_series_value),
        },
    )
