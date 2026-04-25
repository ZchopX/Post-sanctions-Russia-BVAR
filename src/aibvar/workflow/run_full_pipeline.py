"""Workflow entrypoint for the implemented Phase 1 through Phase 8 modes."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd
import yaml

from aibvar._config import (
    CANONICAL_EXCHANGE_RATE_PROVENANCE_KEYS,
    build_exchange_rate_provenance_from_config,
    read_exchange_rate_variant,
    read_exchange_rate_provenance,
    read_required,
)
from aibvar.data.qc import run_phase2_data_layer
from aibvar.metrics.erpt import LOCKED_REPORT_HORIZONS, validate_report_horizons
from aibvar.model.bvar import fit_pre_break_bvar
from aibvar.model.break_link import (
    build_candidate_summary_records,
    estimate_post_break_candidates,
)
from aibvar.workflow.phase4 import (
    load_existing_upstream_context,
    phase3_artifacts_complete,
    write_phase4_artifacts,
)
from aibvar.workflow.phase5 import (
    SELECTION_STATUS_SELECTED,
    phase5_artifacts_complete,
    phase5_input_artifacts_complete,
    write_phase5_artifacts,
)
from aibvar.workflow.phase6 import write_phase6_artifacts
from aibvar.workflow.phase7 import write_phase7_artifacts
from aibvar.workflow.phase8 import write_phase8_artifacts
from aibvar.workflow.phase9 import write_phase9_artifacts
from aibvar.workflow.phase10 import Phase10ReportingResult, write_phase10_artifacts
from aibvar.workflow.runtime_paths import RuntimePaths, resolve_runtime_paths


REQUIRED_SHAPE: dict[str, type] = {
    "data.sample_start": str,
    "data.sample_end": str,
    "data.sources.primary_workbook": str,
    "data.sources.primary_sheet": str,
    "data.columns.date": str,
    "data.columns.cpi": str,
    "data.columns.ruonia": str,
    "data.columns.activity": str,
    "data.columns.neer": str,
    "data.columns.rubusd": str,
    "data.columns.rubcny": str,
    "data.columns.brent": str,
    "data.qc.outlier_method": str,
    "data.qc.outlier_zscore_threshold": float,
    "data.qc.seasonality_alpha": float,
    "data.qc.raw_seasonality_eligible_series": list,
    "data.qc.residual_seasonality_alpha": float,
    "data.qc.stationarity_alpha": float,
    "data.qc.stationarity_checked_variables": list,
    "data.qc.rscript_cmd": str,
    "data.qc.write_markdown_report": bool,
    "model.break_date": str,
    "model.exchange_rate_variant": str,
    "model.baseline_lag": int,
    "model.posterior_draws": int,
    "model.robustness_lags": list,
    "model.transition_window_candidates": list,
    "robustness.fevd.enabled": bool,
    "robustness.fevd.horizon": int,
    "robustness.fevd.threshold": float,
    "robustness.stan.enabled": bool,
    "robustness.brent_exogenous.enabled": bool,
    "robustness.brent_exogenous.transform": str,
    "robustness.brent_exogenous.exogenous_tightness_multiplier": float,
    "structural.irf_horizon": int,
    "structural.max_rotation_attempts_per_draw": int,
    "erpt.report_horizons": list,
    "erpt.cumulative_denominator_floor_pp": float,
    "persistence.p_max": int,
    "persistence.bootstrap_replications": int,
    "phase9.rolling_persistence.windows": list,
    "phase9.rolling_persistence.bootstrap_replications": int,
    "phase9.anchor_erpt.trailing_window_months": int,
    "phase9.anchor_erpt.fixed_anchor_end_dates": list,
    "phase9.anchor_erpt.include_latest_available_anchor": bool,
    "phase9.anchor_erpt.report_horizons": list,
    "random.seed": int,
    "artifacts.root_dir": str,
    "artifacts.subdirs": list,
    "warnings.codes": list,
}
REQUIRED_PHASE7_WARNING_CODES: tuple[str, ...] = (
    "WARN_PERSISTENCE_HALF_LIFE_UNDEFINED",
    "WARN_PERSISTENCE_LP_UNRESOLVED",
)
PHASE3_PRIOR_ASSUMPTION_REFERENCE = (
    ".agent/references/Phase3_Minnesota_Prior_Assumption_2026-03-14.md"
)
PHASE3_ADEQUACY_REFERENCE = (
    ".agent/references/Transition_Window_Hard_Ranking_Filter_2026-03-14.md"
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the workflow entrypoint."""
    parser = argparse.ArgumentParser(description="Run AI_BVAR workflow phases.")
    parser.add_argument("--config", default="config/settings.yaml", help="Path to YAML config.")
    parser.add_argument("--dry-run", action="store_true", help="Run scaffolding dry-run only.")
    parser.add_argument(
        "--phase2-data-layer",
        action="store_true",
        help="Run Phase 2 data ingestion, transform, and QC workflow.",
    )
    parser.add_argument(
        "--phase3-baseline-bvar",
        action="store_true",
        help="Run Phase 3 baseline BVAR workflow using the in-process Phase 2 panel.",
    )
    parser.add_argument(
        "--phase4-identification-irfs",
        action="store_true",
        help="Run Phase 4 structural identification, IRF generation, and stability filtering.",
    )
    parser.add_argument(
        "--phase5-transition-window-selection",
        action="store_true",
        help="Run Phase 5 transition-window scoring and final selection.",
    )
    parser.add_argument(
        "--phase6-erpt-engine",
        action="store_true",
        help="Run Phase 6 ERPT computation and warning generation.",
    )
    parser.add_argument(
        "--phase7-persistence-estimation",
        action="store_true",
        help="Run Phase 7 persistence estimation, warnings, and LP status workflow.",
    )
    parser.add_argument(
        "--phase8-robustness-suite",
        action="store_true",
        help="Run Phase 8 robustness branch orchestration and matrix writing.",
    )
    parser.add_argument(
        "--phase9-rolling-persistence-and-anchor-erpt",
        action="store_true",
        help="Run Phase 9 rolling persistence and anchor-window ERPT extension workflow.",
    )
    parser.add_argument(
        "--phase10-final-reporting-package",
        action="store_true",
        help="Run Phase 10 final reporting package workflow from persisted artifacts.",
    )
    parser.add_argument("--run-id", required=True, help="Explicit deterministic run id.")
    return parser.parse_args(argv)


def _validate_config_shape(config: Mapping[str, Any]) -> None:
    """Validate required keys and basic value shape for workflow phases."""
    for dotted_key, expected_type in REQUIRED_SHAPE.items():
        value = read_required(config, dotted_key)
        if expected_type is float:
            if not isinstance(value, (int, float)):
                raise ValueError(
                    f"Config key '{dotted_key}' must be numeric (int or float)."
                )
            continue
        if not isinstance(value, expected_type):
            raise ValueError(
                f"Config key '{dotted_key}' must be of type {expected_type.__name__}."
            )

    transition_candidates = read_required(config, "model.transition_window_candidates")
    if any(not isinstance(item, int) for item in transition_candidates):
        raise ValueError(
            "Config key 'model.transition_window_candidates' must contain integers only."
        )

    artifact_subdirs = read_required(config, "artifacts.subdirs")
    if any(not isinstance(item, str) or not item.strip() for item in artifact_subdirs):
        raise ValueError("Config key 'artifacts.subdirs' must contain non-empty strings.")

    for dotted_key in (
        "data.qc.seasonality_alpha",
        "data.qc.residual_seasonality_alpha",
        "data.qc.stationarity_alpha",
    ):
        alpha_value = float(read_required(config, dotted_key))
        if not (0.0 < alpha_value < 1.0):
            raise ValueError(f"Config key '{dotted_key}' must be between 0 and 1.")

    raw_seasonality_eligible_series = read_required(
        config, "data.qc.raw_seasonality_eligible_series"
    )
    if not raw_seasonality_eligible_series:
        raise ValueError(
            "Config key 'data.qc.raw_seasonality_eligible_series' must be non-empty."
        )
    allowed_raw_seasonality_series = {"cpi_raw", "activity_raw"}
    if any(
        not isinstance(item, str) or item not in allowed_raw_seasonality_series
        for item in raw_seasonality_eligible_series
    ):
        raise ValueError(
            "Config key 'data.qc.raw_seasonality_eligible_series' must contain only "
            f"{sorted(allowed_raw_seasonality_series)}."
        )
    if len(set(raw_seasonality_eligible_series)) != len(raw_seasonality_eligible_series):
        raise ValueError(
            "Config key 'data.qc.raw_seasonality_eligible_series' must not contain duplicates."
        )

    stationarity_checked_variables = read_required(
        config, "data.qc.stationarity_checked_variables"
    )
    if not stationarity_checked_variables:
        raise ValueError(
            "Config key 'data.qc.stationarity_checked_variables' must be non-empty."
        )
    allowed_stationarity_variables = {"pi", "i", "y", "ex"}
    if any(
        not isinstance(item, str) or item not in allowed_stationarity_variables
        for item in stationarity_checked_variables
    ):
        raise ValueError(
            "Config key 'data.qc.stationarity_checked_variables' must contain only "
            f"{sorted(allowed_stationarity_variables)}."
        )
    if len(set(stationarity_checked_variables)) != len(stationarity_checked_variables):
        raise ValueError(
            "Config key 'data.qc.stationarity_checked_variables' must not contain duplicates."
        )

    rscript_cmd = read_required(config, "data.qc.rscript_cmd")
    if not isinstance(rscript_cmd, str) or not rscript_cmd.strip():
        raise ValueError("Config key 'data.qc.rscript_cmd' must be a non-empty string.")
    read_exchange_rate_variant(config)

    if int(read_required(config, "structural.irf_horizon")) < 48:
        raise ValueError("Config key 'structural.irf_horizon' must be >= 48.")
    if int(read_required(config, "model.posterior_draws")) <= 0:
        raise ValueError("Config key 'model.posterior_draws' must be >= 1.")
    if int(read_required(config, "structural.max_rotation_attempts_per_draw")) <= 0:
        raise ValueError(
            "Config key 'structural.max_rotation_attempts_per_draw' must be >= 1."
        )
    brent_transform = str(read_required(config, "robustness.brent_exogenous.transform"))
    if brent_transform != "diff_log_100":
        raise ValueError(
            "Config key 'robustness.brent_exogenous.transform' must be "
            "'diff_log_100'."
        )
    if (
        float(
            read_required(
                config, "robustness.brent_exogenous.exogenous_tightness_multiplier"
            )
        )
        <= 0.0
    ):
        raise ValueError(
            "Config key 'robustness.brent_exogenous.exogenous_tightness_multiplier' "
            "must be > 0."
        )
    validate_report_horizons(read_required(config, "erpt.report_horizons"))
    if float(read_required(config, "erpt.cumulative_denominator_floor_pp")) <= 0.0:
        raise ValueError(
            "Config key 'erpt.cumulative_denominator_floor_pp' must be > 0."
        )
    if int(read_required(config, "persistence.p_max")) <= 0:
        raise ValueError("Config key 'persistence.p_max' must be >= 1.")
    if int(read_required(config, "persistence.bootstrap_replications")) <= 0:
        raise ValueError(
            "Config key 'persistence.bootstrap_replications' must be >= 1."
        )
    rolling_windows = read_required(config, "phase9.rolling_persistence.windows")
    if not rolling_windows:
        raise ValueError(
            "Config key 'phase9.rolling_persistence.windows' must contain at least one window."
        )
    if any(not isinstance(item, int) or item <= 0 for item in rolling_windows):
        raise ValueError(
            "Config key 'phase9.rolling_persistence.windows' must contain positive integers only."
        )
    if int(read_required(config, "phase9.rolling_persistence.bootstrap_replications")) <= 0:
        raise ValueError(
            "Config key 'phase9.rolling_persistence.bootstrap_replications' must be >= 1."
        )
    if int(read_required(config, "phase9.anchor_erpt.trailing_window_months")) <= 0:
        raise ValueError(
            "Config key 'phase9.anchor_erpt.trailing_window_months' must be >= 1."
        )
    anchor_end_dates = read_required(config, "phase9.anchor_erpt.fixed_anchor_end_dates")
    if any(not isinstance(item, str) or not item.strip() for item in anchor_end_dates):
        raise ValueError(
            "Config key 'phase9.anchor_erpt.fixed_anchor_end_dates' must contain non-empty strings."
        )
    if not anchor_end_dates and not bool(
        read_required(config, "phase9.anchor_erpt.include_latest_available_anchor")
    ):
        raise ValueError(
            "Phase 9 requires at least one anchor source: provide "
            "'phase9.anchor_erpt.fixed_anchor_end_dates' or enable "
            "'phase9.anchor_erpt.include_latest_available_anchor'."
        )
    phase9_anchor_report_horizons = read_required(config, "phase9.anchor_erpt.report_horizons")
    if any(not isinstance(item, int) or item <= 0 for item in phase9_anchor_report_horizons):
        raise ValueError(
            "Config key 'phase9.anchor_erpt.report_horizons' must contain positive integers only."
        )
    if any(int(item) not in LOCKED_REPORT_HORIZONS for item in phase9_anchor_report_horizons):
        raise ValueError(
            "Config key 'phase9.anchor_erpt.report_horizons' must be a subset of "
            f"{list(LOCKED_REPORT_HORIZONS)}."
        )
    if 48 in [int(item) for item in phase9_anchor_report_horizons]:
        raise ValueError(
            "Config key 'phase9.anchor_erpt.report_horizons' must exclude horizon 48."
        )

    warning_codes = read_required(config, "warnings.codes")
    if any(not isinstance(item, str) or not item.strip() for item in warning_codes):
        raise ValueError("Config key 'warnings.codes' must contain non-empty strings.")
    missing_phase7_warning_codes = [
        warning_code
        for warning_code in REQUIRED_PHASE7_WARNING_CODES
        if warning_code not in warning_codes
    ]
    if missing_phase7_warning_codes:
        raise ValueError(
            "Config key 'warnings.codes' is missing required Phase 7 warning codes: "
            f"{missing_phase7_warning_codes}"
        )


def load_workflow_config(config_path: str | Path) -> dict[str, Any]:
    """Load and validate the canonical workflow YAML configuration."""
    resolved_path = Path(config_path).resolve()
    if not resolved_path.exists():
        raise FileNotFoundError(f"Config file not found: {resolved_path}")
    config = yaml.safe_load(resolved_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError("Config root must be a YAML mapping.")
    _validate_config_shape(config)
    return config


def _write_run_outputs(
    config: Mapping[str, Any],
    paths: RuntimePaths,
    run_id: str,
    *,
    dry_run: bool,
    phase_name: str,
    phase2_warnings: list[str] | None = None,
    phase3_notes: list[str] | None = None,
) -> None:
    """Write run metadata and config snapshot for reproducibility."""
    exchange_rate_provenance = build_exchange_rate_provenance_from_config(config)
    if paths.run_metadata_path.exists():
        existing_metadata = json.loads(paths.run_metadata_path.read_text(encoding="utf-8"))
        if isinstance(existing_metadata, Mapping):
            existing_provenance = read_exchange_rate_provenance(
                existing_metadata,
                source_label=str(paths.run_metadata_path.as_posix()),
            )
            for key in CANONICAL_EXCHANGE_RATE_PROVENANCE_KEYS:
                if existing_provenance[key] != exchange_rate_provenance[key]:
                    raise ValueError(
                        "Reusing the same run_id across FX variants or FX provenance "
                        "definitions is unsupported. "
                        f"Existing {key}={existing_provenance[key]!r}, current "
                        f"{key}={exchange_rate_provenance[key]!r}."
                    )
    metadata = {
        "run_id": run_id,
        "dry_run": dry_run,
        "phase": phase_name,
        "created_at_utc": datetime.now(tz=timezone.utc).isoformat(),
        "project_root": str(paths.project_root),
        "artifacts_root": str(paths.artifacts_root),
        "run_dir": str(paths.run_dir),
        "artifact_subdirectories": sorted(paths.run_artifact_dirs.keys()),
        "seed": read_required(config, "random.seed"),
        "break_date": read_required(config, "model.break_date"),
        "transition_window_candidates": read_required(
            config, "model.transition_window_candidates"
        ),
        **exchange_rate_provenance,
    }
    if phase2_warnings is not None:
        metadata["phase2_warnings"] = phase2_warnings
    if phase3_notes is not None:
        metadata["phase3_notes"] = phase3_notes
    paths.run_metadata_path.write_text(
        json.dumps(metadata, indent=2, ensure_ascii=True), encoding="utf-8"
    )
    paths.config_snapshot_path.write_text(
        yaml.safe_dump(dict(config), sort_keys=False), encoding="utf-8"
    )


def _json_default(value: Any) -> Any:
    """Serialize pandas and NumPy scalar values into JSON-safe primitives."""
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, (np.floating, np.integer)):
        return value.item()
    raise TypeError(f"Unsupported type for JSON serialization: {type(value)}")


def _write_phase3_artifacts(
    *,
    config: Mapping[str, Any],
    models_dir: Path,
    final_panel: pd.DataFrame,
    phase2_warnings: list[str],
) -> list[str]:
    """Run Phase 3 baseline estimation and materialize the locked models artifact set."""
    models_dir.mkdir(parents=True, exist_ok=True)
    seed = int(read_required(config, "random.seed"))
    break_date = str(read_required(config, "model.break_date"))
    lag_order = int(read_required(config, "model.baseline_lag"))
    posterior_draws = int(read_required(config, "model.posterior_draws"))
    exchange_rate_provenance = build_exchange_rate_provenance_from_config(config)

    pre_break_fit = fit_pre_break_bvar(
        final_panel=final_panel,
        config=config,
        num_draws=posterior_draws,
    )
    candidate_results = estimate_post_break_candidates(
        final_panel=final_panel,
        config=config,
        pre_break_fit=pre_break_fit,
        num_draws=posterior_draws,
    )
    candidate_records = build_candidate_summary_records(candidate_results)

    phase3_notes = list(phase2_warnings)
    for candidate_record in candidate_records:
        transition_window = candidate_record["transition_window"]
        if candidate_record["adequacy_status"] != "OK":
            phase3_notes.append(
                "PHASE3_CANDIDATE_ADEQUACY: "
                f"d={transition_window} status={candidate_record['adequacy_status']} "
                f"excluded_from_ranking={candidate_record['excluded_from_ranking']}"
            )
        if not candidate_record["feasible"]:
            phase3_notes.append(
                "PHASE3_CANDIDATE_INFEASIBLE: "
                f"d={transition_window} reason={candidate_record['failure_reason']}"
            )

    phase2_panel_summary = {
        "sample_start_date": final_panel["date"].min().date().isoformat(),
        "sample_end_date": final_panel["date"].max().date().isoformat(),
        "row_count": int(final_panel.shape[0]),
        "warnings": phase2_warnings,
    }
    pre_break_panel = pre_break_fit.sample.panel
    pre_break_effective_rows = int(pre_break_panel.shape[0] - lag_order)
    prior_calibration_payload = {
        **exchange_rate_provenance,
        "calibration_method": "empirical_bayes_marginal_likelihood",
        "selected_overall_tightness": pre_break_fit.calibration.selected_tightness,
        "selected_log_marginal_likelihood": pre_break_fit.calibration.selected_log_marginal_likelihood,
        "grid_points": [
            {
                "overall_tightness": point.overall_tightness,
                "log_marginal_likelihood": point.log_marginal_likelihood,
            }
            for point in pre_break_fit.calibration.grid_points
        ],
        "locked_hyperparameters": {
            "lambda_cross": pre_break_fit.calibration.lambda_cross,
            "alpha": pre_break_fit.calibration.alpha,
            "intercept_variance": pre_break_fit.calibration.intercept_variance,
            "ruonia_own_first_lag_prior_mean": 1.0,
            "other_own_first_lag_prior_mean": 0.0,
        },
        "innovation_scales": {
            variable_name: float(scale_value)
            for variable_name, scale_value in zip(
                pre_break_fit.prior.variable_names,
                pre_break_fit.calibration.innovation_scales,
                strict=True,
            )
        },
        "sample_metadata": {
            "sample_start_date": pre_break_panel["date"].min().date().isoformat(),
            "sample_end_date": pre_break_panel["date"].max().date().isoformat(),
            "raw_row_count": int(pre_break_panel.shape[0]),
            "effective_rows_after_lags": pre_break_effective_rows,
            "lag_order": lag_order,
            "variable_order": list(pre_break_fit.sample.variable_names),
            "break_date": break_date,
            "seed": seed,
        },
        "prior_variance_assumption_provenance": {
            "path": PHASE3_PRIOR_ASSUMPTION_REFERENCE,
            "purpose": (
                "Current-execution provenance for the unresolved initial "
                "pre-break coefficient-level Minnesota prior variance detail."
            ),
        },
    }

    sample_diagnostics_payload = {
        **exchange_rate_provenance,
        "model_metadata": {
            "break_date": break_date,
            "lag_order": lag_order,
            "variable_order": list(pre_break_fit.sample.variable_names),
            "seed": seed,
        },
        "phase2_final_panel": phase2_panel_summary,
        "pre_break_sample": {
            "sample_start_date": pre_break_panel["date"].min().date().isoformat(),
            "sample_end_date": pre_break_panel["date"].max().date().isoformat(),
            "row_count": int(pre_break_panel.shape[0]),
            "effective_rows_after_lags": pre_break_effective_rows,
            "lag_order": lag_order,
            "variable_order": list(pre_break_fit.sample.variable_names),
            "break_date": break_date,
        },
        "post_break_candidates": candidate_records,
    }

    transition_window_payload = {
        **exchange_rate_provenance,
        "candidate_set": list(read_required(config, "model.transition_window_candidates")),
        "break_date": break_date,
        "lag_order": lag_order,
        "variable_order": list(pre_break_fit.sample.variable_names),
        "seed": seed,
        "adequacy_reference": {
            "path": PHASE3_ADEQUACY_REFERENCE,
            "threshold_rule": (
                "effective_rows_after_lags < regressors_per_equation"
            ),
        },
        "candidates": candidate_records,
    }

    prior_calibration_path = models_dir / "prior_calibration.json"
    sample_diagnostics_path = models_dir / "sample_diagnostics.json"
    transition_candidates_path = models_dir / "transition_window_candidates.json"
    pre_break_draws_path = models_dir / "pre_break_posterior_draws.npz"
    candidate_draw_dir = models_dir / "post_break_candidate_draws"

    prior_calibration_path.write_text(
        json.dumps(prior_calibration_payload, indent=2, default=_json_default),
        encoding="utf-8",
    )
    sample_diagnostics_path.write_text(
        json.dumps(sample_diagnostics_payload, indent=2, default=_json_default),
        encoding="utf-8",
    )
    transition_candidates_path.write_text(
        json.dumps(transition_window_payload, indent=2, default=_json_default),
        encoding="utf-8",
    )

    pre_break_metadata = {
        **exchange_rate_provenance,
        "sample_start_date": pre_break_panel["date"].min().date().isoformat(),
        "sample_end_date": pre_break_panel["date"].max().date().isoformat(),
        "row_count": int(pre_break_panel.shape[0]),
        "effective_rows_after_lags": pre_break_effective_rows,
        "lag_order": lag_order,
        "variable_order": list(pre_break_fit.draws.variable_names),
        "break_date": break_date,
        "seed": seed,
        "draw_count": int(pre_break_fit.draws.coefficient_draws.shape[0]),
    }
    np.savez_compressed(
        pre_break_draws_path,
        coefficient_draws=pre_break_fit.draws.coefficient_draws,
        covariance_draws=pre_break_fit.draws.covariance_draws,
        posterior_mean=pre_break_fit.posterior.posterior_mean,
        posterior_row_cov=pre_break_fit.posterior.posterior_row_cov,
        posterior_scale_matrix=pre_break_fit.posterior.posterior_scale_matrix,
        posterior_degrees_of_freedom=np.asarray(
            [pre_break_fit.posterior.posterior_degrees_of_freedom], dtype=int
        ),
        variable_names=np.asarray(pre_break_fit.draws.variable_names),
        regressor_labels=np.asarray(pre_break_fit.draws.regressor_labels),
        metadata_json=np.asarray(
            [
                json.dumps(
                    pre_break_metadata,
                    ensure_ascii=True,
                    default=_json_default,
                )
            ]
        ),
    )

    candidate_draw_dir.mkdir(parents=True, exist_ok=True)
    for candidate_result, candidate_record in zip(
        candidate_results, candidate_records, strict=True
    ):
        if candidate_result.draws is None or candidate_result.posterior is None:
            continue
        candidate_metadata = {
            **exchange_rate_provenance,
            "sample_start_date": candidate_record["candidate_start_date"],
            "sample_end_date": candidate_record["candidate_end_date"],
            "raw_post_break_rows": candidate_record["raw_post_break_rows"],
            "effective_rows_after_lags": candidate_record["effective_rows_after_lags"],
            "regressors_per_equation": candidate_record["regressors_per_equation"],
            "lag_order": lag_order,
            "variable_order": list(candidate_result.draws.variable_names),
            "break_date": break_date,
            "transition_window": candidate_record["transition_window"],
            "seed": seed,
            "adequacy_status": candidate_record["adequacy_status"],
            "adequacy_threshold_rule": candidate_record["adequacy_threshold_rule"],
            "excluded_from_ranking": candidate_record["excluded_from_ranking"],
            "feasible": candidate_record["feasible"],
            "failure_reason": candidate_record["failure_reason"],
            "draw_count": int(candidate_result.draws.coefficient_draws.shape[0]),
        }
        candidate_path = (
            candidate_draw_dir / f"d_{candidate_record['transition_window']}.npz"
        )
        np.savez_compressed(
            candidate_path,
            coefficient_draws=candidate_result.draws.coefficient_draws,
            covariance_draws=candidate_result.draws.covariance_draws,
            posterior_mean=candidate_result.posterior.posterior_mean,
            posterior_row_cov=candidate_result.posterior.posterior_row_cov,
            posterior_scale_matrix=candidate_result.posterior.posterior_scale_matrix,
            posterior_degrees_of_freedom=np.asarray(
                [candidate_result.posterior.posterior_degrees_of_freedom], dtype=int
            ),
            variable_names=np.asarray(candidate_result.draws.variable_names),
            regressor_labels=np.asarray(candidate_result.draws.regressor_labels),
            metadata_json=np.asarray(
                [
                    json.dumps(
                        candidate_metadata,
                        ensure_ascii=True,
                    )
                ]
            ),
        )

    summary_lines = [
        "# Phase 3 Baseline Fit Summary",
        "",
        "This summary is rendered from the machine-readable Phase 3 workflow artifacts.",
        "",
        "## Run Surface",
        f"- Phase: `phase3_baseline_bvar`",
        f"- Break date: `{break_date}`",
        f"- Lag order: `{lag_order}`",
        f"- Variable order: `{', '.join(pre_break_fit.sample.variable_names)}`",
        f"- Seed: `{seed}`",
        f"- Exchange-rate variant: `{exchange_rate_provenance['exchange_rate_variant']}`",
        f"- Exchange-rate source: `{exchange_rate_provenance['exchange_rate_source_column']}`",
        f"- Exchange-rate formula: `{exchange_rate_provenance['exchange_rate_formula']}`",
        (
            "- Positive-`ex` interpretation: "
            f"{exchange_rate_provenance['exchange_rate_positive_direction']}"
        ),
        "",
        "## Phase 2 Input Panel",
        f"- Coverage: `{phase2_panel_summary['sample_start_date']}` to `{phase2_panel_summary['sample_end_date']}`",
        f"- Rows: `{phase2_panel_summary['row_count']}`",
        "",
        "## Pre-Break Calibration",
        f"- Coverage: `{prior_calibration_payload['sample_metadata']['sample_start_date']}` to `{prior_calibration_payload['sample_metadata']['sample_end_date']}`",
        f"- Raw rows: `{prior_calibration_payload['sample_metadata']['raw_row_count']}`",
        f"- Effective rows after lags: `{prior_calibration_payload['sample_metadata']['effective_rows_after_lags']}`",
        f"- Selected overall tightness: `{pre_break_fit.calibration.selected_tightness:.6f}`",
        f"- Selected log marginal likelihood: `{pre_break_fit.calibration.selected_log_marginal_likelihood:.6f}`",
        f"- Calibration grid points evaluated: `{len(pre_break_fit.calibration.grid_points)}`",
        (
            "- Prior variance assumption provenance: "
            f"`{PHASE3_PRIOR_ASSUMPTION_REFERENCE}`"
        ),
        "",
        "## Transition-Window Candidates",
        (
            "- Candidate adequacy provenance: "
            f"`{PHASE3_ADEQUACY_REFERENCE}`"
        ),
        "",
        "| d | start | end | raw_rows | effective_rows | adequacy_status | excluded_from_ranking | feasible | failure_reason |",
        "|---|---|---|---:|---:|---|---:|---:|---|",
    ]
    for candidate_record in candidate_records:
        summary_lines.append(
            "| {transition_window} | {candidate_start_date} | {candidate_end_date} | "
            "{raw_post_break_rows} | {effective_rows_after_lags} | {adequacy_status} | "
            "{excluded_from_ranking} | {feasible} | {failure_reason} |".format(
                transition_window=candidate_record["transition_window"],
                candidate_start_date=candidate_record["candidate_start_date"] or "NA",
                candidate_end_date=candidate_record["candidate_end_date"] or "NA",
                raw_post_break_rows=candidate_record["raw_post_break_rows"],
                effective_rows_after_lags=candidate_record["effective_rows_after_lags"],
                adequacy_status=candidate_record["adequacy_status"],
                excluded_from_ranking=str(
                    candidate_record["excluded_from_ranking"]
                ).lower(),
                feasible=str(candidate_record["feasible"]).lower(),
                failure_reason=candidate_record["failure_reason"] or "",
            )
        )
    summary_lines.extend(["", "## Notes"])
    if phase3_notes:
        for note in phase3_notes:
            summary_lines.append(f"- {note}")
    else:
        summary_lines.append("- No Phase 3 notes recorded.")

    (models_dir / "baseline_fit_summary.md").write_text(
        "\n".join(summary_lines) + "\n",
        encoding="utf-8",
    )
    return phase3_notes


def _ensure_phase5_selection_artifacts(
    *,
    config: Mapping[str, Any],
    runtime_paths: RuntimePaths,
    run_id: str,
) -> tuple[list[str], list[str]]:
    """Ensure the persisted Phase 5 selection contract exists for the given run."""
    models_dir = runtime_paths.run_artifact_dirs["models"]
    data_dir = runtime_paths.run_artifact_dirs["data"]
    transformed_panel_path = data_dir / "transformed_panel.csv"
    phase2_result = None

    if not transformed_panel_path.exists():
        phase2_result = run_phase2_data_layer(
            config=config,
            artifacts_data_dir=data_dir,
            project_root=runtime_paths.project_root,
        )
        if not phase3_artifacts_complete(models_dir):
            phase3_notes = _write_phase3_artifacts(
                config=config,
                models_dir=models_dir,
                final_panel=phase2_result.final_panel,
                phase2_warnings=phase2_result.warnings,
            )
            _write_run_outputs(
                config=config,
                paths=runtime_paths,
                run_id=run_id,
                dry_run=False,
                phase_name="phase3_baseline_bvar",
                phase2_warnings=phase2_result.warnings,
                phase3_notes=phase3_notes,
            )

    if not phase3_artifacts_complete(models_dir):
        if phase2_result is None:
            phase2_result = run_phase2_data_layer(
                config=config,
                artifacts_data_dir=data_dir,
                project_root=runtime_paths.project_root,
            )
        phase3_notes = _write_phase3_artifacts(
            config=config,
            models_dir=models_dir,
            final_panel=phase2_result.final_panel,
            phase2_warnings=phase2_result.warnings,
        )
        _write_run_outputs(
            config=config,
            paths=runtime_paths,
            run_id=run_id,
            dry_run=False,
            phase_name="phase3_baseline_bvar",
            phase2_warnings=phase2_result.warnings,
            phase3_notes=phase3_notes,
        )

    if not phase5_input_artifacts_complete(
        data_dir=runtime_paths.run_artifact_dirs["data"],
        models_dir=models_dir,
        irf_dir=runtime_paths.run_artifact_dirs["irf"],
    ):
        phase2_warnings, phase3_notes = load_existing_upstream_context(runtime_paths)
        write_phase4_artifacts(
            config=config,
            paths=runtime_paths,
            run_id=run_id,
            phase2_warnings=phase2_warnings,
            phase3_notes=phase3_notes,
        )
        _write_run_outputs(
            config=config,
            paths=runtime_paths,
            run_id=run_id,
            dry_run=False,
            phase_name="phase4_identification_irfs",
            phase2_warnings=phase2_warnings,
            phase3_notes=phase3_notes,
        )

    if not phase5_artifacts_complete(models_dir):
        phase2_warnings, phase3_notes = load_existing_upstream_context(runtime_paths)
        phase5_result = write_phase5_artifacts(
            config=config,
            paths=runtime_paths,
            run_id=run_id,
            phase2_warnings=phase2_warnings,
            phase3_notes=phase3_notes,
        )
        _write_run_outputs(
            config=config,
            paths=runtime_paths,
            run_id=run_id,
            dry_run=False,
            phase_name="phase5_transition_window_selection",
            phase2_warnings=phase2_warnings,
            phase3_notes=phase3_notes,
        )
        if phase5_result.selection_status != SELECTION_STATUS_SELECTED:
            raise RuntimeError(
                "Phase 5 selection did not produce a rank-eligible selected "
                "transition window."
            )

    selection_payload = json.loads(
        (models_dir / "transition_window_selection.json").read_text(encoding="utf-8")
    )
    if selection_payload.get("selection_status") != SELECTION_STATUS_SELECTED:
        raise RuntimeError(
            "Phase 5 selection did not produce a rank-eligible selected transition window."
        )

    return load_existing_upstream_context(runtime_paths)


def ensure_phase5_selection_artifacts(
    *,
    config: Mapping[str, Any],
    runtime_paths: RuntimePaths,
    run_id: str,
) -> tuple[list[str], list[str]]:
    """Public wrapper for Phase 5 selection materialization."""
    return _ensure_phase5_selection_artifacts(
        config=config,
        runtime_paths=runtime_paths,
        run_id=run_id,
    )


def ensure_baseline_reporting_artifacts(
    *,
    config: Mapping[str, Any],
    runtime_paths: RuntimePaths,
    run_id: str,
) -> Phase10ReportingResult:
    """Materialize the baseline reporting chain through Phase 10."""
    phase2_warnings, phase3_notes = ensure_phase5_selection_artifacts(
        config=config,
        runtime_paths=runtime_paths,
        run_id=run_id,
    )

    write_phase6_artifacts(
        config=config,
        paths=runtime_paths,
        run_id=run_id,
        phase2_warnings=phase2_warnings,
        phase3_notes=phase3_notes,
    )
    _write_run_outputs(
        config=config,
        paths=runtime_paths,
        run_id=run_id,
        dry_run=False,
        phase_name="phase6_erpt_engine",
        phase2_warnings=phase2_warnings,
        phase3_notes=phase3_notes,
    )

    write_phase7_artifacts(
        config=config,
        paths=runtime_paths,
        run_id=run_id,
    )
    _write_run_outputs(
        config=config,
        paths=runtime_paths,
        run_id=run_id,
        dry_run=False,
        phase_name="phase7_persistence_estimation",
        phase2_warnings=phase2_warnings,
        phase3_notes=phase3_notes,
    )

    write_phase8_artifacts(
        config=config,
        paths=runtime_paths,
        run_id=run_id,
    )
    _write_run_outputs(
        config=config,
        paths=runtime_paths,
        run_id=run_id,
        dry_run=False,
        phase_name="phase8_robustness_suite",
        phase2_warnings=phase2_warnings,
        phase3_notes=phase3_notes,
    )

    write_phase9_artifacts(
        config=config,
        paths=runtime_paths,
        run_id=run_id,
        phase2_warnings=phase2_warnings,
        phase3_notes=phase3_notes,
    )
    _write_run_outputs(
        config=config,
        paths=runtime_paths,
        run_id=run_id,
        dry_run=False,
        phase_name="phase9_rolling_persistence_and_anchor_erpt",
        phase2_warnings=phase2_warnings,
        phase3_notes=phase3_notes,
    )

    phase10_result = write_phase10_artifacts(
        config=config,
        paths=runtime_paths,
        run_id=run_id,
    )
    _write_run_outputs(
        config=config,
        paths=runtime_paths,
        run_id=run_id,
        dry_run=False,
        phase_name="phase10_final_reporting_package",
        phase2_warnings=phase2_warnings,
        phase3_notes=phase3_notes,
    )
    return phase10_result


def main(argv: list[str] | None = None) -> int:
    """Main workflow CLI for the implemented phases."""
    args = parse_args(argv)
    selected_mode_count = sum(
        bool(mode)
        for mode in (
            args.dry_run,
            args.phase2_data_layer,
            args.phase3_baseline_bvar,
            args.phase4_identification_irfs,
            args.phase5_transition_window_selection,
            args.phase6_erpt_engine,
            args.phase7_persistence_estimation,
            args.phase8_robustness_suite,
            args.phase9_rolling_persistence_and_anchor_erpt,
            args.phase10_final_reporting_package,
        )
    )
    if selected_mode_count != 1:
        print(
            "Choose exactly one mode: --dry-run, --phase2-data-layer, "
            "--phase3-baseline-bvar, --phase4-identification-irfs, "
            "--phase5-transition-window-selection, --phase6-erpt-engine, "
            "--phase7-persistence-estimation, --phase8-robustness-suite, "
            "--phase9-rolling-persistence-and-anchor-erpt, or "
            "--phase10-final-reporting-package."
        )
        return 2

    config = load_workflow_config(args.config)

    runtime_paths = resolve_runtime_paths(config=config, run_id=args.run_id)
    runtime_paths.artifacts_root.mkdir(parents=True, exist_ok=True)
    runtime_paths.run_dir.mkdir(parents=True, exist_ok=True)
    for artifact_dir in runtime_paths.run_artifact_dirs.values():
        artifact_dir.mkdir(parents=True, exist_ok=True)

    if args.dry_run:
        _write_run_outputs(
            config=config,
            paths=runtime_paths,
            run_id=args.run_id,
            dry_run=True,
            phase_name="phase1_dry_run",
        )
        print(f"Dry-run complete. Run directory: {runtime_paths.run_dir}")
        return 0

    if args.phase2_data_layer:
        phase2_result = run_phase2_data_layer(
            config=config,
            artifacts_data_dir=runtime_paths.run_artifact_dirs["data"],
            project_root=runtime_paths.project_root,
        )
        _write_run_outputs(
            config=config,
            paths=runtime_paths,
            run_id=args.run_id,
            dry_run=False,
            phase_name="phase2_data_layer",
            phase2_warnings=phase2_result.warnings,
        )
        print(
            "Phase 2 data layer complete. "
            f"Data artifacts directory: {runtime_paths.run_artifact_dirs['data']}"
        )
        return 0

    if args.phase3_baseline_bvar:
        phase2_result = run_phase2_data_layer(
            config=config,
            artifacts_data_dir=runtime_paths.run_artifact_dirs["data"],
            project_root=runtime_paths.project_root,
        )
        phase3_notes = _write_phase3_artifacts(
            config=config,
            models_dir=runtime_paths.run_artifact_dirs["models"],
            final_panel=phase2_result.final_panel,
            phase2_warnings=phase2_result.warnings,
        )
        _write_run_outputs(
            config=config,
            paths=runtime_paths,
            run_id=args.run_id,
            dry_run=False,
            phase_name="phase3_baseline_bvar",
            phase2_warnings=phase2_result.warnings,
            phase3_notes=phase3_notes,
        )
        print(
            "Phase 3 baseline BVAR complete. "
            f"Models artifacts directory: {runtime_paths.run_artifact_dirs['models']}"
        )
        return 0

    if args.phase4_identification_irfs:
        models_dir = runtime_paths.run_artifact_dirs["models"]
        if not phase3_artifacts_complete(models_dir):
            phase2_result = run_phase2_data_layer(
                config=config,
                artifacts_data_dir=runtime_paths.run_artifact_dirs["data"],
                project_root=runtime_paths.project_root,
            )
            phase3_notes = _write_phase3_artifacts(
                config=config,
                models_dir=models_dir,
                final_panel=phase2_result.final_panel,
                phase2_warnings=phase2_result.warnings,
            )
            _write_run_outputs(
                config=config,
                paths=runtime_paths,
                run_id=args.run_id,
                dry_run=False,
                phase_name="phase3_baseline_bvar",
                phase2_warnings=phase2_result.warnings,
                phase3_notes=phase3_notes,
            )

        phase2_warnings, phase3_notes = load_existing_upstream_context(runtime_paths)
        write_phase4_artifacts(
            config=config,
            paths=runtime_paths,
            run_id=args.run_id,
            phase2_warnings=phase2_warnings,
            phase3_notes=phase3_notes,
        )
        _write_run_outputs(
            config=config,
            paths=runtime_paths,
            run_id=args.run_id,
            dry_run=False,
            phase_name="phase4_identification_irfs",
            phase2_warnings=phase2_warnings,
            phase3_notes=phase3_notes,
        )
        print(
            "Phase 4 identification/IRFs complete. "
            f"IRF artifacts directory: {runtime_paths.run_artifact_dirs['irf']}"
        )
        return 0

    if args.phase5_transition_window_selection:
        phase2_warnings, phase3_notes = _ensure_phase5_selection_artifacts(
            config=config,
            runtime_paths=runtime_paths,
            run_id=args.run_id,
        )
        _write_run_outputs(
            config=config,
            paths=runtime_paths,
            run_id=args.run_id,
            dry_run=False,
            phase_name="phase5_transition_window_selection",
            phase2_warnings=phase2_warnings,
            phase3_notes=phase3_notes,
        )
        print(
            "Phase 5 transition-window selection complete. "
            f"Models artifacts directory: {runtime_paths.run_artifact_dirs['models']}"
        )
        return 0

    if args.phase6_erpt_engine:
        phase2_warnings, phase3_notes = _ensure_phase5_selection_artifacts(
            config=config,
            runtime_paths=runtime_paths,
            run_id=args.run_id,
        )
        phase6_result = write_phase6_artifacts(
            config=config,
            paths=runtime_paths,
            run_id=args.run_id,
            phase2_warnings=phase2_warnings,
            phase3_notes=phase3_notes,
        )
        _write_run_outputs(
            config=config,
            paths=runtime_paths,
            run_id=args.run_id,
            dry_run=False,
            phase_name="phase6_erpt_engine",
            phase2_warnings=phase2_warnings,
            phase3_notes=phase3_notes,
        )
        if phase6_result.failure_reason is not None:
            raise RuntimeError(phase6_result.failure_reason)
        print(
            "Phase 6 ERPT engine complete. "
            f"ERPT artifacts directory: {runtime_paths.run_artifact_dirs['erpt']}"
        )
        return 0

    if args.phase7_persistence_estimation:
        phase2_warnings, phase3_notes = _ensure_phase5_selection_artifacts(
            config=config,
            runtime_paths=runtime_paths,
            run_id=args.run_id,
        )
        phase7_result = write_phase7_artifacts(
            config=config,
            paths=runtime_paths,
            run_id=args.run_id,
        )
        _write_run_outputs(
            config=config,
            paths=runtime_paths,
            run_id=args.run_id,
            dry_run=False,
            phase_name="phase7_persistence_estimation",
            phase2_warnings=phase2_warnings,
            phase3_notes=phase3_notes,
        )
        if phase7_result.failure_reason is not None:
            raise RuntimeError(phase7_result.failure_reason)
        print(
            "Phase 7 persistence estimation complete. "
            f"Persistence artifacts directory: {runtime_paths.run_artifact_dirs['persistence']}"
        )
        return 0

    if args.phase8_robustness_suite:
        phase2_warnings, phase3_notes = _ensure_phase5_selection_artifacts(
            config=config,
            runtime_paths=runtime_paths,
            run_id=args.run_id,
        )
        phase8_result = write_phase8_artifacts(
            config=config,
            paths=runtime_paths,
            run_id=args.run_id,
        )
        _write_run_outputs(
            config=config,
            paths=runtime_paths,
            run_id=args.run_id,
            dry_run=False,
            phase_name="phase8_robustness_suite",
            phase2_warnings=phase2_warnings,
            phase3_notes=phase3_notes,
        )
        if phase8_result.failure_reason is not None:
            raise RuntimeError(phase8_result.failure_reason)
        print(
            "Phase 8 robustness suite complete. "
            f"Reports artifacts directory: {runtime_paths.run_artifact_dirs['reports']}"
        )
        return 0

    if args.phase9_rolling_persistence_and_anchor_erpt:
        transformed_panel_path = runtime_paths.run_artifact_dirs["data"] / "transformed_panel.csv"
        if not transformed_panel_path.exists():
            phase2_result = run_phase2_data_layer(
                config=config,
                artifacts_data_dir=runtime_paths.run_artifact_dirs["data"],
                project_root=runtime_paths.project_root,
            )
            _write_run_outputs(
                config=config,
                paths=runtime_paths,
                run_id=args.run_id,
                dry_run=False,
                phase_name="phase2_data_layer",
                phase2_warnings=phase2_result.warnings,
            )
        phase2_warnings, phase3_notes = load_existing_upstream_context(runtime_paths)
        phase9_result = write_phase9_artifacts(
            config=config,
            paths=runtime_paths,
            run_id=args.run_id,
            phase2_warnings=phase2_warnings,
            phase3_notes=phase3_notes,
        )
        _write_run_outputs(
            config=config,
            paths=runtime_paths,
            run_id=args.run_id,
            dry_run=False,
            phase_name="phase9_rolling_persistence_and_anchor_erpt",
            phase2_warnings=phase2_warnings,
            phase3_notes=phase3_notes,
        )
        if phase9_result.failure_reason is not None:
            raise RuntimeError(phase9_result.failure_reason)
        print(
            "Phase 9 extension complete. "
            f"Extension artifacts directory: {runtime_paths.run_artifact_dirs['reports'] / 'phase9_extension'}"
        )
        return 0

    if args.phase10_final_reporting_package:
        if runtime_paths.run_metadata_path.exists():
            phase10_result = write_phase10_artifacts(
                config=config,
                paths=runtime_paths,
                run_id=args.run_id,
            )
            _write_run_outputs(
                config=config,
                paths=runtime_paths,
                run_id=args.run_id,
                dry_run=False,
                phase_name="phase10_final_reporting_package",
            )
        else:
            phase10_result = ensure_baseline_reporting_artifacts(
                config=config,
                runtime_paths=runtime_paths,
                run_id=args.run_id,
            )
        if phase10_result.failure_reason is not None:
            raise RuntimeError(phase10_result.failure_reason)
        print(
            "Phase 10 final reporting package complete. "
            f"Reports artifacts directory: {runtime_paths.run_artifact_dirs['reports']}"
        )
        return 0

    print(
        "Specify one mode: --dry-run, --phase2-data-layer, "
        "--phase3-baseline-bvar, --phase4-identification-irfs, "
        "--phase5-transition-window-selection, --phase6-erpt-engine, "
        "--phase7-persistence-estimation, --phase8-robustness-suite, "
        "--phase9-rolling-persistence-and-anchor-erpt, or "
        "--phase10-final-reporting-package."
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
