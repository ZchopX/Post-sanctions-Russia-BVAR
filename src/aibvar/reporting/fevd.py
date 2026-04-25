"""Posthoc FEVD materialization from persisted run artifacts."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from aibvar._config import (
    CANONICAL_EXCHANGE_RATE_PROVENANCE_KEYS,
    assert_exchange_rate_provenance_matches,
    build_exchange_rate_provenance_from_config,
    load_run_metadata_exchange_rate_provenance,
    read_exchange_rate_provenance,
)
from aibvar.reporting.intervals import summarize_draw_vector
from aibvar.structural import (
    FEVD_DOMINANCE_HORIZON,
    FEVD_DOMINANCE_THRESHOLD,
    REQUIRED_VARIABLE_ORDER,
    SHOCK_ORDER,
    compute_fevd_shares,
    evaluate_locked_fevd_dominance,
)
from aibvar.workflow.runtime_paths import RuntimePaths


POSTHOC_FEVD_PHASE_NAME = "phase11_posthoc_fevd"
POSTHOC_FEVD_STATUS_MATERIALIZED_NEW = "materialized_new"
POSTHOC_FEVD_STATUS_REUSED_EXISTING = "reused_existing"
POSTHOC_FEVD_SCHEMA_VERSION = 2
POSTHOC_FEVD_ALLOWED_PHASE10_STATUSES: tuple[str, ...] = (
    "COMPLETED",
    "COMPLETED_BASELINE_ONLY",
)
POSTHOC_FEVD_REQUIRED_FIGURE_HORIZONS: tuple[int, ...] = (3, 6, 12)
POSTHOC_FEVD_REQUIRED_ARTIFACT_KEYS: tuple[str, ...] = (
    "fevd_results",
    "fevd_summary_table",
    "fevd_draws",
    "fevd_figure_h3",
    "fevd_figure_h6",
    "fevd_figure_h12",
)
POSTHOC_FEVD_REQUIRED_SUMMARY_COLUMNS: tuple[str, ...] = (
    "regime",
    "horizon",
    "variable_name",
    "shock_name",
    "draw_count",
    "point_estimate",
    "interval_lower",
    "interval_upper",
    "mean_share",
    "median_share",
    "min_share",
    "max_share",
)


@dataclass(frozen=True)
class PosthocFevdResult:
    """Structured FEVD posthoc materialization result."""

    status: str
    artifact_paths: dict[str, str]
    run_dir: Path
    selected_transition_window: int
    horizon_count: int


def _relative_to_run_dir(*, run_dir: Path, target_path: Path) -> str:
    return target_path.resolve().relative_to(run_dir.resolve()).as_posix()


def _load_json_file(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"JSON root must be an object: {path.as_posix()}")
    return payload


def _validate_optional_echoed_exchange_rate_provenance(
    *,
    payload: Mapping[str, Any],
    expected_provenance: Mapping[str, Any],
    label: str,
) -> None:
    present_keys = [
        key for key in CANONICAL_EXCHANGE_RATE_PROVENANCE_KEYS if key in payload
    ]
    if not present_keys:
        return
    if len(present_keys) != len(CANONICAL_EXCHANGE_RATE_PROVENANCE_KEYS):
        raise ValueError(
            f"{label} must either echo all canonical FX provenance fields or none."
        )
    observed_provenance = read_exchange_rate_provenance(payload, source_label=label)
    assert_exchange_rate_provenance_matches(
        expected=expected_provenance,
        observed=observed_provenance,
        source_label=label,
    )


def _parse_metadata_json(raw_metadata: np.ndarray) -> dict[str, Any]:
    if raw_metadata.ndim == 0:
        raw_value: Any = raw_metadata.tolist()
    else:
        raw_list = raw_metadata.tolist()
        raw_value = raw_list[0] if raw_list else None
    if raw_value is None:
        return {}
    if isinstance(raw_value, bytes):
        raw_value = raw_value.decode("utf-8")
    parsed = json.loads(str(raw_value))
    if not isinstance(parsed, dict):
        raise ValueError("metadata_json must decode to a JSON object.")
    return parsed


def _load_structural_irf_payload(
    *,
    path: Path,
    label: str,
    expected_provenance: Mapping[str, Any],
) -> dict[str, Any]:
    with np.load(path, allow_pickle=False) as payload:
        accepted_irfs = np.asarray(payload["accepted_irfs"], dtype=float)
        horizons = np.asarray(payload["horizons"], dtype=int)
        variable_names = tuple(str(value) for value in payload["variable_names"].tolist())
        shock_names = tuple(str(value) for value in payload["shock_names"].tolist())
        metadata_json = _parse_metadata_json(np.asarray(payload["metadata_json"]))

    if accepted_irfs.ndim != 4:
        raise ValueError(f"{label} accepted_irfs must be a four-dimensional array.")
    if accepted_irfs.shape[0] <= 0:
        raise ValueError(f"{label} accepted_irfs must contain at least one accepted draw.")
    if horizons.ndim != 1:
        raise ValueError(f"{label} horizons must be one-dimensional.")
    if horizons.shape[0] != accepted_irfs.shape[1]:
        raise ValueError(
            f"{label} horizons length must equal the IRF horizon axis length."
        )
    expected_horizons = np.arange(accepted_irfs.shape[1], dtype=int)
    if not np.array_equal(horizons, expected_horizons):
        raise ValueError(
            f"{label} horizons must equal the persisted consecutive range "
            f"{expected_horizons.tolist()}."
        )
    if tuple(variable_names) != tuple(REQUIRED_VARIABLE_ORDER):
        raise ValueError(
            f"{label} variable_names must match the locked order "
            f"{list(REQUIRED_VARIABLE_ORDER)}."
        )
    if tuple(shock_names) != tuple(SHOCK_ORDER):
        raise ValueError(
            f"{label} shock_names must match the locked order {list(SHOCK_ORDER)}."
        )
    if accepted_irfs.shape[2] != len(REQUIRED_VARIABLE_ORDER):
        raise ValueError(f"{label} accepted_irfs variable axis is misaligned.")
    if accepted_irfs.shape[3] != len(SHOCK_ORDER):
        raise ValueError(f"{label} accepted_irfs shock axis is misaligned.")
    required_horizons = {FEVD_DOMINANCE_HORIZON, *POSTHOC_FEVD_REQUIRED_FIGURE_HORIZONS}
    missing_horizons = sorted(required_horizons.difference(set(horizons.tolist())))
    if missing_horizons:
        raise ValueError(
            f"{label} horizons are missing required FEVD horizons {missing_horizons}."
        )
    _validate_optional_echoed_exchange_rate_provenance(
        payload=metadata_json,
        expected_provenance=expected_provenance,
        label=f"{label} metadata_json",
    )
    return {
        "accepted_irfs": accepted_irfs,
        "horizons": horizons,
        "variable_names": variable_names,
        "shock_names": shock_names,
        "metadata_json": metadata_json,
    }


def _resolve_required_inputs(
    *,
    config: Mapping[str, Any],
    runtime_paths: RuntimePaths,
    run_id: str,
) -> dict[str, Any]:
    run_dir = runtime_paths.run_dir
    run_metadata_path = run_dir / "run_metadata.json"
    if run_metadata_path.exists():
        exchange_rate_provenance = load_run_metadata_exchange_rate_provenance(
            run_metadata_path
        )
    else:
        exchange_rate_provenance = build_exchange_rate_provenance_from_config(config)

    final_reporting_results_path = run_dir / "reports" / "final_reporting_results.json"
    if not final_reporting_results_path.exists():
        raise FileNotFoundError(
            "FEVD posthoc requires reports/final_reporting_results.json."
        )
    final_reporting_results = _load_json_file(final_reporting_results_path)
    phase10_status = final_reporting_results.get("phase10_status")
    if phase10_status not in POSTHOC_FEVD_ALLOWED_PHASE10_STATUSES:
        raise ValueError(
            "FEVD posthoc requires Phase 10 status COMPLETED or "
            f"COMPLETED_BASELINE_ONLY. Received {phase10_status!r}."
        )
    _validate_optional_echoed_exchange_rate_provenance(
        payload=final_reporting_results,
        expected_provenance=exchange_rate_provenance,
        label="reports/final_reporting_results.json",
    )

    selection_path = run_dir / "models" / "transition_window_selection.json"
    if not selection_path.exists():
        raise FileNotFoundError(
            "FEVD posthoc requires models/transition_window_selection.json."
        )
    selection_payload = _load_json_file(selection_path)
    _validate_optional_echoed_exchange_rate_provenance(
        payload=selection_payload,
        expected_provenance=exchange_rate_provenance,
        label="models/transition_window_selection.json",
    )
    if selection_payload.get("selection_status") != "SELECTED":
        raise ValueError("FEVD posthoc requires selection_status='SELECTED'.")
    selected_transition_window = selection_payload.get("selected_transition_window")
    if not isinstance(selected_transition_window, int):
        raise ValueError("FEVD posthoc requires integer selected_transition_window.")

    diagnostics_path = run_dir / "irf" / "irf_diagnostics.json"
    if not diagnostics_path.exists():
        raise FileNotFoundError("FEVD posthoc requires irf/irf_diagnostics.json.")
    diagnostics_payload = _load_json_file(diagnostics_path)
    _validate_optional_echoed_exchange_rate_provenance(
        payload=diagnostics_payload,
        expected_provenance=exchange_rate_provenance,
        label="irf/irf_diagnostics.json",
    )
    surfaces = diagnostics_payload.get("surfaces")
    if not isinstance(surfaces, list):
        raise ValueError("FEVD posthoc requires irf_diagnostics surfaces to be a list.")

    pre_break_surface: Mapping[str, Any] | None = None
    post_break_surface: Mapping[str, Any] | None = None
    for surface in surfaces:
        if not isinstance(surface, Mapping):
            raise ValueError("FEVD posthoc requires each diagnostics surface to be an object.")
        if surface.get("surface_id") == "pre_break":
            pre_break_surface = surface
        if (
            surface.get("surface_id") == "post_break_candidate"
            and surface.get("transition_window") == selected_transition_window
        ):
            post_break_surface = surface
    if pre_break_surface is None:
        raise ValueError("FEVD posthoc requires a pre_break diagnostics surface.")
    if post_break_surface is None:
        raise ValueError(
            "FEVD posthoc requires the selected post-break diagnostics surface."
        )
    expected_post_break_artifact = (
        f"post_break_candidate_irfs/d_{selected_transition_window}.npz"
    )
    if pre_break_surface.get("artifact_path") != "pre_break_structural_irfs.npz":
        raise ValueError(
            "FEVD posthoc requires pre_break diagnostics to reference "
            "'pre_break_structural_irfs.npz'."
        )
    if post_break_surface.get("artifact_path") != expected_post_break_artifact:
        raise ValueError(
            "FEVD posthoc requires the selected post-break diagnostics surface to "
            f"reference {expected_post_break_artifact!r}."
        )

    pre_break_irf_path = run_dir / "irf" / "pre_break_structural_irfs.npz"
    selected_post_break_irf_path = (
        run_dir / "irf" / "post_break_candidate_irfs" / f"d_{selected_transition_window}.npz"
    )
    if not pre_break_irf_path.exists():
        raise FileNotFoundError("FEVD posthoc requires irf/pre_break_structural_irfs.npz.")
    if not selected_post_break_irf_path.exists():
        raise FileNotFoundError(
            "FEVD posthoc requires the selected post-break structural IRF payload."
        )

    pre_break_irfs = _load_structural_irf_payload(
        path=pre_break_irf_path,
        label="irf/pre_break_structural_irfs.npz",
        expected_provenance=exchange_rate_provenance,
    )
    selected_post_break_irfs = _load_structural_irf_payload(
        path=selected_post_break_irf_path,
        label=f"irf/post_break_candidate_irfs/d_{selected_transition_window}.npz",
        expected_provenance=exchange_rate_provenance,
    )
    if tuple(pre_break_irfs["variable_names"]) != tuple(selected_post_break_irfs["variable_names"]):
        raise ValueError("FEVD posthoc requires matching variable_names across regimes.")
    if tuple(pre_break_irfs["shock_names"]) != tuple(selected_post_break_irfs["shock_names"]):
        raise ValueError("FEVD posthoc requires matching shock_names across regimes.")
    if not np.array_equal(pre_break_irfs["horizons"], selected_post_break_irfs["horizons"]):
        raise ValueError("FEVD posthoc requires matching horizons across regimes.")
    if int(pre_break_surface.get("fully_accepted_structural_draw_count", -1)) != int(
        pre_break_irfs["accepted_irfs"].shape[0]
    ):
        raise ValueError(
            "FEVD posthoc requires the pre_break diagnostics draw count to match the IRF payload."
        )
    if int(post_break_surface.get("fully_accepted_structural_draw_count", -1)) != int(
        selected_post_break_irfs["accepted_irfs"].shape[0]
    ):
        raise ValueError(
            "FEVD posthoc requires the selected post-break diagnostics draw count to match the IRF payload."
        )

    return {
        "run_id": run_id,
        "run_dir": run_dir,
        "exchange_rate_provenance": exchange_rate_provenance,
        "phase10_status": str(phase10_status),
        "selection_payload": selection_payload,
        "selected_transition_window": selected_transition_window,
        "diagnostics_payload": diagnostics_payload,
        "pre_break_irfs": pre_break_irfs,
        "selected_post_break_irfs": selected_post_break_irfs,
        "source_artifact_paths": {
            "final_reporting_results": "reports/final_reporting_results.json",
            "selection": "models/transition_window_selection.json",
            "irf_diagnostics": "irf/irf_diagnostics.json",
            "pre_break_irfs": "irf/pre_break_structural_irfs.npz",
            "post_break_selected_irfs": (
                f"irf/post_break_candidate_irfs/d_{selected_transition_window}.npz"
            ),
        },
    }


def _build_output_paths(run_dir: Path) -> dict[str, Path]:
    figures_dir = run_dir / "reports" / "fevd" / "figures"
    return {
        "fevd_results": run_dir / "reports" / "fevd" / "fevd_results.json",
        "fevd_summary_table": run_dir / "reports" / "fevd" / "fevd_summary_table.csv",
        "fevd_draws": run_dir / "reports" / "fevd" / "fevd_draws.npz",
        "fevd_figure_h3": figures_dir / "fevd_h3.png",
        "fevd_figure_h6": figures_dir / "fevd_h6.png",
        "fevd_figure_h12": figures_dir / "fevd_h12.png",
    }


def _build_fevd_surface(accepted_irfs: np.ndarray, horizons: np.ndarray) -> np.ndarray:
    shares_by_horizon = [
        compute_fevd_shares(accepted_irfs=accepted_irfs, horizon=int(horizon))
        for horizon in horizons.tolist()
    ]
    return np.stack(shares_by_horizon, axis=1)


def _build_summary_records(
    *,
    regime: str,
    fevd_surface: np.ndarray,
    horizons: np.ndarray,
    variable_names: tuple[str, ...],
    shock_names: tuple[str, ...],
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for horizon_index, horizon in enumerate(horizons.tolist()):
        for variable_index, variable_name in enumerate(variable_names):
            for shock_index, shock_name in enumerate(shock_names):
                share_draws = fevd_surface[:, horizon_index, variable_index, shock_index]
                summary = summarize_draw_vector(share_draws)
                records.append(
                    {
                        "regime": regime,
                        "horizon": int(horizon),
                        "variable_name": variable_name,
                        "shock_name": shock_name,
                        "draw_count": int(share_draws.shape[0]),
                        "point_estimate": summary["point_estimate"],
                        "interval_lower": summary["interval_lower"],
                        "interval_upper": summary["interval_upper"],
                        "mean_share": float(np.mean(share_draws)),
                        "median_share": float(np.median(share_draws)),
                        "min_share": float(np.min(share_draws)),
                        "max_share": float(np.max(share_draws)),
                    }
                )
    return records


def _save_figure(fig: plt.Figure, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return path


def _build_horizon_figure(
    *,
    summary_frame: pd.DataFrame,
    horizon: int,
    exchange_rate_provenance: Mapping[str, Any],
) -> plt.Figure:
    fig, axes = plt.subplots(2, 2, figsize=(12, 8), sharey=True)
    regime_order = ["pre_break", "post_break_selected"]
    regime_offsets = {"pre_break": -0.18, "post_break_selected": 0.18}
    regime_colors = {"pre_break": "#1f77b4", "post_break_selected": "#d62728"}
    x_positions = np.arange(len(SHOCK_ORDER), dtype=float)

    horizon_subset = summary_frame.loc[summary_frame["horizon"].eq(horizon)].copy()
    for axis, variable_name in zip(axes.ravel(), REQUIRED_VARIABLE_ORDER, strict=True):
        variable_subset = horizon_subset.loc[
            horizon_subset["variable_name"].eq(variable_name)
        ].copy()
        if variable_subset.empty:
            axis.set_axis_off()
            axis.text(0.5, 0.5, "No FEVD summary rows", ha="center", va="center")
            continue
        for regime in regime_order:
            regime_subset = (
                variable_subset.loc[variable_subset["regime"].eq(regime)]
                .set_index("shock_name")
                .reindex(list(SHOCK_ORDER))
            )
            point_estimates = regime_subset["point_estimate"].to_numpy(dtype=float)
            interval_lower = regime_subset["interval_lower"].to_numpy(dtype=float)
            interval_upper = regime_subset["interval_upper"].to_numpy(dtype=float)
            axis.errorbar(
                x_positions + regime_offsets[regime],
                point_estimates,
                yerr=[
                    point_estimates - interval_lower,
                    interval_upper - point_estimates,
                ],
                fmt="o",
                capsize=4,
                markersize=6,
                linewidth=1.6,
                color=regime_colors[regime],
                label=regime,
            )
        axis.set_xticks(x_positions, list(SHOCK_ORDER))
        axis.set_ylim(0.0, 1.0)
        axis.set_title(f"{variable_name} FEVD")
        axis.set_ylabel("Empirical draw interval")
        axis.grid(axis="y", alpha=0.2)
        axis.legend(fontsize=8)

    fig.suptitle(
        "Posthoc FEVD"
        f" | h={horizon}"
        f" | FX measure: {exchange_rate_provenance['exchange_rate_variant']}"
        f" via {exchange_rate_provenance['exchange_rate_source_column']}",
        fontsize=11,
    )
    return fig


def _write_outputs(
    *,
    inputs: Mapping[str, Any],
    output_paths: Mapping[str, Path],
) -> PosthocFevdResult:
    run_dir = Path(inputs["run_dir"])
    horizons = np.asarray(inputs["pre_break_irfs"]["horizons"], dtype=int)
    variable_names = tuple(inputs["pre_break_irfs"]["variable_names"])
    shock_names = tuple(inputs["pre_break_irfs"]["shock_names"])
    pre_break_fevd = _build_fevd_surface(
        inputs["pre_break_irfs"]["accepted_irfs"],
        horizons,
    )
    post_break_fevd = _build_fevd_surface(
        inputs["selected_post_break_irfs"]["accepted_irfs"],
        horizons,
    )
    summary_records = _build_summary_records(
        regime="pre_break",
        fevd_surface=pre_break_fevd,
        horizons=horizons,
        variable_names=variable_names,
        shock_names=shock_names,
    )
    summary_records.extend(
        _build_summary_records(
            regime="post_break_selected",
            fevd_surface=post_break_fevd,
            horizons=horizons,
            variable_names=variable_names,
            shock_names=shock_names,
        )
    )
    summary_frame = pd.DataFrame(summary_records)
    summary_frame.to_csv(output_paths["fevd_summary_table"], index=False)

    dominance_records: list[dict[str, Any]] = []
    for regime, accepted_irfs in (
        ("pre_break", inputs["pre_break_irfs"]["accepted_irfs"]),
        ("post_break_selected", inputs["selected_post_break_irfs"]["accepted_irfs"]),
    ):
        for record in evaluate_locked_fevd_dominance(
            accepted_irfs=accepted_irfs,
            variable_names=variable_names,
            shock_names=shock_names,
            horizon=FEVD_DOMINANCE_HORIZON,
            threshold=FEVD_DOMINANCE_THRESHOLD,
        ):
            dominance_records.append({"regime": regime, **record})

    for horizon in POSTHOC_FEVD_REQUIRED_FIGURE_HORIZONS:
        figure_key = f"fevd_figure_h{horizon}"
        _save_figure(
            _build_horizon_figure(
                summary_frame=summary_frame,
                horizon=horizon,
                exchange_rate_provenance=inputs["exchange_rate_provenance"],
            ),
            output_paths[figure_key],
        )

    metadata_json = {
        "phase": POSTHOC_FEVD_PHASE_NAME,
        "schema_version": POSTHOC_FEVD_SCHEMA_VERSION,
        "run_id": inputs["run_id"],
        "selected_transition_window": inputs["selected_transition_window"],
        "exchange_rate_provenance": dict(inputs["exchange_rate_provenance"]),
    }
    np.savez_compressed(
        output_paths["fevd_draws"],
        horizons=horizons,
        variable_names=np.asarray(variable_names),
        shock_names=np.asarray(shock_names),
        fevd_pre_break=pre_break_fevd,
        fevd_post_break_selected=post_break_fevd,
        metadata_json=np.asarray([json.dumps(metadata_json, ensure_ascii=True)]),
    )

    results_payload = {
        "phase": POSTHOC_FEVD_PHASE_NAME,
        "schema_version": POSTHOC_FEVD_SCHEMA_VERSION,
        "run_id": inputs["run_id"],
        **dict(inputs["exchange_rate_provenance"]),
        "phase10_status": inputs["phase10_status"],
        "selected_transition_window": inputs["selected_transition_window"],
        "source_artifact_paths": dict(inputs["source_artifact_paths"]),
        "regime_statuses": {
            "pre_break": "COMPUTED",
            "post_break_selected": "COMPUTED",
        },
        "horizons": horizons.tolist(),
        "variable_order": list(variable_names),
        "shock_order": list(shock_names),
        "summary_records": summary_records,
        "horizon_12_dominance_records": dominance_records,
        "idempotency": {
            "status": POSTHOC_FEVD_STATUS_MATERIALIZED_NEW,
            "reuse_reason": None,
        },
        "output_artifacts": {
            key: _relative_to_run_dir(run_dir=run_dir, target_path=path)
            for key, path in output_paths.items()
        },
    }
    output_paths["fevd_results"].write_text(
        json.dumps(results_payload, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    return PosthocFevdResult(
        status=POSTHOC_FEVD_STATUS_MATERIALIZED_NEW,
        artifact_paths={
            key: _relative_to_run_dir(run_dir=run_dir, target_path=path)
            for key, path in output_paths.items()
        },
        run_dir=run_dir,
        selected_transition_window=int(inputs["selected_transition_window"]),
        horizon_count=int(horizons.shape[0]),
    )


def _validate_existing_outputs(
    *,
    inputs: Mapping[str, Any],
    output_paths: Mapping[str, Path],
) -> PosthocFevdResult | None:
    existing_flags = {key: path.exists() for key, path in output_paths.items()}
    if not any(existing_flags.values()):
        return None
    if not all(existing_flags.values()):
        missing_keys = [key for key, exists in existing_flags.items() if not exists]
        raise ValueError(
            "FEVD posthoc artifacts are partially present; missing "
            f"{missing_keys}."
        )
    try:
        results_payload = _load_json_file(output_paths["fevd_results"])
        if results_payload.get("phase") != POSTHOC_FEVD_PHASE_NAME:
            return None
        if int(results_payload.get("schema_version", -1)) != POSTHOC_FEVD_SCHEMA_VERSION:
            return None
        if results_payload.get("run_id") != inputs["run_id"]:
            return None
        if int(results_payload.get("selected_transition_window", -1)) != int(
            inputs["selected_transition_window"]
        ):
            return None
        if list(results_payload.get("horizons", [])) != inputs["pre_break_irfs"]["horizons"].tolist():
            return None
        if tuple(results_payload.get("variable_order", [])) != tuple(REQUIRED_VARIABLE_ORDER):
            return None
        if tuple(results_payload.get("shock_order", [])) != tuple(SHOCK_ORDER):
            return None
        if results_payload.get("source_artifact_paths") != dict(inputs["source_artifact_paths"]):
            return None
        _validate_optional_echoed_exchange_rate_provenance(
            payload=results_payload,
            expected_provenance=inputs["exchange_rate_provenance"],
            label="reports/fevd/fevd_results.json",
        )

        summary_frame = pd.read_csv(output_paths["fevd_summary_table"])
        if tuple(summary_frame.columns.tolist()) != POSTHOC_FEVD_REQUIRED_SUMMARY_COLUMNS:
            return None
        expected_row_count = (
            2
            * len(inputs["pre_break_irfs"]["horizons"])
            * len(REQUIRED_VARIABLE_ORDER)
            * len(SHOCK_ORDER)
        )
        if len(summary_frame.index) != expected_row_count:
            return None

        with np.load(output_paths["fevd_draws"], allow_pickle=False) as payload:
            horizons = np.asarray(payload["horizons"], dtype=int)
            variable_names = tuple(str(value) for value in payload["variable_names"].tolist())
            shock_names = tuple(str(value) for value in payload["shock_names"].tolist())
            fevd_pre_break = np.asarray(payload["fevd_pre_break"], dtype=float)
            fevd_post_break_selected = np.asarray(
                payload["fevd_post_break_selected"], dtype=float
            )
            metadata_json = _parse_metadata_json(np.asarray(payload["metadata_json"]))
        if int(metadata_json.get("schema_version", -1)) != POSTHOC_FEVD_SCHEMA_VERSION:
            return None
        if not np.array_equal(horizons, inputs["pre_break_irfs"]["horizons"]):
            return None
        if variable_names != tuple(REQUIRED_VARIABLE_ORDER):
            return None
        if shock_names != tuple(SHOCK_ORDER):
            return None
        expected_shape = (
            inputs["pre_break_irfs"]["accepted_irfs"].shape[0],
            len(horizons),
            len(REQUIRED_VARIABLE_ORDER),
            len(SHOCK_ORDER),
        )
        if fevd_pre_break.shape != expected_shape:
            return None
        expected_post_break_shape = (
            inputs["selected_post_break_irfs"]["accepted_irfs"].shape[0],
            len(horizons),
            len(REQUIRED_VARIABLE_ORDER),
            len(SHOCK_ORDER),
        )
        if fevd_post_break_selected.shape != expected_post_break_shape:
            return None
        _validate_optional_echoed_exchange_rate_provenance(
            payload=metadata_json.get("exchange_rate_provenance", {}),
            expected_provenance=inputs["exchange_rate_provenance"],
            label="reports/fevd/fevd_draws.npz metadata_json exchange_rate_provenance",
        )
    except Exception:
        return None

    return PosthocFevdResult(
        status=POSTHOC_FEVD_STATUS_REUSED_EXISTING,
        artifact_paths={
            key: _relative_to_run_dir(run_dir=inputs["run_dir"], target_path=path)
            for key, path in output_paths.items()
        },
        run_dir=Path(inputs["run_dir"]),
        selected_transition_window=int(inputs["selected_transition_window"]),
        horizon_count=int(horizons.shape[0]),
    )


def materialize_posthoc_fevd(
    *,
    config: Mapping[str, Any],
    runtime_paths: RuntimePaths,
    run_id: str,
) -> PosthocFevdResult:
    """Build or reuse posthoc FEVD artifacts from persisted run outputs."""
    inputs = _resolve_required_inputs(
        config=config,
        runtime_paths=runtime_paths,
        run_id=run_id,
    )
    output_paths = _build_output_paths(runtime_paths.run_dir)
    existing_result = _validate_existing_outputs(
        inputs=inputs,
        output_paths=output_paths,
    )
    if existing_result is not None:
        return existing_result
    for path in output_paths.values():
        path.parent.mkdir(parents=True, exist_ok=True)
    return _write_outputs(inputs=inputs, output_paths=output_paths)
