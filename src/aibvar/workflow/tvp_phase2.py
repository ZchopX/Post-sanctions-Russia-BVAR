"""TVP Phase 2 reduced-form estimation workflow helpers."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd
import yaml

from aibvar._config import read_required
from aibvar.workflow.runtime_paths import RuntimePaths, resolve_runtime_paths
from aibvar.workflow.tvp_phase1 import (
    TVP_PHASE1_DEFAULT_BACKEND,
    TVP_PHASE1_STATUS_PASSED,
    write_tvp_phase1_artifacts,
)


TVP_PHASE2_PHASE_NAME = "tvp_phase2_estimation"
TVP_PHASE2_STATUS_COMPLETED = "COMPLETED"
TVP_PHASE2_STATUS_FAILED_REQUIRED_INPUTS = "FAILED_REQUIRED_INPUTS"
TVP_PHASE2_STATUS_FAILED_RUNTIME_BACKEND = "FAILED_RUNTIME_BACKEND"
TVP_PHASE2_STATUS_FAILED_OUTPUT_CONTRACT = "FAILED_OUTPUT_CONTRACT"
TVP_PHASE2_STATUS_FAILED_CONVERGENCE_GATE = "FAILED_CONVERGENCE_GATE"
TVP_PHASE2_REQUIRED_PANEL_COLUMNS: list[str] = ["date", "pi", "i", "y", "ex"]
TVP_PHASE2_VARIABLE_ORDER: tuple[str, ...] = ("pi", "i", "y", "ex")
TVP_PHASE2_A_LOWER_LABELS: tuple[str, ...] = (
    "a_21",
    "a_31",
    "a_32",
    "a_41",
    "a_42",
    "a_43",
)
TVP_PHASE2_BVARSV_TAU = 40
TVP_PHASE2_BVARSV_NF = 1
TVP_PHASE2_BVARSV_PDRIFT = False
TVP_PHASE2_BVARSV_SAVE_PARAMETERS = True
TVP_PHASE2_BVARSV_PRIOR_CHOICES: dict[str, Any] = {
    "tau": TVP_PHASE2_BVARSV_TAU,
    "nf": TVP_PHASE2_BVARSV_NF,
    "pdrift": TVP_PHASE2_BVARSV_PDRIFT,
    "save_parameters": TVP_PHASE2_BVARSV_SAVE_PARAMETERS,
    "k_B": 4.0,
    "k_A": 4.0,
    "k_sig": 1.0,
    "k_Q": 0.01,
    "k_S": 0.1,
    "k_W": 0.01,
    "pQ": "package_default_tau",
    "pW": "package_default_M_plus_1",
    "pS": "package_default_sequence",
    "source": "explicit_bvarsv_runner_arguments",
}
TVP_PHASE2_MONITORED_PARAMETER_SURFACE = "final_time_all_state_coordinates"
# Real-panel pilots on artifacts/runs/phase8-gate/data/transformed_panel.csv showed that
# 4 chains x (500 warmup + 250 kept draws) completes quickly enough for a gate run, while a
# heavier 1000/500 pass still leaves convergence unresolved. Keep the run defaults manageable
# and preserve a strict machine-readable gate instead of relaxing thresholds to force success.
TVP_PHASE2_CONVERGENCE_THRESHOLD_RHAT = 1.2
TVP_PHASE2_CONVERGENCE_THRESHOLD_ESS = 50


@dataclass(frozen=True)
class TVPPhase2Result:
    """Materialized Phase 2 result for runner-level failure handling."""

    estimation_status: str
    failure_reason: str | None
    artifact_paths: dict[str, Path]


@dataclass(frozen=True)
class TVPPhase2InputSurface:
    """Persisted transformed-panel surface consumed by TVP Phase 2."""

    transformed_panel: pd.DataFrame
    sample_start: str
    sample_end: str
    effective_state_dates: tuple[str, ...]
    regressor_labels: tuple[str, ...]
    input_observation_count: int
    effective_time_points: int


@dataclass(frozen=True)
class TVPPhase2BackendSurface:
    """Validated backend output surface ready for authoritative artifact writing."""

    backend_summary: dict[str, Any]
    beta_draws: np.ndarray
    a_lower_draws: np.ndarray
    log_vol_draws: np.ndarray
    dates: tuple[str, ...]
    chain_ids: np.ndarray
    draw_indices_within_chain: np.ndarray


def _load_json_file(path: Path) -> dict[str, Any]:
    parsed = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return parsed


def _relative_path(path: Path, run_dir: Path) -> str:
    try:
        return path.relative_to(run_dir).as_posix()
    except ValueError:
        return str(path)


def _build_regressor_labels(lag_order: int) -> tuple[str, ...]:
    labels = ["const"]
    for lag in range(1, lag_order + 1):
        for variable_name in TVP_PHASE2_VARIABLE_ORDER:
            labels.append(f"{variable_name}_lag{lag}")
    return tuple(labels)


def _build_state_dimensions(lag_order: int) -> dict[str, int]:
    beta_state_count = (1 + len(TVP_PHASE2_VARIABLE_ORDER) * lag_order) * len(
        TVP_PHASE2_VARIABLE_ORDER
    )
    a_lower_state_count = len(TVP_PHASE2_A_LOWER_LABELS)
    log_vol_state_count = len(TVP_PHASE2_VARIABLE_ORDER)
    return {
        "beta": beta_state_count,
        "a_lower": a_lower_state_count,
        "log_vol": log_vol_state_count,
        "total_per_t": beta_state_count + a_lower_state_count + log_vol_state_count,
    }


def _default_convergence_payload() -> dict[str, Any]:
    return {
        "rhat_max": None,
        "ess_min": None,
        "passed": False,
        "failed_checks": [],
        "threshold_rhat": TVP_PHASE2_CONVERGENCE_THRESHOLD_RHAT,
        "threshold_ess": TVP_PHASE2_CONVERGENCE_THRESHOLD_ESS,
        "monitored_parameter_surface": TVP_PHASE2_MONITORED_PARAMETER_SURFACE,
    }


def _read_phase2_settings(config: Mapping[str, Any]) -> dict[str, Any]:
    backend = str(read_required(config, "tvp.backend"))
    if backend != TVP_PHASE1_DEFAULT_BACKEND:
        raise ValueError(
            "TVP Phase 2 currently supports only the locked backend "
            f"{TVP_PHASE1_DEFAULT_BACKEND!r}."
        )
    rscript_cmd = str(read_required(config, "tvp.rscript_cmd"))
    if not rscript_cmd.strip():
        raise ValueError("Config key 'tvp.rscript_cmd' must be a non-empty string.")

    lag_order = int(read_required(config, "tvp.lag_order"))
    if lag_order != 2:
        raise ValueError(
            "TVP Phase 2 locks tvp.lag_order == 2 for the first implementation pass."
        )

    base_seed = int(read_required(config, "tvp.mcmc.seed"))
    chains = int(read_required(config, "tvp.mcmc.chains"))
    iter_warmup = int(read_required(config, "tvp.mcmc.iter_warmup"))
    iter_sampling = int(read_required(config, "tvp.mcmc.iter_sampling"))
    thin = int(read_required(config, "tvp.mcmc.thin"))
    if chains < 2:
        raise ValueError("Config key 'tvp.mcmc.chains' must be >= 2.")
    if iter_warmup < 1:
        raise ValueError("Config key 'tvp.mcmc.iter_warmup' must be >= 1.")
    if iter_sampling < 1:
        raise ValueError("Config key 'tvp.mcmc.iter_sampling' must be >= 1.")
    if thin < 1:
        raise ValueError("Config key 'tvp.mcmc.thin' must be >= 1.")
    if iter_sampling % thin != 0:
        raise ValueError(
            "Config keys 'tvp.mcmc.iter_sampling' and 'tvp.mcmc.thin' must satisfy "
            "iter_sampling % thin == 0."
        )

    return {
        "backend": backend,
        "rscript_cmd": rscript_cmd,
        "lag_order": lag_order,
        "base_seed": base_seed,
        "chains": chains,
        "iter_warmup": iter_warmup,
        "iter_sampling": iter_sampling,
        "thin": thin,
        "kept_draws_per_chain": iter_sampling // thin,
    }


def _load_transformed_panel(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(
            "TVP Phase 2 requires persisted data/transformed_panel.csv for the selected run id."
        )
    panel = pd.read_csv(path, parse_dates=["date"])
    if list(panel.columns) != TVP_PHASE2_REQUIRED_PANEL_COLUMNS:
        raise ValueError(
            "TVP Phase 2 requires transformed_panel.csv columns "
            f"{TVP_PHASE2_REQUIRED_PANEL_COLUMNS}."
        )
    if panel.empty:
        raise ValueError("TVP Phase 2 requires transformed_panel.csv to be non-empty.")
    if panel["date"].isna().any():
        raise ValueError("TVP Phase 2 requires non-missing dates in transformed_panel.csv.")
    if not panel["date"].is_monotonic_increasing:
        raise ValueError("TVP Phase 2 requires transformed_panel.csv dates to be sorted.")
    for variable_name in TVP_PHASE2_VARIABLE_ORDER:
        if panel[variable_name].isna().any():
            raise ValueError(
                "TVP Phase 2 requires complete-case transformed panel values in "
                f"column {variable_name!r}."
            )
    return panel


def _build_input_surface(
    transformed_panel: pd.DataFrame, *, lag_order: int
) -> TVPPhase2InputSurface:
    effective_start_index = TVP_PHASE2_BVARSV_TAU + lag_order
    if transformed_panel.shape[0] <= effective_start_index:
        raise ValueError(
            "TVP Phase 2 requires more rows than tvp tau + lag_order in "
            "transformed_panel.csv."
        )

    effective_dates = tuple(
        pd.Timestamp(value).date().isoformat()
        for value in transformed_panel["date"].iloc[effective_start_index:].tolist()
    )
    return TVPPhase2InputSurface(
        transformed_panel=transformed_panel,
        sample_start=pd.Timestamp(transformed_panel["date"].min()).date().isoformat(),
        sample_end=pd.Timestamp(transformed_panel["date"].max()).date().isoformat(),
        effective_state_dates=effective_dates,
        regressor_labels=_build_regressor_labels(lag_order),
        input_observation_count=int(transformed_panel.shape[0]),
        effective_time_points=len(effective_dates),
    )


def _build_chain_seeds(base_seed: int, chains: int) -> tuple[int, ...]:
    return tuple(base_seed + chain_offset for chain_offset in range(chains))


def _materialize_phase2_summary(
    *,
    config: Mapping[str, Any],
    paths: RuntimePaths,
    run_id: str,
    summary_payload: dict[str, Any],
    phase1_status: str | None,
) -> Path:
    summary_path = paths.tvp_models_dir / "tvp_state_summary.json"
    summary_payload["artifact_paths"]["tvp_state_summary_json"] = _relative_path(
        summary_path, paths.run_dir
    )
    summary_path.write_text(
        json.dumps(summary_payload, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )

    run_metadata_payload = {
        "run_id": run_id,
        "dry_run": False,
        "phase": TVP_PHASE2_PHASE_NAME,
        "created_at_utc": datetime.now(tz=timezone.utc).isoformat(),
        "project_root": str(paths.project_root),
        "artifacts_root": str(paths.artifacts_root),
        "run_dir": str(paths.run_dir),
        "artifact_subdirectories": ["tvp_models", "tvp_persistence"],
        "tvp_enabled": bool(read_required(config, "tvp.enabled")),
        "tvp_backend": str(read_required(config, "tvp.backend")),
        "tvp_lag_order": int(read_required(config, "tvp.lag_order")),
        "tvp_phase1_status": phase1_status,
        "tvp_phase2_status": summary_payload["estimation_status"],
        "tvp_phase2_failure_reason": summary_payload["failure_reason"],
        "tvp_chain_seeds": summary_payload["chain_seeds"],
        "tvp_n_input_observations": summary_payload["n_input_observations"],
        "tvp_n_effective_time_points": summary_payload["n_effective_time_points"],
    }
    paths.run_metadata_path.write_text(
        json.dumps(run_metadata_payload, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    paths.config_snapshot_path.write_text(
        yaml.safe_dump(dict(config), sort_keys=False),
        encoding="utf-8",
    )
    return summary_path


def _validate_backend_summary(
    backend_summary: Mapping[str, Any],
) -> tuple[str | None, dict[str, Any], dict[str, Any]]:
    backend_version = backend_summary.get("backend_version")
    if backend_version is not None and not isinstance(backend_version, str):
        raise ValueError("backend_summary.json field 'backend_version' must be a string or null.")

    prior_choices = backend_summary.get("prior_choices")
    if not isinstance(prior_choices, Mapping):
        raise ValueError("backend_summary.json field 'prior_choices' must be an object.")

    convergence_diagnostics = backend_summary.get("convergence_diagnostics")
    if not isinstance(convergence_diagnostics, Mapping):
        raise ValueError(
            "backend_summary.json field 'convergence_diagnostics' must be an object."
        )

    required_convergence_fields = (
        "rhat_max",
        "ess_min",
        "passed",
        "failed_checks",
        "threshold_rhat",
        "threshold_ess",
        "monitored_parameter_surface",
    )
    missing_fields = [
        field_name
        for field_name in required_convergence_fields
        if field_name not in convergence_diagnostics
    ]
    if missing_fields:
        raise ValueError(
            "backend_summary.json convergence_diagnostics missing required fields: "
            f"{missing_fields}"
        )
    if not isinstance(convergence_diagnostics["passed"], bool):
        raise ValueError(
            "backend_summary.json convergence_diagnostics.passed must be a boolean."
        )
    if not isinstance(convergence_diagnostics["failed_checks"], list):
        raise ValueError(
            "backend_summary.json convergence_diagnostics.failed_checks must be a list."
        )
    return (
        None if backend_version is None else str(backend_version),
        dict(prior_choices),
        {
            "rhat_max": convergence_diagnostics["rhat_max"],
            "ess_min": convergence_diagnostics["ess_min"],
            "passed": bool(convergence_diagnostics["passed"]),
            "failed_checks": [
                str(value) for value in convergence_diagnostics["failed_checks"]
            ],
            "threshold_rhat": convergence_diagnostics["threshold_rhat"],
            "threshold_ess": convergence_diagnostics["threshold_ess"],
            "monitored_parameter_surface": str(
                convergence_diagnostics["monitored_parameter_surface"]
            ),
        },
    )


def _validate_backend_surface(
    *,
    backend_dir: Path,
    input_surface: TVPPhase2InputSurface,
    phase2_settings: Mapping[str, Any],
) -> TVPPhase2BackendSurface:
    backend_summary_path = backend_dir / "backend_summary.json"
    beta_draws_path = backend_dir / "beta_draws.csv.gz"
    a_lower_draws_path = backend_dir / "a_lower_draws.csv.gz"
    log_vol_draws_path = backend_dir / "log_vol_draws.csv.gz"
    required_paths = [
        backend_summary_path,
        beta_draws_path,
        a_lower_draws_path,
        log_vol_draws_path,
    ]
    missing_paths = [path for path in required_paths if not path.exists()]
    if missing_paths:
        raise ValueError(
            "TVP Phase 2 backend output is missing required files: "
            f"{[str(path) for path in missing_paths]}"
        )

    backend_summary = _load_json_file(backend_summary_path)
    _validate_backend_summary(backend_summary)

    shared_columns = ["chain_id", "draw_index_within_chain", "time_index", "date"]
    beta_value_columns = [
        f"{regressor_label}__{variable_name}"
        for regressor_label in input_surface.regressor_labels
        for variable_name in TVP_PHASE2_VARIABLE_ORDER
    ]
    a_lower_value_columns = list(TVP_PHASE2_A_LOWER_LABELS)
    log_vol_value_columns = [
        f"log_vol_{variable_name}" for variable_name in TVP_PHASE2_VARIABLE_ORDER
    ]

    beta_frame = pd.read_csv(beta_draws_path, compression="gzip", parse_dates=["date"])
    a_lower_frame = pd.read_csv(
        a_lower_draws_path, compression="gzip", parse_dates=["date"]
    )
    log_vol_frame = pd.read_csv(
        log_vol_draws_path, compression="gzip", parse_dates=["date"]
    )

    if list(beta_frame.columns) != shared_columns + beta_value_columns:
        raise ValueError("beta_draws.csv.gz columns do not match the locked contract.")
    if list(a_lower_frame.columns) != shared_columns + a_lower_value_columns:
        raise ValueError("a_lower_draws.csv.gz columns do not match the locked contract.")
    if list(log_vol_frame.columns) != shared_columns + log_vol_value_columns:
        raise ValueError("log_vol_draws.csv.gz columns do not match the locked contract.")

    beta_frame = beta_frame.sort_values(shared_columns, kind="stable").reset_index(drop=True)
    a_lower_frame = a_lower_frame.sort_values(shared_columns, kind="stable").reset_index(drop=True)
    log_vol_frame = log_vol_frame.sort_values(shared_columns, kind="stable").reset_index(drop=True)

    if not beta_frame.loc[:, shared_columns].equals(a_lower_frame.loc[:, shared_columns]):
        raise ValueError("beta_draws.csv.gz and a_lower_draws.csv.gz do not align exactly.")
    if not beta_frame.loc[:, shared_columns].equals(log_vol_frame.loc[:, shared_columns]):
        raise ValueError("beta_draws.csv.gz and log_vol_draws.csv.gz do not align exactly.")
    if beta_frame.duplicated(subset=shared_columns).any():
        raise ValueError("TVP backend draw tables must not contain duplicate shared keys.")

    expected_rows = (
        int(phase2_settings["chains"])
        * int(phase2_settings["kept_draws_per_chain"])
        * int(input_surface.effective_time_points)
    )
    if int(beta_frame.shape[0]) != expected_rows:
        raise ValueError(
            "TVP backend draw tables do not match the expected row count for chains, "
            "draws, and effective time points."
        )

    expected_chain_ids = list(range(1, int(phase2_settings["chains"]) + 1))
    chain_ids = sorted(int(value) for value in beta_frame["chain_id"].unique().tolist())
    if chain_ids != expected_chain_ids:
        raise ValueError("TVP backend draw tables contain unexpected chain_id values.")

    expected_draw_indices = list(
        range(1, int(phase2_settings["kept_draws_per_chain"]) + 1)
    )
    for chain_id in expected_chain_ids:
        observed_draw_indices = sorted(
            int(value)
            for value in beta_frame.loc[
                beta_frame["chain_id"] == chain_id, "draw_index_within_chain"
            ]
            .unique()
            .tolist()
        )
        if observed_draw_indices != expected_draw_indices:
            raise ValueError(
                "TVP backend draw tables contain unexpected draw_index_within_chain values."
            )

    expected_time_indices = list(range(1, int(input_surface.effective_time_points) + 1))
    observed_time_indices = sorted(
        int(value) for value in beta_frame["time_index"].unique().tolist()
    )
    if observed_time_indices != expected_time_indices:
        raise ValueError("TVP backend draw tables contain unexpected time_index values.")

    date_lookup = (
        beta_frame.loc[:, ["time_index", "date"]]
        .drop_duplicates()
        .sort_values("time_index", kind="stable")
        .reset_index(drop=True)
    )
    if int(date_lookup.shape[0]) != int(input_surface.effective_time_points):
        raise ValueError("TVP backend draw tables do not define one date per time_index.")
    expected_dates = list(input_surface.effective_state_dates)
    observed_dates = [
        pd.Timestamp(value).date().isoformat() for value in date_lookup["date"].tolist()
    ]
    if observed_dates != expected_dates:
        raise ValueError("TVP backend draw table dates do not match effective_state_dates.")

    draw_pairs = (
        beta_frame.loc[:, ["chain_id", "draw_index_within_chain"]]
        .drop_duplicates()
        .reset_index(drop=True)
    )
    total_draw_count = int(draw_pairs.shape[0])

    beta_values = beta_frame.loc[:, beta_value_columns].to_numpy(dtype=float).reshape(
        total_draw_count,
        int(input_surface.effective_time_points),
        len(beta_value_columns),
    )
    beta_draws = beta_values.reshape(
        total_draw_count,
        int(input_surface.effective_time_points),
        len(input_surface.regressor_labels),
        len(TVP_PHASE2_VARIABLE_ORDER),
    )
    a_lower_draws = a_lower_frame.loc[:, a_lower_value_columns].to_numpy(dtype=float).reshape(
        total_draw_count,
        int(input_surface.effective_time_points),
        len(TVP_PHASE2_A_LOWER_LABELS),
    )
    log_vol_draws = log_vol_frame.loc[:, log_vol_value_columns].to_numpy(dtype=float).reshape(
        total_draw_count,
        int(input_surface.effective_time_points),
        len(TVP_PHASE2_VARIABLE_ORDER),
    )

    return TVPPhase2BackendSurface(
        backend_summary=backend_summary,
        beta_draws=beta_draws,
        a_lower_draws=a_lower_draws,
        log_vol_draws=log_vol_draws,
        dates=tuple(expected_dates),
        chain_ids=draw_pairs["chain_id"].to_numpy(dtype=int),
        draw_indices_within_chain=draw_pairs["draw_index_within_chain"].to_numpy(dtype=int),
    )


def _write_authoritative_npz_artifacts(
    *,
    paths: RuntimePaths,
    run_id: str,
    lag_order: int,
    input_surface: TVPPhase2InputSurface,
    backend_surface: TVPPhase2BackendSurface,
) -> None:
    state_draws_path = paths.tvp_models_dir / "tvp_state_draws.npz"
    volatility_draws_path = paths.tvp_models_dir / "tvp_volatility_draws.npz"
    state_metadata = {
        "phase": TVP_PHASE2_PHASE_NAME,
        "run_id": run_id,
        "lag_order": lag_order,
        "layout": {
            "beta_draws": ["draw", "time", "regressor", "variable"],
            "a_lower_draws": ["draw", "time", "a_lower_state"],
            "dates": ["time"],
            "chain_ids": ["draw"],
            "draw_indices_within_chain": ["draw"],
        },
        "variable_order": list(TVP_PHASE2_VARIABLE_ORDER),
        "regressor_labels": list(input_surface.regressor_labels),
        "a_lower_labels": list(TVP_PHASE2_A_LOWER_LABELS),
    }
    volatility_metadata = {
        "phase": TVP_PHASE2_PHASE_NAME,
        "run_id": run_id,
        "lag_order": lag_order,
        "layout": {
            "log_vol_draws": ["draw", "time", "variable"],
            "dates": ["time"],
            "chain_ids": ["draw"],
            "draw_indices_within_chain": ["draw"],
        },
        "variable_order": list(TVP_PHASE2_VARIABLE_ORDER),
    }

    np.savez_compressed(
        state_draws_path,
        beta_draws=backend_surface.beta_draws,
        a_lower_draws=backend_surface.a_lower_draws,
        dates=np.asarray(backend_surface.dates, dtype=str),
        variable_names=np.asarray(TVP_PHASE2_VARIABLE_ORDER, dtype=str),
        regressor_labels=np.asarray(input_surface.regressor_labels, dtype=str),
        a_lower_labels=np.asarray(TVP_PHASE2_A_LOWER_LABELS, dtype=str),
        chain_ids=backend_surface.chain_ids,
        draw_indices_within_chain=backend_surface.draw_indices_within_chain,
        metadata_json=np.asarray(
            [json.dumps(state_metadata, ensure_ascii=True)],
            dtype=str,
        ),
    )
    np.savez_compressed(
        volatility_draws_path,
        log_vol_draws=backend_surface.log_vol_draws,
        dates=np.asarray(backend_surface.dates, dtype=str),
        variable_names=np.asarray(TVP_PHASE2_VARIABLE_ORDER, dtype=str),
        chain_ids=backend_surface.chain_ids,
        draw_indices_within_chain=backend_surface.draw_indices_within_chain,
        metadata_json=np.asarray(
            [json.dumps(volatility_metadata, ensure_ascii=True)],
            dtype=str,
        ),
    )


def write_tvp_phase2_artifacts(
    *,
    config: Mapping[str, Any],
    paths: RuntimePaths,
    run_id: str,
) -> TVPPhase2Result:
    """Materialize Phase 2 TVP state artifacts from the persisted transformed panel."""
    phase2_settings = _read_phase2_settings(config)
    chain_seeds = _build_chain_seeds(
        base_seed=int(phase2_settings["base_seed"]),
        chains=int(phase2_settings["chains"]),
    )

    paths.run_dir.mkdir(parents=True, exist_ok=True)
    paths.tvp_models_dir.mkdir(parents=True, exist_ok=True)
    paths.tvp_persistence_dir.mkdir(parents=True, exist_ok=True)
    backend_dir = paths.tvp_models_dir / "backend"
    backend_dir.mkdir(parents=True, exist_ok=True)

    transformed_panel_path = paths.run_dir / "data" / "transformed_panel.csv"
    phase2_input_panel_path = backend_dir / "phase2_input_panel.csv"
    phase2_input_metadata_path = backend_dir / "phase2_input_metadata.json"
    backend_summary_path = backend_dir / "backend_summary.json"
    beta_draws_path = backend_dir / "beta_draws.csv.gz"
    a_lower_draws_path = backend_dir / "a_lower_draws.csv.gz"
    log_vol_draws_path = backend_dir / "log_vol_draws.csv.gz"
    state_summary_path = paths.tvp_models_dir / "tvp_state_summary.json"
    state_draws_npz_path = paths.tvp_models_dir / "tvp_state_draws.npz"
    volatility_draws_npz_path = paths.tvp_models_dir / "tvp_volatility_draws.npz"

    artifact_paths = {
        "tvp_state_draws_npz": _relative_path(state_draws_npz_path, paths.run_dir),
        "tvp_volatility_draws_npz": _relative_path(
            volatility_draws_npz_path, paths.run_dir
        ),
        "backend_directory": _relative_path(backend_dir, paths.run_dir),
        "phase2_input_panel_csv": _relative_path(phase2_input_panel_path, paths.run_dir),
        "phase2_input_metadata_json": _relative_path(
            phase2_input_metadata_path, paths.run_dir
        ),
        "backend_summary_json": _relative_path(backend_summary_path, paths.run_dir),
        "beta_draws_csv_gz": _relative_path(beta_draws_path, paths.run_dir),
        "a_lower_draws_csv_gz": _relative_path(a_lower_draws_path, paths.run_dir),
        "log_vol_draws_csv_gz": _relative_path(log_vol_draws_path, paths.run_dir),
    }
    summary_payload: dict[str, Any] = {
        "phase": TVP_PHASE2_PHASE_NAME,
        "run_id": run_id,
        "estimation_status": TVP_PHASE2_STATUS_FAILED_REQUIRED_INPUTS,
        "failure_reason": None,
        "backend": str(phase2_settings["backend"]),
        "backend_version": None,
        "input_artifacts": {
            "transformed_panel_csv": _relative_path(transformed_panel_path, paths.run_dir),
        },
        "variable_order": list(TVP_PHASE2_VARIABLE_ORDER),
        "regressor_labels": [],
        "lag_order": int(phase2_settings["lag_order"]),
        "sample_start": None,
        "sample_end": None,
        "effective_state_start": None,
        "effective_state_end": None,
        "n_input_observations": None,
        "n_effective_time_points": None,
        "state_dimensions": _build_state_dimensions(int(phase2_settings["lag_order"])),
        "mcmc_settings": {
            "chains": int(phase2_settings["chains"]),
            "iter_warmup": int(phase2_settings["iter_warmup"]),
            "iter_sampling": int(phase2_settings["iter_sampling"]),
            "thin": int(phase2_settings["thin"]),
            "seed": int(phase2_settings["base_seed"]),
            "backend": str(phase2_settings["backend"]),
            "backend_version": None,
        },
        "chain_seeds": list(chain_seeds),
        "prior_choices": {},
        "convergence_diagnostics": _default_convergence_payload(),
        "artifact_paths": artifact_paths,
    }

    phase1_result = write_tvp_phase1_artifacts(config=config, paths=paths, run_id=run_id)
    summary_payload["input_artifacts"]["tvp_backend_check_json"] = _relative_path(
        phase1_result.artifact_paths["tvp_backend_check_json"], paths.run_dir
    )
    if phase1_result.status != TVP_PHASE1_STATUS_PASSED:
        summary_payload["estimation_status"] = TVP_PHASE2_STATUS_FAILED_RUNTIME_BACKEND
        summary_payload["failure_reason"] = (
            "TVP Phase 1 backend gate failed before TVP estimation could start: "
            f"{phase1_result.failure_reason}"
        )
        _materialize_phase2_summary(
            config=config,
            paths=paths,
            run_id=run_id,
            summary_payload=summary_payload,
            phase1_status=phase1_result.status,
        )
        return TVPPhase2Result(
            estimation_status=str(summary_payload["estimation_status"]),
            failure_reason=summary_payload["failure_reason"],
            artifact_paths={
                "tvp_state_summary_json": state_summary_path,
                "tvp_state_draws_npz": state_draws_npz_path,
                "tvp_volatility_draws_npz": volatility_draws_npz_path,
            },
        )

    try:
        input_surface = _build_input_surface(
            _load_transformed_panel(transformed_panel_path),
            lag_order=int(phase2_settings["lag_order"]),
        )
    except (FileNotFoundError, ValueError) as exc:
        summary_payload["estimation_status"] = TVP_PHASE2_STATUS_FAILED_REQUIRED_INPUTS
        summary_payload["failure_reason"] = str(exc)
        _materialize_phase2_summary(
            config=config,
            paths=paths,
            run_id=run_id,
            summary_payload=summary_payload,
            phase1_status=phase1_result.status,
        )
        return TVPPhase2Result(
            estimation_status=str(summary_payload["estimation_status"]),
            failure_reason=summary_payload["failure_reason"],
            artifact_paths={
                "tvp_state_summary_json": state_summary_path,
                "tvp_state_draws_npz": state_draws_npz_path,
                "tvp_volatility_draws_npz": volatility_draws_npz_path,
            },
        )

    summary_payload["regressor_labels"] = list(input_surface.regressor_labels)
    summary_payload["sample_start"] = input_surface.sample_start
    summary_payload["sample_end"] = input_surface.sample_end
    summary_payload["effective_state_start"] = input_surface.effective_state_dates[0]
    summary_payload["effective_state_end"] = input_surface.effective_state_dates[-1]
    summary_payload["n_input_observations"] = int(input_surface.input_observation_count)
    summary_payload["n_effective_time_points"] = int(input_surface.effective_time_points)

    input_surface.transformed_panel.to_csv(phase2_input_panel_path, index=False)
    phase2_input_metadata_payload = {
        "phase": TVP_PHASE2_PHASE_NAME,
        "run_id": run_id,
        "backend": str(phase2_settings["backend"]),
        "input_panel_path": str(phase2_input_panel_path.resolve()),
        "lag_order": int(phase2_settings["lag_order"]),
        "tau": TVP_PHASE2_BVARSV_TAU,
        "variable_order": list(TVP_PHASE2_VARIABLE_ORDER),
        "regressor_labels": list(input_surface.regressor_labels),
        "a_lower_labels": list(TVP_PHASE2_A_LOWER_LABELS),
        "sample_start": input_surface.sample_start,
        "sample_end": input_surface.sample_end,
        "effective_state_dates": list(input_surface.effective_state_dates),
        "state_dimensions": _build_state_dimensions(int(phase2_settings["lag_order"])),
        "mcmc_settings": {
            "chains": int(phase2_settings["chains"]),
            "iter_warmup": int(phase2_settings["iter_warmup"]),
            "iter_sampling": int(phase2_settings["iter_sampling"]),
            "thin": int(phase2_settings["thin"]),
            "seed": int(phase2_settings["base_seed"]),
        },
        "chain_seeds": list(chain_seeds),
        "convergence_thresholds": {
            "rhat": TVP_PHASE2_CONVERGENCE_THRESHOLD_RHAT,
            "ess": TVP_PHASE2_CONVERGENCE_THRESHOLD_ESS,
            "monitored_parameter_surface": TVP_PHASE2_MONITORED_PARAMETER_SURFACE,
        },
        "prior_choices": TVP_PHASE2_BVARSV_PRIOR_CHOICES,
        "output_files": {
            "backend_summary_json": str(backend_summary_path.resolve()),
            "beta_draws_csv_gz": str(beta_draws_path.resolve()),
            "a_lower_draws_csv_gz": str(a_lower_draws_path.resolve()),
            "log_vol_draws_csv_gz": str(log_vol_draws_path.resolve()),
        },
    }
    phase2_input_metadata_path.write_text(
        json.dumps(phase2_input_metadata_payload, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    summary_payload["input_artifacts"]["phase2_input_panel_csv"] = _relative_path(
        phase2_input_panel_path, paths.run_dir
    )
    summary_payload["input_artifacts"]["phase2_input_metadata_json"] = _relative_path(
        phase2_input_metadata_path, paths.run_dir
    )

    backend_command = [
        str(phase2_settings["rscript_cmd"]),
        str((paths.project_root / "Scripts" / "tvp_bvarsv_runner.R").resolve()),
        str(phase2_input_metadata_path.resolve()),
    ]
    try:
        backend_process = subprocess.run(
            backend_command,
            text=True,
            capture_output=True,
            check=False,
        )
    except FileNotFoundError as exc:
        summary_payload["estimation_status"] = TVP_PHASE2_STATUS_FAILED_RUNTIME_BACKEND
        summary_payload["failure_reason"] = (
            "TVP Phase 2 could not launch the locked Rscript backend: "
            f"{exc}"
        )
        _materialize_phase2_summary(
            config=config,
            paths=paths,
            run_id=run_id,
            summary_payload=summary_payload,
            phase1_status=phase1_result.status,
        )
        return TVPPhase2Result(
            estimation_status=str(summary_payload["estimation_status"]),
            failure_reason=summary_payload["failure_reason"],
            artifact_paths={
                "tvp_state_summary_json": state_summary_path,
                "tvp_state_draws_npz": state_draws_npz_path,
                "tvp_volatility_draws_npz": volatility_draws_npz_path,
            },
        )

    if backend_summary_path.exists():
        try:
            backend_summary_for_status = _load_json_file(backend_summary_path)
            (
                backend_version,
                prior_choices,
                convergence_diagnostics,
            ) = _validate_backend_summary(backend_summary_for_status)
            summary_payload["backend_version"] = backend_version
            summary_payload["mcmc_settings"]["backend_version"] = backend_version
            summary_payload["prior_choices"] = prior_choices
            summary_payload["convergence_diagnostics"] = convergence_diagnostics
        except ValueError:
            pass

    if backend_process.returncode != 0:
        stderr_text = (backend_process.stderr or "").strip()
        stdout_text = (backend_process.stdout or "").strip()
        runtime_detail = stderr_text or stdout_text or "No stderr/stdout captured."
        summary_payload["estimation_status"] = TVP_PHASE2_STATUS_FAILED_RUNTIME_BACKEND
        summary_payload["failure_reason"] = (
            "TVP Phase 2 backend execution failed. "
            f"Command: {' '.join(backend_command)}. Details: {runtime_detail}"
        )
        _materialize_phase2_summary(
            config=config,
            paths=paths,
            run_id=run_id,
            summary_payload=summary_payload,
            phase1_status=phase1_result.status,
        )
        return TVPPhase2Result(
            estimation_status=str(summary_payload["estimation_status"]),
            failure_reason=summary_payload["failure_reason"],
            artifact_paths={
                "tvp_state_summary_json": state_summary_path,
                "tvp_state_draws_npz": state_draws_npz_path,
                "tvp_volatility_draws_npz": volatility_draws_npz_path,
            },
        )

    try:
        backend_surface = _validate_backend_surface(
            backend_dir=backend_dir,
            input_surface=input_surface,
            phase2_settings=phase2_settings,
        )
        backend_version, prior_choices, convergence_diagnostics = _validate_backend_summary(
            backend_surface.backend_summary
        )
        _write_authoritative_npz_artifacts(
            paths=paths,
            run_id=run_id,
            lag_order=int(phase2_settings["lag_order"]),
            input_surface=input_surface,
            backend_surface=backend_surface,
        )
        summary_payload["backend_version"] = backend_version
        summary_payload["mcmc_settings"]["backend_version"] = backend_version
        summary_payload["prior_choices"] = prior_choices
        summary_payload["convergence_diagnostics"] = convergence_diagnostics
        if convergence_diagnostics["passed"]:
            summary_payload["estimation_status"] = TVP_PHASE2_STATUS_COMPLETED
            summary_payload["failure_reason"] = None
        else:
            summary_payload["estimation_status"] = TVP_PHASE2_STATUS_FAILED_CONVERGENCE_GATE
            summary_payload["failure_reason"] = (
                "TVP Phase 2 convergence gate failed: "
                f"failed_checks={convergence_diagnostics['failed_checks']}, "
                f"rhat_max={convergence_diagnostics['rhat_max']}, "
                f"ess_min={convergence_diagnostics['ess_min']}."
            )
    except ValueError as exc:
        summary_payload["estimation_status"] = TVP_PHASE2_STATUS_FAILED_OUTPUT_CONTRACT
        summary_payload["failure_reason"] = (
            "TVP Phase 2 backend output contract validation failed: "
            f"{exc}"
        )

    _materialize_phase2_summary(
        config=config,
        paths=paths,
        run_id=run_id,
        summary_payload=summary_payload,
        phase1_status=phase1_result.status,
    )
    return TVPPhase2Result(
        estimation_status=str(summary_payload["estimation_status"]),
        failure_reason=summary_payload["failure_reason"],
        artifact_paths={
            "tvp_state_summary_json": state_summary_path,
            "tvp_state_draws_npz": state_draws_npz_path,
            "tvp_volatility_draws_npz": volatility_draws_npz_path,
        },
    )


def run_tvp_phase2_estimation(*, config_path: Path, run_id: str) -> TVPPhase2Result:
    """Load config, resolve runtime paths, and materialize the Phase 2 TVP artifacts."""
    resolved_config_path = Path(config_path).resolve()
    if not resolved_config_path.exists():
        raise FileNotFoundError(f"Config file not found: {resolved_config_path}")

    config = yaml.safe_load(resolved_config_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError("Config root must be a YAML mapping.")

    runtime_paths = resolve_runtime_paths(config=config, run_id=run_id)
    runtime_paths.artifacts_root.mkdir(parents=True, exist_ok=True)
    runtime_paths.run_dir.mkdir(parents=True, exist_ok=True)
    runtime_paths.tvp_models_dir.mkdir(parents=True, exist_ok=True)
    runtime_paths.tvp_persistence_dir.mkdir(parents=True, exist_ok=True)
    return write_tvp_phase2_artifacts(
        config=config,
        paths=runtime_paths,
        run_id=run_id,
    )
