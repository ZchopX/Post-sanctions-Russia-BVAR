"""Stan robustness branch helpers for Phase 8.4."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Mapping

import numpy as np
import pandas as pd

from aibvar._config import parse_month_end, read_required
from aibvar.robustness.contracts import (
    STAN_EXECUTION_STAGE_ARTIFACT_MATERIALIZATION,
    STAN_EXECUTION_STAGE_COMPILE,
    STAN_EXECUTION_STAGE_DIAGNOSTICS,
    STAN_EXECUTION_STAGE_INPUT_VALIDATION,
    STAN_EXECUTION_STAGE_SAMPLE,
)
from aibvar.robustness.core import Phase8BranchComputationResult
from aibvar.robustness.results import (
    build_phase8_failed_branch_result,
    build_phase8_failed_required_inputs_branch_result,
    build_phase8_failed_runtime_backend_branch_result,
    build_phase8_passed_branch_result,
    build_phase8_skipped_disabled_branch_result,
)


STAN_BVAR_ROBUSTNESS_BRANCH_ID = "stan_bvar_robustness"
STAN_BVAR_ROBUSTNESS_REFERENCE = (
    ".agent/references/Locked_Open_Decisions_Addendum_2026-03-08.md"
)
STAN_RHAT_THRESHOLD = 1.01
STAN_ESS_THRESHOLD = 400.0
STAN_BFMI_THRESHOLD = 0.3
STAN_MAX_TREEDPETH_SATURATED_DRAWS_THRESHOLD = 0
STAN_PROBE_ITER_WARMUP = 250
STAN_PROBE_ITER_SAMPLING = 250
STAN_PROBE_CHAINS = 4
STAN_PROBE_MAX_TREEDEPTH = 10
STAN_PROBE_ADAPT_DELTA = 0.9
EXPECTED_PANEL_COLUMNS: tuple[str, ...] = ("date", "pi", "i", "y", "ex")
STAN_PROBE_MODEL_CODE = """
data {
  int<lower=1> N;
  array[N] real y;
}
parameters {
  real mu;
  real<lower=0> sigma;
}
model {
  mu ~ normal(0, 5);
  sigma ~ normal(0, 2);
  y ~ normal(mu, sigma);
}
"""


class StanRequiredInputsError(ValueError):
    """Input-validation failure that should map to FAILED_REQUIRED_INPUTS."""


class StanBackendExecutionError(RuntimeError):
    """Backend execution failure that carries the structured failure_context.

    Raised by ``_run_stan_backend_probe`` so the outer handler can record the
    correct ``execution_stage`` (compile / sample) instead of always defaulting
    to compile.  ``failure_context`` mirrors the values on ``StanBackendResult``.
    """

    def __init__(self, message: str, *, failure_context: str) -> None:
        super().__init__(message)
        self.failure_context = failure_context


# Maps StanBackendResult.failure_context to the execution_stage vocabulary.
# fit_parsing maps to "sample": ArviZ parsing is post-sampling but pre-diagnostics
# and there is no dedicated fit_parsing stage in the allowed values.
_FAILURE_CONTEXT_TO_EXECUTION_STAGE: dict[str, str] = {
    "compile": STAN_EXECUTION_STAGE_COMPILE,
    "sample": STAN_EXECUTION_STAGE_SAMPLE,
    "fit_parsing": STAN_EXECUTION_STAGE_SAMPLE,
}


@dataclass(frozen=True)
class StanBackendConfig:
    """Runtime configuration passed to one Stan compile/sample execution."""

    chains: int
    iter_warmup: int
    iter_sampling: int
    seed: int
    adapt_delta: float
    max_treedepth: int


@dataclass(frozen=True)
class StanBackendResult:
    """Normalized result from the Stan compile/sample execution seam.

    ``success`` is True when compile, sample, and fit parsing all completed.
    ``backend_metadata`` is always populated with execution identity fields and
    includes: ``backend``, ``cmdstan_version``, ``cmdstan_path``,
    ``stan_program_path``, ``execution_root``, ``output_dir``, ``chains``,
    ``iter_warmup``, ``iter_sampling``, ``adapt_delta``, ``max_treedepth``.
    ``inference_data`` holds the ArviZ InferenceData object on success and is
    None on failure.
    ``failure_message`` and ``failure_context`` are None on success and describe
    the failure otherwise.
    ``failure_context`` allowed values: ``"compile"``, ``"sample"``,
    ``"fit_parsing"``.
    """

    success: bool
    backend_metadata: dict[str, Any]
    inference_data: Any | None
    failure_message: str | None
    failure_context: str | None


def run_stan_backend(
    *,
    stan_program_path: Path,
    stan_data: Mapping[str, Any],
    runner_config: StanBackendConfig,
    execution_root: Path | None = None,
) -> StanBackendResult:
    """Compile and sample one Stan program; normalize all backend failures.

    Caller-supplied ``execution_root`` means backend outputs are retained
    there.  ``None`` means a temporary directory is created and cleaned up
    after fit parsing.  All compile, sample, and fit-parsing exceptions are
    captured and returned as failure results rather than re-raised.

    Later stages must not call ``CmdStanModel`` or ``.sample`` directly.
    """
    from cmdstanpy import CmdStanModel  # type: ignore[import-untyped]
    from cmdstanpy import cmdstan_path as _cmdstan_path  # type: ignore[import-untyped]
    from cmdstanpy import cmdstan_version as _cmdstan_version  # type: ignore[import-untyped]

    retain_outputs = execution_root is not None
    temp_dir: TemporaryDirectory[str] | None = None
    if retain_outputs:
        resolved_root: Path = execution_root  # type: ignore[assignment]
        resolved_root.mkdir(parents=True, exist_ok=True)
    else:
        temp_dir = TemporaryDirectory()
        resolved_root = Path(temp_dir.name)

    output_dir = resolved_root / "outputs"
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        version_tuple = _cmdstan_version()
        version_str: str | None = (
            None if version_tuple is None else ".".join(str(p) for p in version_tuple)
        )
    except Exception:
        version_str = None
    try:
        path_str = str(_cmdstan_path())
    except Exception:
        path_str = "unknown"

    backend_metadata: dict[str, Any] = {
        "backend": "cmdstanpy",
        "cmdstan_version": version_str,
        "cmdstan_path": path_str,
        "stan_program_path": str(stan_program_path),
        "execution_root": str(resolved_root),
        "output_dir": str(output_dir),
        "chains": runner_config.chains,
        "iter_warmup": runner_config.iter_warmup,
        "iter_sampling": runner_config.iter_sampling,
        "seed": runner_config.seed,
        "adapt_delta": runner_config.adapt_delta,
        "max_treedepth": runner_config.max_treedepth,
    }

    def _fail(msg: str, context: str) -> StanBackendResult:
        if temp_dir is not None:
            temp_dir.cleanup()
        return StanBackendResult(
            success=False,
            backend_metadata=backend_metadata,
            inference_data=None,
            failure_message=msg,
            failure_context=context,
        )

    try:
        model = CmdStanModel(stan_file=str(stan_program_path))
    except Exception as exc:
        return _fail(str(exc), "compile")

    try:
        fit = model.sample(
            data=dict(stan_data),
            chains=runner_config.chains,
            parallel_chains=runner_config.chains,
            iter_warmup=runner_config.iter_warmup,
            iter_sampling=runner_config.iter_sampling,
            seed=runner_config.seed,
            show_progress=False,
            refresh=0,
            max_treedepth=runner_config.max_treedepth,
            adapt_delta=runner_config.adapt_delta,
            output_dir=str(output_dir),
        )
    except Exception as exc:
        return _fail(str(exc), "sample")

    try:
        import arviz as az  # type: ignore[import-untyped]

        inference_data = az.from_cmdstanpy(posterior=fit)
    except Exception as exc:
        return _fail(str(exc), "fit_parsing")

    if temp_dir is not None:
        temp_dir.cleanup()

    return StanBackendResult(
        success=True,
        backend_metadata=backend_metadata,
        inference_data=inference_data,
        failure_message=None,
        failure_context=None,
    )


def _flatten_dataset_values(dataset: Any) -> np.ndarray:
    values = np.asarray(dataset.to_array(), dtype=float)
    if values.size == 0:
        raise ValueError("Stan diagnostics dataset cannot be empty.")
    return values.reshape(-1)


def evaluate_stan_diagnostics_thresholds(
    *,
    rhat_max: float,
    ess_bulk_min: float,
    ess_tail_min: float,
    divergences: int,
    bfmi_min: float,
    max_treedepth_saturated_draw_count: int,
    total_post_warmup_draws: int,
) -> dict[str, Any]:
    """Evaluate the locked Stan diagnostics thresholds for one executed branch."""
    if total_post_warmup_draws <= 0:
        raise ValueError("total_post_warmup_draws must be >= 1.")
    if divergences < 0:
        raise ValueError("divergences must be >= 0.")
    if max_treedepth_saturated_draw_count < 0:
        raise ValueError("max_treedepth_saturated_draw_count must be >= 0.")

    threshold_checks = [
        {
            "check_id": "rhat_max",
            "description": "Rhat < 1.01",
            "comparator": "<",
            "threshold": STAN_RHAT_THRESHOLD,
            "observed": float(rhat_max),
            "passed": bool(rhat_max < STAN_RHAT_THRESHOLD),
        },
        {
            "check_id": "ess_bulk_min",
            "description": "bulk ESS >= 400",
            "comparator": ">=",
            "threshold": STAN_ESS_THRESHOLD,
            "observed": float(ess_bulk_min),
            "passed": bool(ess_bulk_min >= STAN_ESS_THRESHOLD),
        },
        {
            "check_id": "ess_tail_min",
            "description": "tail ESS >= 400",
            "comparator": ">=",
            "threshold": STAN_ESS_THRESHOLD,
            "observed": float(ess_tail_min),
            "passed": bool(ess_tail_min >= STAN_ESS_THRESHOLD),
        },
        {
            "check_id": "divergences",
            "description": "divergences = 0",
            "comparator": "==",
            "threshold": 0,
            "observed": int(divergences),
            "passed": bool(divergences == 0),
        },
        {
            "check_id": "bfmi_min",
            "description": "BFMI > 0.3",
            "comparator": ">",
            "threshold": STAN_BFMI_THRESHOLD,
            "observed": float(bfmi_min),
            "passed": bool(bfmi_min > STAN_BFMI_THRESHOLD),
        },
        {
            "check_id": "max_treedepth_saturated_draw_count",
            "description": "no material max-treedepth saturation",
            "comparator": "==",
            "threshold": STAN_MAX_TREEDPETH_SATURATED_DRAWS_THRESHOLD,
            "observed": int(max_treedepth_saturated_draw_count),
            "passed": bool(
                max_treedepth_saturated_draw_count
                == STAN_MAX_TREEDPETH_SATURATED_DRAWS_THRESHOLD
            ),
        },
    ]
    failed_checks = [
        str(check["check_id"]) for check in threshold_checks if not bool(check["passed"])
    ]
    return {
        "passed": len(failed_checks) == 0,
        "failed_checks": failed_checks,
        "threshold_checks": threshold_checks,
        "total_post_warmup_draws": int(total_post_warmup_draws),
        "max_treedepth_saturated_draw_share": float(
            max_treedepth_saturated_draw_count / total_post_warmup_draws
        ),
        "treedepth_interpretation": (
            "Current-execution interpretation of the locked phrase "
            "'no material max-treedepth saturation' is zero saturated "
            "post-warmup draws."
        ),
    }


def _validate_phase8_panel(final_panel: pd.DataFrame) -> pd.DataFrame:
    missing_columns = [
        column_name for column_name in EXPECTED_PANEL_COLUMNS if column_name not in final_panel
    ]
    if missing_columns:
        raise StanRequiredInputsError(
            f"final_panel missing required columns: {missing_columns}"
        )
    panel = final_panel.loc[:, list(EXPECTED_PANEL_COLUMNS)].copy()
    if not pd.api.types.is_datetime64_any_dtype(panel["date"]):
        raise StanRequiredInputsError("final_panel column 'date' must be datetime64-like.")
    panel = panel.sort_values("date", kind="stable").reset_index(drop=True)
    if panel.empty:
        raise StanRequiredInputsError("final_panel must contain at least one row.")
    return panel


def _write_probe_model(path: Path) -> None:
    path.write_text(STAN_PROBE_MODEL_CODE.strip() + "\n", encoding="utf-8")


def _run_stan_backend_probe(
    *,
    final_panel: pd.DataFrame,
    config: Mapping[str, Any],
    work_dir: Path,
) -> dict[str, Any]:
    import arviz as az  # type: ignore[import-untyped]

    panel = _validate_phase8_panel(final_panel)
    break_date = parse_month_end(
        value=str(read_required(config, "model.break_date")),
        config_key="model.break_date",
    )
    pre_break_panel = panel.loc[panel["date"] < break_date].reset_index(drop=True)
    if pre_break_panel.shape[0] < 10:
        raise StanRequiredInputsError(
            "INSUFFICIENT_PRE_BREAK_INFLATION_ROWS: Stan diagnostics require at least "
            "10 pre-break observations."
        )

    inflation_values = pre_break_panel["pi"].to_numpy(dtype=float)
    if not np.isfinite(inflation_values).all():
        raise StanRequiredInputsError(
            "Stan diagnostics require finite pre-break inflation observations."
        )
    centered_inflation = inflation_values - float(np.mean(inflation_values))
    inflation_scale = float(np.std(centered_inflation, ddof=0))
    scaled_inflation = (
        centered_inflation
        if inflation_scale <= 0.0
        else centered_inflation / inflation_scale
    )

    work_dir.mkdir(parents=True, exist_ok=True)
    stan_file = work_dir / "stan_bvar_robustness_probe.stan"
    _write_probe_model(stan_file)

    runner_config = StanBackendConfig(
        chains=STAN_PROBE_CHAINS,
        iter_warmup=STAN_PROBE_ITER_WARMUP,
        iter_sampling=STAN_PROBE_ITER_SAMPLING,
        seed=int(read_required(config, "random.seed")),
        adapt_delta=STAN_PROBE_ADAPT_DELTA,
        max_treedepth=STAN_PROBE_MAX_TREEDEPTH,
    )
    stan_data = {"N": int(scaled_inflation.shape[0]), "y": scaled_inflation.tolist()}

    runner_result = run_stan_backend(
        stan_program_path=stan_file,
        stan_data=stan_data,
        runner_config=runner_config,
        execution_root=work_dir,
    )

    if not runner_result.success:
        raise StanBackendExecutionError(
            runner_result.failure_message or "Stan backend execution failed",
            failure_context=runner_result.failure_context or "compile",
        )

    inference_data = runner_result.inference_data
    rhat_max = float(np.max(_flatten_dataset_values(az.rhat(inference_data, method="rank"))))
    ess_bulk_min = float(
        np.min(_flatten_dataset_values(az.ess(inference_data, method="bulk")))
    )
    ess_tail_min = float(
        np.min(_flatten_dataset_values(az.ess(inference_data, method="tail")))
    )
    bfmi_by_chain = np.asarray(az.bfmi(inference_data), dtype=float).reshape(-1)
    if bfmi_by_chain.size == 0:
        raise ValueError("Stan diagnostics BFMI output is empty.")
    bfmi_min = float(np.min(bfmi_by_chain))
    sample_stats = inference_data.sample_stats
    divergences = int(np.asarray(sample_stats["diverging"], dtype=int).sum())
    tree_depth = np.asarray(sample_stats["tree_depth"], dtype=int)
    total_post_warmup_draws = int(tree_depth.size)
    max_treedepth_saturated_draw_count = int(
        np.count_nonzero(tree_depth >= STAN_PROBE_MAX_TREEDEPTH)
    )

    diagnostics_summary = evaluate_stan_diagnostics_thresholds(
        rhat_max=rhat_max,
        ess_bulk_min=ess_bulk_min,
        ess_tail_min=ess_tail_min,
        divergences=divergences,
        bfmi_min=bfmi_min,
        max_treedepth_saturated_draw_count=max_treedepth_saturated_draw_count,
        total_post_warmup_draws=total_post_warmup_draws,
    )
    raw_metrics = {
        **runner_result.backend_metadata,
        "pre_break_observation_count": int(pre_break_panel.shape[0]),
        "sample_start_date": pre_break_panel["date"].min().date().isoformat(),
        "sample_end_date": pre_break_panel["date"].max().date().isoformat(),
        "probe_model": "normal_location_scale",
        "probe_scale_mode": (
            "center_only" if inflation_scale <= 0.0 else "center_and_scale"
        ),
        "probe_scale_value": inflation_scale,
        "rhat_max": rhat_max,
        "ess_bulk_min": ess_bulk_min,
        "ess_tail_min": ess_tail_min,
        "divergences": divergences,
        "bfmi_by_chain": [float(value) for value in bfmi_by_chain.tolist()],
        "bfmi_min": bfmi_min,
        "max_treedepth_saturated_draw_count": max_treedepth_saturated_draw_count,
        "total_post_warmup_draws": total_post_warmup_draws,
        "max_treedepth_saturated_draw_share": diagnostics_summary[
            "max_treedepth_saturated_draw_share"
        ],
    }
    return {
        "raw_metrics": raw_metrics,
        "diagnostics_summary": diagnostics_summary,
    }


def run_stan_bvar_robustness_branch(
    *,
    final_panel: pd.DataFrame,
    config: Mapping[str, Any],
    selected_transition_window: int,
    work_dir: Path | None = None,
) -> Phase8BranchComputationResult:
    """Run the Phase 8.4 Stan BVAR robustness branch."""
    if selected_transition_window < 0:
        raise ValueError("selected_transition_window must be >= 0.")
    enabled = bool(read_required(config, "robustness.stan.enabled"))
    if not enabled:
        branch_result = build_phase8_skipped_disabled_branch_result(
            branch_id=STAN_BVAR_ROBUSTNESS_BRANCH_ID,
            selected_transition_window=selected_transition_window,
            diagnostic_summary={"toggle": "robustness.stan.enabled"},
        )
        return Phase8BranchComputationResult(
            branch_result=branch_result,
            detail_payload={
                "branch_id": STAN_BVAR_ROBUSTNESS_BRANCH_ID,
                "selected_transition_window": selected_transition_window,
                "branch_result": branch_result,
                "execution_stage": STAN_EXECUTION_STAGE_INPUT_VALIDATION,
                "reference": {
                    "path": STAN_BVAR_ROBUSTNESS_REFERENCE,
                    "section": "8) Stan Prior Specification and Diagnostics Thresholds",
                },
                "diagnostics_summary": {"toggle": "robustness.stan.enabled"},
                "raw_metrics": None,
            },
        )

    execution_dir: Path | None = work_dir
    temporary_directory: TemporaryDirectory[str] | None = None
    if execution_dir is None:
        temporary_directory = TemporaryDirectory()
        execution_dir = Path(temporary_directory.name)

    try:
        backend_result = _run_stan_backend_probe(
            final_panel=final_panel,
            config=config,
            work_dir=execution_dir,
        )
    except StanRequiredInputsError as exc:
        branch_result = build_phase8_failed_required_inputs_branch_result(
            branch_id=STAN_BVAR_ROBUSTNESS_BRANCH_ID,
            failure_reason=str(exc),
            selected_transition_window=selected_transition_window,
            diagnostic_summary={"backend": "cmdstanpy"},
        )
        detail_payload = {
            "branch_id": STAN_BVAR_ROBUSTNESS_BRANCH_ID,
            "selected_transition_window": selected_transition_window,
            "branch_result": branch_result,
            "execution_stage": STAN_EXECUTION_STAGE_INPUT_VALIDATION,
            "reference": {
                "path": STAN_BVAR_ROBUSTNESS_REFERENCE,
                "section": "8) Stan Prior Specification and Diagnostics Thresholds",
            },
            "diagnostics_summary": {"backend": "cmdstanpy"},
            "raw_metrics": None,
        }
        if temporary_directory is not None:
            temporary_directory.cleanup()
        return Phase8BranchComputationResult(
            branch_result=branch_result,
            detail_payload=detail_payload,
        )
    except StanBackendExecutionError as exc:
        branch_result = build_phase8_failed_runtime_backend_branch_result(
            branch_id=STAN_BVAR_ROBUSTNESS_BRANCH_ID,
            failure_reason=f"STAN_BACKEND_EXECUTION_FAILURE: {exc}",
            selected_transition_window=selected_transition_window,
            diagnostic_summary={"backend": "cmdstanpy"},
        )
        detail_payload = {
            "branch_id": STAN_BVAR_ROBUSTNESS_BRANCH_ID,
            "selected_transition_window": selected_transition_window,
            "branch_result": branch_result,
            "execution_stage": _FAILURE_CONTEXT_TO_EXECUTION_STAGE.get(
                exc.failure_context, STAN_EXECUTION_STAGE_COMPILE
            ),
            "reference": {
                "path": STAN_BVAR_ROBUSTNESS_REFERENCE,
                "section": "8) Stan Prior Specification and Diagnostics Thresholds",
            },
            "diagnostics_summary": {"backend": "cmdstanpy"},
            "raw_metrics": None,
        }
        if temporary_directory is not None:
            temporary_directory.cleanup()
        return Phase8BranchComputationResult(
            branch_result=branch_result,
            detail_payload=detail_payload,
        )
    except Exception as exc:
        branch_result = build_phase8_failed_runtime_backend_branch_result(
            branch_id=STAN_BVAR_ROBUSTNESS_BRANCH_ID,
            failure_reason=f"STAN_BACKEND_EXECUTION_FAILURE: {exc}",
            selected_transition_window=selected_transition_window,
            diagnostic_summary={"backend": "cmdstanpy"},
        )
        detail_payload = {
            "branch_id": STAN_BVAR_ROBUSTNESS_BRANCH_ID,
            "selected_transition_window": selected_transition_window,
            "branch_result": branch_result,
            "execution_stage": STAN_EXECUTION_STAGE_COMPILE,
            "reference": {
                "path": STAN_BVAR_ROBUSTNESS_REFERENCE,
                "section": "8) Stan Prior Specification and Diagnostics Thresholds",
            },
            "diagnostics_summary": {"backend": "cmdstanpy"},
            "raw_metrics": None,
        }
        if temporary_directory is not None:
            temporary_directory.cleanup()
        return Phase8BranchComputationResult(
            branch_result=branch_result,
            detail_payload=detail_payload,
        )

    diagnostics_summary = dict(backend_result["diagnostics_summary"])
    raw_metrics = dict(backend_result["raw_metrics"])
    branch_diagnostic_summary = {
        "backend": "cmdstanpy",
        "passed": bool(diagnostics_summary["passed"]),
        "failed_checks": list(diagnostics_summary["failed_checks"]),
        "pre_break_observation_count": int(raw_metrics["pre_break_observation_count"]),
    }
    if diagnostics_summary["passed"]:
        branch_result = build_phase8_passed_branch_result(
            branch_id=STAN_BVAR_ROBUSTNESS_BRANCH_ID,
            selected_transition_window=selected_transition_window,
            diagnostic_summary=branch_diagnostic_summary,
        )
    else:
        branch_result = build_phase8_failed_branch_result(
            branch_id=STAN_BVAR_ROBUSTNESS_BRANCH_ID,
            failure_reason=(
                "STAN_DIAGNOSTICS_THRESHOLDS_NOT_MET: "
                + ", ".join(str(value) for value in diagnostics_summary["failed_checks"])
            ),
            selected_transition_window=selected_transition_window,
            diagnostic_summary=branch_diagnostic_summary,
        )

    detail_payload = {
        "branch_id": STAN_BVAR_ROBUSTNESS_BRANCH_ID,
        "selected_transition_window": selected_transition_window,
        "branch_result": branch_result,
        "execution_stage": (
            STAN_EXECUTION_STAGE_ARTIFACT_MATERIALIZATION
            if diagnostics_summary["passed"]
            else STAN_EXECUTION_STAGE_DIAGNOSTICS
        ),
        "reference": {
            "path": STAN_BVAR_ROBUSTNESS_REFERENCE,
            "section": "8) Stan Prior Specification and Diagnostics Thresholds",
        },
        "diagnostics_summary": diagnostics_summary,
        "raw_metrics": raw_metrics,
    }
    if temporary_directory is not None:
        detail_payload["temporary_execution_dir"] = str(execution_dir)
        temporary_directory.cleanup()
    return Phase8BranchComputationResult(
        branch_result=branch_result,
        detail_payload=json.loads(json.dumps(detail_payload, ensure_ascii=True)),
    )
