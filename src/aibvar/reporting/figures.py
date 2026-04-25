"""Phase 10 deterministic static figure writers."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from aibvar.metrics.erpt import METRIC_TYPE_CUMULATIVE_ERPT, METRIC_TYPE_MERPT
from aibvar.metrics.persistence import METRIC_TYPE_SUM_AR_COEFFICIENTS
from aibvar.reporting.intervals import summarize_draw_path
from aibvar.structural import REQUIRED_VARIABLE_ORDER, SHOCK_ORDER


def _fx_measure_caption(exchange_rate_provenance: Mapping[str, Any]) -> str:
    return (
        "FX measure: "
        f"{exchange_rate_provenance['exchange_rate_variant']} via "
        f"{exchange_rate_provenance['exchange_rate_source_column']}"
    )


def _load_structural_irfs(path: Path) -> tuple[np.ndarray, list[str], list[str]]:
    with np.load(path, allow_pickle=False) as payload:
        accepted_irfs = np.asarray(payload["accepted_irfs"], dtype=float)
        variable_names = [str(value) for value in payload["variable_names"].tolist()]
        shock_names = [str(value) for value in payload["shock_names"].tolist()]
    return accepted_irfs, variable_names, shock_names


def _median_path_or_nan(irfs: np.ndarray, *, variable_index: int, shock_index: int) -> np.ndarray:
    if irfs.shape[0] == 0:
        return np.full(irfs.shape[1], np.nan, dtype=float)
    return np.median(irfs[:, :, variable_index, shock_index], axis=0)


def _interval_path_or_nan(
    irfs: np.ndarray,
    *,
    variable_index: int,
    shock_index: int,
) -> dict[str, np.ndarray]:
    if irfs.shape[0] == 0:
        horizon_count = int(irfs.shape[1])
        nan_path = np.full(horizon_count, np.nan, dtype=float)
        return {
            "point_estimate": nan_path.copy(),
            "interval_lower": nan_path.copy(),
            "interval_upper": nan_path.copy(),
        }
    return summarize_draw_path(irfs[:, :, variable_index, shock_index])


def _save_figure(fig: plt.Figure, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return path


def _draw_empty_state(axis: Any, *, title: str, message: str) -> None:
    axis.set_title(title)
    axis.set_axis_off()
    axis.text(0.5, 0.5, message, ha="center", va="center", fontsize=10)


def _add_caveat_text(axis: Any, lines: list[str]) -> None:
    if not lines:
        return
    axis.text(
        0.02,
        0.95,
        "\n".join(lines),
        transform=axis.transAxes,
        va="top",
        fontsize=8,
    )


def _validate_irf_payload_alignment(
    *,
    pre_variable_names: list[str],
    pre_shock_names: list[str],
    post_variable_names: list[str],
    post_shock_names: list[str],
) -> None:
    expected_variable_order = tuple(REQUIRED_VARIABLE_ORDER)
    expected_shock_order = tuple(SHOCK_ORDER)
    normalized_pre_variables = tuple(pre_variable_names)
    normalized_post_variables = tuple(post_variable_names)
    normalized_pre_shocks = tuple(pre_shock_names)
    normalized_post_shocks = tuple(post_shock_names)

    if normalized_pre_variables != normalized_post_variables:
        raise ValueError(
            "Phase 10 requires pre-break and selected post-break IRF payloads to share "
            "the same variable_names ordering."
        )
    if normalized_pre_shocks != normalized_post_shocks:
        raise ValueError(
            "Phase 10 requires pre-break and selected post-break IRF payloads to share "
            "the same shock_names ordering."
        )
    if normalized_pre_variables != expected_variable_order:
        raise ValueError(
            "Phase 10 requires IRF payload variable_names to equal "
            f"{list(expected_variable_order)}."
        )
    if normalized_pre_shocks != expected_shock_order:
        raise ValueError(
            "Phase 10 requires IRF payload shock_names to equal "
            f"{list(expected_shock_order)}."
        )


def _plot_sparse_series(
    axis: Any,
    x_values: np.ndarray | pd.Series,
    y_values: np.ndarray | pd.Series,
    *,
    label: str,
    color: str,
    interval_lower: np.ndarray | pd.Series | None = None,
    interval_upper: np.ndarray | pd.Series | None = None,
) -> None:
    x_numeric = np.asarray(x_values)
    y_numeric = np.asarray(y_values, dtype=float)
    lower_numeric = None if interval_lower is None else np.asarray(interval_lower, dtype=float)
    upper_numeric = None if interval_upper is None else np.asarray(interval_upper, dtype=float)
    if len(y_values) == 1:
        if lower_numeric is not None and upper_numeric is not None:
            axis.errorbar(
                x_numeric,
                y_numeric,
                yerr=[
                    y_numeric - lower_numeric,
                    upper_numeric - y_numeric,
                ],
                fmt="o",
                color=color,
                capsize=4,
                markersize=6,
                label=label,
                zorder=3,
            )
            return
        axis.scatter(x_numeric, y_numeric, label=label, color=color, s=55, zorder=3)
        return
    if lower_numeric is not None and upper_numeric is not None:
        axis.fill_between(
            x_numeric,
            lower_numeric,
            upper_numeric,
            color=color,
            alpha=0.14,
            linewidth=0.0,
        )
    axis.plot(
        x_numeric,
        y_numeric,
        marker="o",
        linewidth=1.8,
        label=label,
        color=color,
    )


def _build_irf_profiles_figure(
    *,
    pre_break_irf_path: Path,
    selected_post_break_irf_path: Path,
    exchange_rate_provenance: Mapping[str, Any],
) -> plt.Figure:
    """Build the deterministic IRF comparison figure."""
    pre_irfs, variable_names, shock_names = _load_structural_irfs(pre_break_irf_path)
    post_irfs, post_variable_names, post_shock_names = _load_structural_irfs(
        selected_post_break_irf_path
    )
    _validate_irf_payload_alignment(
        pre_variable_names=variable_names,
        pre_shock_names=shock_names,
        post_variable_names=post_variable_names,
        post_shock_names=post_shock_names,
    )
    variable_index = {name: index for index, name in enumerate(variable_names)}
    shock_index = {name: index for index, name in enumerate(shock_names)}

    mappings = [
        ("Supply -> pi", "pi", "supply"),
        ("Monetary -> i", "i", "monetary"),
        ("Demand -> y", "y", "demand"),
        ("FX -> ex", "ex", "fx"),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(11, 8), sharex=True)
    horizons = np.arange(pre_irfs.shape[1], dtype=int)
    for axis, (title, variable_name, shock_name) in zip(axes.ravel(), mappings, strict=True):
        pre_summary = _interval_path_or_nan(
            pre_irfs,
            variable_index=variable_index[variable_name],
            shock_index=shock_index[shock_name],
        )
        post_summary = _interval_path_or_nan(
            post_irfs,
            variable_index=variable_index[variable_name],
            shock_index=shock_index[shock_name],
        )
        axis.fill_between(
            horizons,
            pre_summary["interval_lower"],
            pre_summary["interval_upper"],
            color="#1f77b4",
            alpha=0.14,
            linewidth=0.0,
        )
        axis.plot(
            horizons,
            pre_summary["point_estimate"],
            label="pre_break",
            linewidth=2.0,
            color="#1f77b4",
        )
        axis.fill_between(
            horizons,
            post_summary["interval_lower"],
            post_summary["interval_upper"],
            color="#d62728",
            alpha=0.14,
            linewidth=0.0,
        )
        axis.plot(
            horizons,
            post_summary["point_estimate"],
            label="post_break_selected",
            linewidth=2.0,
            linestyle="--",
            color="#d62728",
        )
        axis.axhline(0.0, color="black", linewidth=0.8, alpha=0.5)
        axis.set_title(f"{title} response")
        axis.set_xlabel("Horizon")
        axis.set_ylabel("Response")
        axis.grid(alpha=0.2)
        axis.legend(fontsize=8)

    fig.suptitle(_fx_measure_caption(exchange_rate_provenance), fontsize=11)
    return fig


def _build_shock_irf_figure(
    *,
    pre_irfs: np.ndarray,
    post_irfs: np.ndarray,
    variable_names: list[str],
    shock_names: list[str],
    shock_name: str,
    exchange_rate_provenance: Mapping[str, Any],
    title_prefix: str,
) -> plt.Figure:
    variable_index = {name: index for index, name in enumerate(variable_names)}
    shock_index = {name: index for index, name in enumerate(shock_names)}
    fig, axes = plt.subplots(2, 2, figsize=(11, 8), sharex=True)
    horizons = np.arange(pre_irfs.shape[1], dtype=int)
    for axis, variable_name in zip(axes.ravel(), variable_names, strict=True):
        pre_summary = _interval_path_or_nan(
            pre_irfs,
            variable_index=variable_index[variable_name],
            shock_index=shock_index[shock_name],
        )
        post_summary = _interval_path_or_nan(
            post_irfs,
            variable_index=variable_index[variable_name],
            shock_index=shock_index[shock_name],
        )
        axis.fill_between(
            horizons,
            pre_summary["interval_lower"],
            pre_summary["interval_upper"],
            color="#1f77b4",
            alpha=0.14,
            linewidth=0.0,
        )
        axis.plot(
            horizons,
            pre_summary["point_estimate"],
            label="pre_break",
            linewidth=2.0,
            color="#1f77b4",
        )
        axis.fill_between(
            horizons,
            post_summary["interval_lower"],
            post_summary["interval_upper"],
            color="#d62728",
            alpha=0.14,
            linewidth=0.0,
        )
        axis.plot(
            horizons,
            post_summary["point_estimate"],
            label="post_break_selected",
            linewidth=2.0,
            linestyle="--",
            color="#d62728",
        )
        axis.axhline(0.0, color="black", linewidth=0.8, alpha=0.5)
        axis.set_title(f"{variable_name} response")
        axis.set_xlabel("Horizon")
        axis.set_ylabel("Response")
        axis.grid(alpha=0.2)
        axis.legend(fontsize=8)
    fig.suptitle(
        f"{title_prefix}: {shock_name} shock\n{_fx_measure_caption(exchange_rate_provenance)}",
        fontsize=11,
    )
    return fig


def write_irf_profiles_figure(
    *,
    reports_dir: Path,
    pre_break_irf_path: Path,
    selected_post_break_irf_path: Path,
    exchange_rate_provenance: Mapping[str, Any],
) -> Path:
    """Write the deterministic IRF comparison figure."""
    return _save_figure(
        _build_irf_profiles_figure(
            pre_break_irf_path=pre_break_irf_path,
            selected_post_break_irf_path=selected_post_break_irf_path,
            exchange_rate_provenance=exchange_rate_provenance,
        ),
        reports_dir / "figures" / "irf_profiles.png",
    )


def write_shock_irf_figures(
    *,
    reports_dir: Path,
    pre_break_irf_path: Path,
    selected_post_break_irf_path: Path,
    exchange_rate_provenance: Mapping[str, Any],
    filename_prefix: str,
    title_prefix: str,
) -> dict[str, Path]:
    """Write shock-specific IRF figures with all variable responses per shock."""
    pre_irfs, variable_names, shock_names = _load_structural_irfs(pre_break_irf_path)
    post_irfs, post_variable_names, post_shock_names = _load_structural_irfs(
        selected_post_break_irf_path
    )
    _validate_irf_payload_alignment(
        pre_variable_names=variable_names,
        pre_shock_names=shock_names,
        post_variable_names=post_variable_names,
        post_shock_names=post_shock_names,
    )
    figure_paths: dict[str, Path] = {}
    for shock_name in shock_names:
        figure_paths[f"{filename_prefix}_{shock_name}_profiles"] = _save_figure(
            _build_shock_irf_figure(
                pre_irfs=pre_irfs,
                post_irfs=post_irfs,
                variable_names=variable_names,
                shock_names=shock_names,
                shock_name=shock_name,
                exchange_rate_provenance=exchange_rate_provenance,
                title_prefix=title_prefix,
            ),
            reports_dir / "figures" / f"{filename_prefix}_{shock_name}_profiles.png",
        )
    return figure_paths


def _build_erpt_horizon_profiles_figure(
    *,
    phase6_results: Mapping[str, Any],
    exchange_rate_provenance: Mapping[str, Any],
    title_prefix: str = "ERPT",
) -> plt.Figure:
    """Build the deterministic ERPT horizon profile figure."""
    summary = pd.DataFrame(phase6_results["summary_records"])
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5), sharey=False)
    regime_styles = {
        "pre_break": {"color": "#1f77b4", "linestyle": "-", "marker": "o"},
        "post_break_selected": {"color": "#d62728", "linestyle": "--", "marker": "s"},
    }
    metric_titles = {
        METRIC_TYPE_MERPT: "MERPT by horizon",
        METRIC_TYPE_CUMULATIVE_ERPT: "Cumulative ERPT by horizon",
    }
    for axis, metric_type in zip(
        axes, (METRIC_TYPE_MERPT, METRIC_TYPE_CUMULATIVE_ERPT), strict=True
    ):
        subset = summary.loc[summary["metric_type"] == metric_type].copy()
        axis.set_title(metric_titles[metric_type])
        plotted_any = False
        for regime in ("pre_break", "post_break_selected"):
            regime_subset = subset.loc[subset["regime"] == regime].sort_values("horizon")
            regime_subset["horizon"] = pd.to_numeric(
                regime_subset["horizon"], errors="coerce"
            )
            for numeric_column in ("point_estimate", "interval_lower", "interval_upper"):
                regime_subset[numeric_column] = pd.to_numeric(
                    regime_subset[numeric_column], errors="coerce"
                )
            regime_subset = regime_subset.dropna(
                subset=["horizon", "point_estimate", "interval_lower", "interval_upper"]
            )
            if regime_subset.empty:
                continue
            plotted_any = True
            style = regime_styles[regime]
            x_values = regime_subset["horizon"].to_numpy(dtype=float)
            lower_values = regime_subset["interval_lower"].to_numpy(dtype=float)
            upper_values = regime_subset["interval_upper"].to_numpy(dtype=float)
            point_values = regime_subset["point_estimate"].to_numpy(dtype=float)
            axis.fill_between(
                x_values,
                lower_values,
                upper_values,
                color=style["color"],
                alpha=0.14,
                linewidth=0.0,
            )
            axis.plot(
                x_values,
                point_values,
                label=regime,
                linewidth=2.0,
                color=style["color"],
                linestyle=style["linestyle"],
                marker=style["marker"],
            )
        if not plotted_any:
            axis.text(
                0.5,
                0.5,
                "No valid ERPT summary rows",
                ha="center",
                va="center",
                fontsize=10,
            )
        axis.set_xlabel("Horizon")
        axis.set_ylabel("Bootstrap estimate")
        axis.grid(alpha=0.2)
        axis.legend(fontsize=8)
    fig.suptitle(
        f"{title_prefix}\n{_fx_measure_caption(exchange_rate_provenance)}",
        fontsize=11,
    )
    return fig


def write_erpt_horizon_profiles_figure(
    *,
    reports_dir: Path,
    phase6_results: Mapping[str, Any],
    exchange_rate_provenance: Mapping[str, Any],
) -> Path:
    """Write the deterministic ERPT horizon profile figure."""
    return _save_figure(
        _build_erpt_horizon_profiles_figure(
            phase6_results=phase6_results,
            exchange_rate_provenance=exchange_rate_provenance,
            title_prefix="Baseline ERPT",
        ),
        reports_dir / "figures" / "erpt_horizon_profiles.png",
    )


def write_brent_erpt_horizon_profiles_figure(
    *,
    reports_dir: Path,
    brent_erpt_results: Mapping[str, Any],
    exchange_rate_provenance: Mapping[str, Any],
) -> Path:
    """Write the Brent robustness ERPT comparison figure."""
    return _save_figure(
        _build_erpt_horizon_profiles_figure(
            phase6_results=brent_erpt_results,
            exchange_rate_provenance=exchange_rate_provenance,
            title_prefix="Brent Robustness ERPT",
        ),
        reports_dir / "figures" / "brent_erpt_horizon_profiles.png",
    )


def _build_persistence_comparison_figure(
    *,
    phase7_results: Mapping[str, Any],
    exchange_rate_provenance: Mapping[str, Any],
) -> plt.Figure:
    """Build the deterministic persistence comparison figure."""
    summary = pd.DataFrame(phase7_results["summary_records"])
    metrics = ["ar1_coefficient", "sum_ar_coefficients", "half_life"]
    x_positions = np.arange(len(metrics), dtype=float)
    fig, axis = plt.subplots(figsize=(8.5, 4.5))
    offsets = {"pre_break": -0.14, "post_break_selected": 0.14}
    regime_styles = {
        "pre_break": {"color": "#1f77b4", "marker": "o"},
        "post_break_selected": {"color": "#d62728", "marker": "s"},
    }
    for regime in ("pre_break", "post_break_selected"):
        regime_subset = (
            summary.loc[summary["regime"] == regime]
            .set_index("metric_type")
            .loc[metrics]
        )
        regime_subset = regime_subset.apply(pd.to_numeric, errors="coerce")
        style = regime_styles[regime]
        axis.errorbar(
            x_positions + offsets[regime],
            regime_subset["point_estimate"],
            yerr=[
                regime_subset["point_estimate"] - regime_subset["interval_lower"],
                regime_subset["interval_upper"] - regime_subset["point_estimate"],
            ],
            fmt=style["marker"],
            capsize=4,
            linewidth=1.5,
            label=regime,
            color=style["color"],
        )
    axis.set_xticks(x_positions, ["AR(1)", "Lag Sum", "Half-Life"])
    axis.set_title("Persistence by Regime")
    axis.set_ylabel("Bootstrap estimate")
    axis.grid(axis="y", alpha=0.2)
    axis.legend(fontsize=8)
    fig.suptitle(_fx_measure_caption(exchange_rate_provenance), fontsize=11)
    return fig


def write_persistence_comparison_figure(
    *,
    reports_dir: Path,
    phase7_results: Mapping[str, Any],
    exchange_rate_provenance: Mapping[str, Any],
) -> Path:
    """Write the deterministic persistence comparison figure."""
    return _save_figure(
        _build_persistence_comparison_figure(
            phase7_results=phase7_results,
            exchange_rate_provenance=exchange_rate_provenance,
        ),
        reports_dir / "figures" / "persistence_comparison.png",
    )


def _build_extension_comparison_figure(
    *,
    phase9_results: Mapping[str, Any] | None,
    exchange_rate_provenance: Mapping[str, Any],
) -> plt.Figure:
    """Build the deterministic extension comparison figure, even in baseline-only mode."""
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
    if phase9_results is None:
        for axis in axes:
            _draw_empty_state(
                axis,
                title="Phase 9 extension",
                message=(
                    "Phase 9 extension unavailable\n"
                    f"{_fx_measure_caption(exchange_rate_provenance)}"
                ),
            )
        return fig

    rolling = pd.DataFrame(phase9_results["rolling_persistence"]["records"])
    anchor = pd.DataFrame(phase9_results["anchor_window_erpt"]["summary_records"])
    rolling_subset = rolling.loc[
        rolling["metric_type"].eq(METRIC_TYPE_SUM_AR_COEFFICIENTS)
    ].copy()
    completed_rolling_subset = rolling_subset.loc[
        rolling_subset["status"].eq("COMPLETED")
    ].copy()
    if rolling_subset.empty:
        _draw_empty_state(
            axes[0],
            title="Rolling sum_ar_coefficients",
            message="No rolling persistence rows",
        )
    elif completed_rolling_subset.empty:
        axes[0].set_title("Rolling sum_ar_coefficients")
        axes[0].set_ylabel("Estimate")
        axes[0].grid(alpha=0.2)
        axes[0].text(
            0.5,
            0.5,
            "Rolling rows are present,\nbut no completed windows are available.",
            ha="center",
            va="center",
            fontsize=10,
        )
    else:
        rolling_subset["window_end_date"] = pd.to_datetime(rolling_subset["window_end_date"])
        completed_rolling_subset["window_end_date"] = pd.to_datetime(
            completed_rolling_subset["window_end_date"]
        )
        colors = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd"]
        for color_index, window_length in enumerate(
            sorted(completed_rolling_subset["window_length"].dropna().unique().tolist())
        ):
            window_subset = completed_rolling_subset.loc[
                completed_rolling_subset["window_length"].eq(window_length)
            ].sort_values("window_end_date")
            if window_subset.empty:
                continue
            _plot_sparse_series(
                axes[0],
                window_subset["window_end_date"],
                pd.to_numeric(window_subset["point_estimate"], errors="coerce"),
                label=f"window_{int(window_length)}",
                color=colors[color_index % len(colors)],
                interval_lower=pd.to_numeric(
                    window_subset["interval_lower"], errors="coerce"
                ),
                interval_upper=pd.to_numeric(
                    window_subset["interval_upper"], errors="coerce"
                ),
            )
        axes[0].set_title("Rolling sum_ar_coefficients")
        axes[0].set_ylabel("Estimate")
        axes[0].grid(alpha=0.2)
        axes[0].tick_params(axis="x", rotation=20)
        if axes[0].has_data():
            axes[0].legend(fontsize=8)
    if not axes[0].axison:
        pass
    elif phase9_results["rolling_persistence"]["incomplete_window_count"] > 0:
        _add_caveat_text(axes[0], ["Incomplete rolling rows retained in table."])

    anchor_subset = anchor.loc[
        anchor["metric_type"].eq(METRIC_TYPE_CUMULATIVE_ERPT)
        & anchor["is_primary_horizon"].eq(True)
    ].copy()
    completed_anchor_subset = anchor_subset.loc[anchor_subset["status"].eq("COMPLETED")].copy()
    if anchor_subset.empty:
        _draw_empty_state(
            axes[1],
            title="Anchor cumulative ERPT",
            message="No anchor ERPT rows",
        )
    elif completed_anchor_subset.empty:
        axes[1].set_title("Anchor cumulative ERPT")
        axes[1].set_xlabel("Horizon")
        axes[1].set_ylabel("Estimate")
        axes[1].grid(alpha=0.2)
        axes[1].text(
            0.5,
            0.5,
            "Anchor rows are present,\nbut no completed anchors are available.",
            ha="center",
            va="center",
            fontsize=10,
        )
    else:
        colors = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd"]
        for color_index, anchor_id in enumerate(
            completed_anchor_subset["anchor_id"].dropna().unique().tolist()
        ):
            anchor_rows = completed_anchor_subset.loc[
                completed_anchor_subset["anchor_id"].eq(anchor_id)
            ].sort_values("horizon")
            if anchor_rows.empty:
                continue
            _plot_sparse_series(
                axes[1],
                pd.to_numeric(anchor_rows["horizon"], errors="coerce"),
                pd.to_numeric(anchor_rows["point_estimate"], errors="coerce"),
                label=str(anchor_id),
                color=colors[color_index % len(colors)],
                interval_lower=pd.to_numeric(anchor_rows["interval_lower"], errors="coerce"),
                interval_upper=pd.to_numeric(anchor_rows["interval_upper"], errors="coerce"),
            )
        axes[1].set_title("Anchor cumulative ERPT")
        axes[1].set_xlabel("Horizon")
        axes[1].set_ylabel("Estimate")
        axes[1].grid(alpha=0.2)
        if axes[1].has_data():
            axes[1].legend(fontsize=8)
    if not axes[1].axison:
        pass
    elif phase9_results["anchor_window_erpt"]["incomplete_anchor_count"] > 0:
        _add_caveat_text(axes[1], ["Incomplete anchors retained in table."])

    fig.suptitle(_fx_measure_caption(exchange_rate_provenance), fontsize=11)
    return fig


def write_extension_comparison_figure(
    *,
    reports_dir: Path,
    phase9_results: Mapping[str, Any] | None,
    exchange_rate_provenance: Mapping[str, Any],
) -> Path:
    """Write the deterministic extension comparison figure, even in baseline-only mode."""
    return _save_figure(
        _build_extension_comparison_figure(
            phase9_results=phase9_results,
            exchange_rate_provenance=exchange_rate_provenance,
        ),
        reports_dir / "figures" / "extension_comparison.png",
    )


def write_figure_artifacts(
    *,
    reports_dir: Path,
    exchange_rate_provenance: Mapping[str, Any],
    phase6_results: Mapping[str, Any],
    phase7_results: Mapping[str, Any],
    phase9_results: Mapping[str, Any] | None,
    pre_break_irf_path: Path,
    selected_post_break_irf_path: Path,
    brent_pre_break_irf_path: Path | None = None,
    brent_selected_post_break_irf_path: Path | None = None,
    brent_erpt_results: Mapping[str, Any] | None = None,
) -> dict[str, Path]:
    """Write all deterministic Phase 10 figures under `reports/figures/`."""
    figure_paths = {
        "irf_profiles": write_irf_profiles_figure(
            reports_dir=reports_dir,
            pre_break_irf_path=pre_break_irf_path,
            selected_post_break_irf_path=selected_post_break_irf_path,
            exchange_rate_provenance=exchange_rate_provenance,
        ),
        "erpt_horizon_profiles": write_erpt_horizon_profiles_figure(
            reports_dir=reports_dir,
            phase6_results=phase6_results,
            exchange_rate_provenance=exchange_rate_provenance,
        ),
        "persistence_comparison": write_persistence_comparison_figure(
            reports_dir=reports_dir,
            phase7_results=phase7_results,
            exchange_rate_provenance=exchange_rate_provenance,
        ),
        "extension_comparison": write_extension_comparison_figure(
            reports_dir=reports_dir,
            phase9_results=phase9_results,
            exchange_rate_provenance=exchange_rate_provenance,
        ),
    }
    figure_paths.update(
        write_shock_irf_figures(
            reports_dir=reports_dir,
            pre_break_irf_path=pre_break_irf_path,
            selected_post_break_irf_path=selected_post_break_irf_path,
            exchange_rate_provenance=exchange_rate_provenance,
            filename_prefix="irf",
            title_prefix="Baseline structural IRFs",
        )
    )
    if (
        brent_pre_break_irf_path is not None
        and brent_selected_post_break_irf_path is not None
    ):
        figure_paths.update(
            write_shock_irf_figures(
                reports_dir=reports_dir,
                pre_break_irf_path=brent_pre_break_irf_path,
                selected_post_break_irf_path=brent_selected_post_break_irf_path,
                exchange_rate_provenance=exchange_rate_provenance,
                filename_prefix="brent_irf",
                title_prefix="Brent robustness structural IRFs",
            )
        )
    if brent_erpt_results is not None:
        figure_paths["brent_erpt_horizon_profiles"] = write_brent_erpt_horizon_profiles_figure(
            reports_dir=reports_dir,
            brent_erpt_results=brent_erpt_results,
            exchange_rate_provenance=exchange_rate_provenance,
        )
    return figure_paths
