"""Monetary-identification diagnosis helpers for Phase 10 reporting."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np

from aibvar.reporting.intervals import summarize_draw_vector
from aibvar.structural.fevd import (
    FEVD_DOMINANCE_HORIZON,
    FEVD_DOMINANCE_THRESHOLD,
    compute_fevd_shares,
)
from aibvar.structural.sign_restrictions import REQUIRED_VARIABLE_ORDER, SHOCK_ORDER


MONETARY_TARGET_SHOCK = "monetary"
MONETARY_TARGET_VARIABLE = "i"
MONETARY_CROSS_LOADING_VARIABLES: tuple[str, ...] = ("pi", "y", "ex")
THIN_STRUCTURAL_DRAW_THRESHOLD = 50
OWNER_COMPETITION_FLAG_THRESHOLD = 0.25


def _summary(values: np.ndarray) -> dict[str, float | None]:
    if values.size == 0:
        return {
            "point_estimate": None,
            "interval_lower": None,
            "interval_upper": None,
            "mean_share": None,
            "median_share": None,
            "min_share": None,
            "max_share": None,
        }
    interval_summary = summarize_draw_vector(values)
    return {
        "point_estimate": interval_summary["point_estimate"],
        "interval_lower": interval_summary["interval_lower"],
        "interval_upper": interval_summary["interval_upper"],
        "mean_share": float(np.mean(values)),
        "median_share": float(np.median(values)),
        "min_share": float(np.min(values)),
        "max_share": float(np.max(values)),
    }


def _build_empty_owner_distribution(*, shock_names: Sequence[str]) -> list[dict[str, Any]]:
    return [
        {
            "shock_name": str(shock_name),
            "owner_draw_count": 0,
            "owner_draw_share": None,
        }
        for shock_name in shock_names
    ]


def _load_selected_surface_record(
    *,
    phase4_diagnostics: Mapping[str, Any] | None,
    selected_transition_window: int,
) -> Mapping[str, Any] | None:
    if phase4_diagnostics is None:
        return None
    raw_surfaces = phase4_diagnostics.get("surfaces")
    if not isinstance(raw_surfaces, list):
        return None
    for surface in raw_surfaces:
        if not isinstance(surface, Mapping):
            continue
        if (
            surface.get("surface_id") == "post_break_candidate"
            and surface.get("transition_window") == selected_transition_window
        ):
            return surface
    return None


def build_monetary_identification_diagnosis(
    *,
    accepted_irfs: np.ndarray,
    selected_transition_window: int,
    run_id: str,
    phase4_diagnostics: Mapping[str, Any] | None = None,
    horizon: int = FEVD_DOMINANCE_HORIZON,
    threshold: float = FEVD_DOMINANCE_THRESHOLD,
    variable_names: Sequence[str] = REQUIRED_VARIABLE_ORDER,
    shock_names: Sequence[str] = SHOCK_ORDER,
    source_artifacts: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Build a JSON-ready diagnosis for the selected post-break monetary mapping."""

    if selected_transition_window < 0:
        raise ValueError("selected_transition_window must be >= 0.")
    if threshold <= 0.0:
        raise ValueError("threshold must be > 0.")

    accepted_irf_surface = np.asarray(accepted_irfs, dtype=float)
    accepted_structural_draw_count = int(accepted_irf_surface.shape[0])
    selected_surface_record = _load_selected_surface_record(
        phase4_diagnostics=phase4_diagnostics,
        selected_transition_window=selected_transition_window,
    )

    diagnosis: dict[str, Any] = {
        "phase": "phase10_final_reporting_package",
        "run_id": run_id,
        "selected_transition_window": selected_transition_window,
        "source_artifacts": (
            {}
            if source_artifacts is None
            else {str(key): str(value) for key, value in source_artifacts.items()}
        ),
        "decision_context": {
            "regime": "post_break_selected",
            "decision_statistic": "median_share",
            "description": (
                "Descriptive diagnosis for the selected post-break monetary FEVD mapping."
            ),
        },
        "monetary_target_mapping": {
            "shock_name": MONETARY_TARGET_SHOCK,
            "variable_name": MONETARY_TARGET_VARIABLE,
        },
        "accepted_structural_draw_count": accepted_structural_draw_count,
        "threshold_horizon": int(horizon),
        "threshold_value": float(threshold),
        "monetary_to_i_summary": {
            "point_estimate": None,
            "interval_lower": None,
            "interval_upper": None,
            "mean_share": None,
            "median_share": None,
            "min_share": None,
            "max_share": None,
            "pass_draw_count": 0,
            "pass_draw_share": None,
        },
        "i_owner_distribution": _build_empty_owner_distribution(shock_names=shock_names),
        "monetary_cross_loading_summary": {
            variable_name: {
                "variable_name": variable_name,
                "point_estimate": None,
                "interval_lower": None,
                "interval_upper": None,
                "mean_share": None,
                "median_share": None,
                "min_share": None,
                "max_share": None,
            }
            for variable_name in MONETARY_CROSS_LOADING_VARIABLES
        },
        "monetary_failure_summary": {
            "below_threshold_draw_count": 0,
            "below_threshold_draw_share": None,
            "outcompeted_draw_count": 0,
            "outcompeted_draw_share": None,
            "competitor_gap_interval_lower": None,
            "competitor_gap_interval_upper": None,
            "median_competitor_gap": None,
            "mean_competitor_gap": None,
            "cross_loading_outcomes": {
                variable_name: {
                    "exceeds_target_draw_count": 0,
                    "exceeds_target_draw_share": None,
                }
                for variable_name in MONETARY_CROSS_LOADING_VARIABLES
            },
        },
        "interpretation_flags": {
            "monetary_target_not_dominant": True,
            "thin_structural_draw_surface": (
                accepted_structural_draw_count < THIN_STRUCTURAL_DRAW_THRESHOLD
            ),
            "fx_outcompetes_monetary_in_i": False,
            "demand_outcompetes_monetary_in_i": False,
        },
        "selected_candidate_quality_summary": (
            None
            if selected_surface_record is None
            else selected_surface_record.get("selected_candidate_quality_summary")
        ),
        "rotation_search_summary": (
            None
            if selected_surface_record is None
            else selected_surface_record.get("rotation_search_summary")
        ),
    }

    if accepted_structural_draw_count == 0:
        diagnosis["decision_context"]["description"] = (
            "Diagnosis unavailable because the selected post-break surface contains zero accepted structural draws."
        )
        return diagnosis

    fevd_shares = compute_fevd_shares(
        accepted_irfs=accepted_irf_surface,
        horizon=horizon,
        variable_names=variable_names,
        shock_names=shock_names,
    )
    variable_index_by_name = {
        str(variable_name): index for index, variable_name in enumerate(variable_names)
    }
    shock_index_by_name = {
        str(shock_name): index for index, shock_name in enumerate(shock_names)
    }
    monetary_shock_index = shock_index_by_name[MONETARY_TARGET_SHOCK]
    monetary_variable_index = variable_index_by_name[MONETARY_TARGET_VARIABLE]

    monetary_to_i_draws = fevd_shares[:, monetary_variable_index, monetary_shock_index]
    pass_mask = monetary_to_i_draws >= threshold
    top_owner_indices = np.argmax(fevd_shares[:, monetary_variable_index, :], axis=1)
    competitor_best_shares = np.max(
        np.delete(fevd_shares[:, monetary_variable_index, :], monetary_shock_index, axis=1),
        axis=1,
    )
    competitor_gap = monetary_to_i_draws - competitor_best_shares
    outcompeted_mask = competitor_gap < 0.0

    diagnosis["monetary_to_i_summary"] = {
        **_summary(monetary_to_i_draws),
        "pass_draw_count": int(np.count_nonzero(pass_mask)),
        "pass_draw_share": float(np.mean(pass_mask)),
    }
    diagnosis["i_owner_distribution"] = [
        {
            "shock_name": str(shock_name),
            "owner_draw_count": int(np.count_nonzero(top_owner_indices == shock_index)),
            "owner_draw_share": float(np.mean(top_owner_indices == shock_index)),
        }
        for shock_index, shock_name in enumerate(shock_names)
    ]
    diagnosis["monetary_cross_loading_summary"] = {
        variable_name: {
            "variable_name": variable_name,
            **_summary(
                fevd_shares[
                    :, variable_index_by_name[variable_name], monetary_shock_index
                ]
            ),
        }
        for variable_name in MONETARY_CROSS_LOADING_VARIABLES
    }
    diagnosis["monetary_failure_summary"] = {
        "below_threshold_draw_count": int(np.count_nonzero(~pass_mask)),
        "below_threshold_draw_share": float(np.mean(~pass_mask)),
        "outcompeted_draw_count": int(np.count_nonzero(outcompeted_mask)),
        "outcompeted_draw_share": float(np.mean(outcompeted_mask)),
        "competitor_gap_interval_lower": summarize_draw_vector(competitor_gap)["interval_lower"],
        "competitor_gap_interval_upper": summarize_draw_vector(competitor_gap)["interval_upper"],
        "median_competitor_gap": float(np.median(competitor_gap)),
        "mean_competitor_gap": float(np.mean(competitor_gap)),
        "cross_loading_outcomes": {
            variable_name: {
                "exceeds_target_draw_count": int(
                    np.count_nonzero(
                        fevd_shares[:, variable_index_by_name[variable_name], monetary_shock_index]
                        > monetary_to_i_draws
                    )
                ),
                "exceeds_target_draw_share": float(
                    np.mean(
                        fevd_shares[:, variable_index_by_name[variable_name], monetary_shock_index]
                        > monetary_to_i_draws
                    )
                ),
            }
            for variable_name in MONETARY_CROSS_LOADING_VARIABLES
        },
    }

    owner_share_by_shock = {
        str(shock_names[shock_index]): float(np.mean(top_owner_indices == shock_index))
        for shock_index in range(len(shock_names))
    }
    diagnosis["interpretation_flags"] = {
        "monetary_target_not_dominant": (
            diagnosis["monetary_to_i_summary"]["median_share"] is None
            or float(diagnosis["monetary_to_i_summary"]["median_share"]) < threshold
        ),
        "thin_structural_draw_surface": (
            accepted_structural_draw_count < THIN_STRUCTURAL_DRAW_THRESHOLD
        ),
        "fx_outcompetes_monetary_in_i": (
            owner_share_by_shock.get("fx", 0.0) > OWNER_COMPETITION_FLAG_THRESHOLD
        ),
        "demand_outcompetes_monetary_in_i": (
            owner_share_by_shock.get("demand", 0.0) > OWNER_COMPETITION_FLAG_THRESHOLD
        ),
    }
    return diagnosis
