"""Phase 10 markdown report and warning aggregation helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping


def _relative_to_run_dir(*, run_dir: Path, target_path: Path) -> str:
    return target_path.relative_to(run_dir).as_posix()


def _format_warning_rows(warning_rows: list[dict[str, Any]], fields: list[str]) -> list[str]:
    if not warning_rows:
        return ["- None."]

    lines = [
        "| " + " | ".join(fields) + " |",
        "|" + "|".join("---" for _ in fields) + "|",
    ]
    for row in warning_rows:
        values = []
        for field in fields:
            value = row.get(field)
            if isinstance(value, bool):
                values.append(str(value).lower())
            elif value is None:
                values.append("NA")
            else:
                values.append(str(value))
        lines.append("| " + " | ".join(values) + " |")
    return lines


def build_warning_blocks(
    *,
    phase6_results: Mapping[str, Any],
    phase7_results: Mapping[str, Any],
    phase8_results: Mapping[str, Any],
    phase9_results: Mapping[str, Any] | None,
    brent_results: Mapping[str, Any] | None,
    brent_caveats: list[str],
    extension_input_caveats: list[str],
) -> dict[str, dict[str, Any]]:
    """Aggregate Phase 6-9 warning and caveat surfaces for reporting."""
    extension_warning_rows: list[dict[str, Any]] = []
    extension_caveats: list[str] = list(extension_input_caveats)
    if phase9_results is None:
        extension_caveats.append(
            "Phase 9 extension artifacts are unavailable; Phase 10 is running in baseline-only mode."
        )
    else:
        phase9_status = str(phase9_results["phase9_status"])
        if phase9_status == "FAILED_NO_EXTENSION_OUTPUTS":
            extension_caveats.append(
                "Phase 9 extension did not produce completed extension outputs; baseline reporting continues without extension headline evidence."
            )
        elif phase9_status == "COMPLETED_PARTIAL_OUTPUTS":
            extension_caveats.append(
                "Phase 9 extension contains partial outputs; completed extension surfaces are reported with caveats while incomplete rows remain visible in appendix tables."
            )
        incomplete_rolling = [
            row
            for row in phase9_results["rolling_persistence"]["records"]
            if row["status"] != "COMPLETED"
        ]
        incomplete_anchors = [
            row
            for row in phase9_results["anchor_window_erpt"]["anchor_statuses"]
            if row["status"] != "COMPLETED"
        ]
        if incomplete_rolling:
            extension_caveats.append(
                f"Rolling persistence includes {len(incomplete_rolling)} incomplete rows."
            )
        if incomplete_anchors:
            extension_caveats.append(
                f"Anchor-window ERPT includes {len(incomplete_anchors)} incomplete anchor surfaces."
            )
        extension_warning_rows = list(phase9_results["anchor_window_erpt"]["warning_rows"])

    robustness_caveats = [
        (
            f"{row['branch_id']}: {row['status']}"
            if row["failure_reason"] is None
            else f"{row['branch_id']}: {row['status']} ({row['failure_reason']})"
        )
        for row in phase8_results["branch_results"]
        if row["status"] not in {"PASSED", "SKIPPED_DISABLED"}
    ]

    return {
        "baseline_erpt": {
            "title": "ERPT Warnings",
            "warning_rows": list(phase6_results["warnings"]),
            "warning_count": len(phase6_results["warnings"]),
            "caveats": [],
        },
        "baseline_persistence": {
            "title": "Persistence Warnings",
            "warning_rows": list(phase7_results["warnings"]),
            "warning_count": len(phase7_results["warnings"]),
            "caveats": (
                []
                if phase7_results["lp_validation"]["lp_validation_status"] == "COMPLETED"
                else [
                    "LP validation remains unresolved and is reported as a methodology warning rather than hidden."
                ]
            ),
        },
        "extension": {
            "title": "Phase 9 Extension Caveats",
            "warning_rows": extension_warning_rows,
            "warning_count": len(extension_warning_rows),
            "caveats": extension_caveats,
        },
        "robustness": {
            "title": "Robustness Caveats",
            "warning_rows": [],
            "warning_count": 0,
            "caveats": robustness_caveats,
        },
        "brent": {
            "title": "Brent Robustness Caveats",
            "warning_rows": [] if brent_results is None else list(brent_results["warnings"]),
            "warning_count": 0 if brent_results is None else len(brent_results["warnings"]),
            "caveats": list(brent_caveats),
        },
    }


def render_final_report(
    *,
    run_id: str,
    run_dir: Path,
    exchange_rate_provenance: Mapping[str, Any],
    phase6_results: Mapping[str, Any],
    phase7_results: Mapping[str, Any],
    phase8_results: Mapping[str, Any],
    phase9_results: Mapping[str, Any] | None,
    report_tables: Mapping[str, Path],
    report_figures: Mapping[str, Path],
    warning_blocks: Mapping[str, Mapping[str, Any]],
    phase10_status: str,
    monetary_identification_diagnosis: Mapping[str, Any] | None = None,
) -> str:
    """Render the concise Phase 10 researcher-facing markdown report."""
    extension_status = (
        "UNAVAILABLE"
        if phase9_results is None
        else str(phase9_results["phase9_status"])
    )
    lines = [
        "# Final Report",
        "",
        "This report is rendered from persisted machine-readable artifacts only.",
        "",
        "## Run Surface",
        f"- Run id: `{run_id}`",
        f"- Exchange-rate variant: `{exchange_rate_provenance['exchange_rate_variant']}`",
        f"- Exchange-rate source: `{exchange_rate_provenance['exchange_rate_source_column']}`",
        f"- Exchange-rate formula: `{exchange_rate_provenance['exchange_rate_formula']}`",
        (
            "- Positive-`ex` interpretation: "
            f"{exchange_rate_provenance['exchange_rate_positive_direction']}"
        ),
        f"- Phase 10 status: `{phase10_status}`",
        f"- Phase 6 status: `{phase6_results['phase6_status']}`",
        f"- Phase 7 status: `{phase7_results['phase7_status']}`",
        f"- Phase 8 status: `{phase8_results['phase8_status']}`",
        f"- Phase 9 status: `{extension_status}`",
        "",
        "## Baseline IRFs",
        f"- Headline figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['irf_profiles'])}`",
        f"- FX shock figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['irf_fx_profiles'])}`",
        f"- Supply shock figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['irf_supply_profiles'])}`",
        f"- Monetary shock figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['irf_monetary_profiles'])}`",
        f"- Demand shock figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['irf_demand_profiles'])}`",
        "- Structural IRF shading is reported as an empirical 16-84 draw interval over accepted structural draws.",
        "",
        "## ERPT",
        f"- Table: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_tables['erpt_table'])}`",
        f"- Figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['erpt_horizon_profiles'])}`",
        "- ERPT intervals remain bootstrap intervals.",
    ]
    for caveat in warning_blocks["baseline_erpt"]["caveats"]:
        lines.append(f"- Caveat: {caveat}")
    if warning_blocks["baseline_erpt"]["warning_count"] > 0:
        lines.append(
            f"- Warning rows carried through: `{warning_blocks['baseline_erpt']['warning_count']}`"
        )

    lines.extend(
        [
            "",
            "## Persistence",
            f"- Table: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_tables['persistence_table'])}`",
            f"- Figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['persistence_comparison'])}`",
            "- Persistence intervals remain bootstrap intervals.",
        ]
    )
    for caveat in warning_blocks["baseline_persistence"]["caveats"]:
        lines.append(f"- Caveat: {caveat}")
    if warning_blocks["baseline_persistence"]["warning_count"] > 0:
        lines.append(
            f"- Warning rows carried through: `{warning_blocks['baseline_persistence']['warning_count']}`"
        )

    lines.extend(
        [
            "",
            "## Phase 9 Extension",
            f"- Summary table: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_tables['extension_summary_table'])}`",
            f"- Audit table: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_tables['extension_table'])}`",
            f"- Figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['extension_comparison'])}`",
            (
                "- Secondary extension evidence is available."
                if phase9_results is not None and phase9_results["phase9_status"] != "FAILED_NO_EXTENSION_OUTPUTS"
                else "- Secondary extension evidence is unavailable; baseline-only interpretation remains the active path."
            ),
        ]
    )
    for caveat in warning_blocks["extension"]["caveats"]:
        lines.append(f"- Caveat: {caveat}")
    if warning_blocks["extension"]["warning_count"] > 0:
            lines.append(
                f"- Extension warning rows carried through: `{warning_blocks['extension']['warning_count']}`"
            )

    lines.extend(
        [
            "",
            "## Brent Robustness",
        ]
    )
    if "brent_erpt_table" in report_tables:
        lines.extend(
            [
                f"- Brent ERPT table: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_tables['brent_erpt_table'])}`",
                f"- Brent ERPT figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['brent_erpt_horizon_profiles'])}`",
                f"- Brent FX shock figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['brent_irf_fx_profiles'])}`",
                f"- Brent supply shock figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['brent_irf_supply_profiles'])}`",
                f"- Brent monetary shock figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['brent_irf_monetary_profiles'])}`",
                f"- Brent demand shock figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['brent_irf_demand_profiles'])}`",
            ]
        )
    else:
        lines.append("- Brent IRF and ERPT surfaces are unavailable for this run.")
    for caveat in warning_blocks["brent"]["caveats"]:
        lines.append(f"- Caveat: {caveat}")
    if warning_blocks["brent"]["warning_count"] > 0:
        lines.append(
            f"- Brent warning rows carried through: `{warning_blocks['brent']['warning_count']}`"
        )

    lines.extend(
        [
            "",
            "## Robustness Summary",
            f"- Table: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_tables['robustness_table'])}`",
            "- Branch-level caveats remain explicit even when optional Brent economics outputs are unavailable.",
        ]
    )
    if warning_blocks["robustness"]["caveats"]:
        for caveat in warning_blocks["robustness"]["caveats"]:
            lines.append(f"- Caveat: {caveat}")
    else:
        lines.append("- No failed executed robustness branches were recorded.")

    lines.extend(
        [
            "",
            "## Monetary Identification Diagnosis",
        ]
    )
    if monetary_identification_diagnosis is None:
        lines.append("- Monetary identification diagnosis is unavailable.")
    else:
        target_summary = monetary_identification_diagnosis["monetary_to_i_summary"]
        owner_distribution = [
            row
            for row in monetary_identification_diagnosis["i_owner_distribution"]
            if row.get("owner_draw_share") is not None
        ]
        top_owner = (
            None
            if not owner_distribution
            else max(owner_distribution, key=lambda row: float(row["owner_draw_share"]))
        )
        lines.extend(
            [
                (
                    f"- Accepted structural draws: `{monetary_identification_diagnosis['accepted_structural_draw_count']}`"
                ),
                (
                    "- Median FEVD share for `monetary -> i`: `NA`"
                    if target_summary.get("median_share") is None
                    else (
                        "- Median FEVD share for `monetary -> i`: "
                        f"`{float(target_summary['median_share']):.3f}` "
                        f"(16-84 interval `{float(target_summary['interval_lower']):.3f}` to "
                        f"`{float(target_summary['interval_upper']):.3f}`)"
                    )
                ),
                (
                    "- Threshold pass share for `monetary -> i`: `NA`"
                    if target_summary.get("pass_draw_share") is None
                    else f"- Threshold pass share for `monetary -> i`: `{float(target_summary['pass_draw_share']):.3f}`"
                ),
                (
                    "- Most frequent owner of `i`: `NA`"
                    if top_owner is None
                    else f"- Most frequent owner of `i`: `{top_owner['shock_name']}` with draw share `{float(top_owner['owner_draw_share']):.3f}`"
                ),
                f"- Compact table: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_tables['monetary_identification_table'])}`",
            ]
        )

    lines.extend(
        [
            "",
            "## Conclusion Scaffold",
            "- The single-run regime comparison remains the headline result surface.",
            "- Run-level FX provenance is read from persisted run metadata rather than re-derived ad hoc.",
            "- Warning and caveat blocks are preserved explicitly rather than inferred from markdown summaries.",
            "- The appendix and machine-readable manifest should be treated as the audit trail for supporting diagnostics.",
        ]
    )
    return "\n".join(lines) + "\n"


def render_final_appendix(
    *,
    run_id: str,
    run_dir: Path,
    exchange_rate_provenance: Mapping[str, Any],
    phase4_diagnostics: Mapping[str, Any],
    phase6_results: Mapping[str, Any],
    phase7_results: Mapping[str, Any],
    phase8_results: Mapping[str, Any],
    phase9_results: Mapping[str, Any] | None,
    report_tables: Mapping[str, Path],
    report_figures: Mapping[str, Path],
    warning_blocks: Mapping[str, Mapping[str, Any]],
    phase10_manifest_path: Path,
    monetary_identification_diagnosis: Mapping[str, Any] | None = None,
) -> str:
    """Render the diagnostic Phase 10 appendix markdown."""
    artifact_references = [
        f"- Manifest: `{_relative_to_run_dir(run_dir=run_dir, target_path=phase10_manifest_path)}`",
        f"- IRF diagnostics table: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_tables['irf_diagnostics_table'])}`",
        f"- ERPT table: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_tables['erpt_table'])}`",
        f"- Persistence table: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_tables['persistence_table'])}`",
        f"- Extension summary table: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_tables['extension_summary_table'])}`",
        f"- Extension table: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_tables['extension_table'])}`",
        f"- Robustness table: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_tables['robustness_table'])}`",
        f"- Monetary-identification table: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_tables['monetary_identification_table'])}`",
        f"- IRF headline figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['irf_profiles'])}`",
        f"- IRF FX shock figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['irf_fx_profiles'])}`",
        f"- IRF supply shock figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['irf_supply_profiles'])}`",
        f"- IRF monetary shock figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['irf_monetary_profiles'])}`",
        f"- IRF demand shock figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['irf_demand_profiles'])}`",
        f"- ERPT figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['erpt_horizon_profiles'])}`",
        f"- Persistence figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['persistence_comparison'])}`",
        f"- Extension figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['extension_comparison'])}`",
    ]
    if "brent_erpt_table" in report_tables:
        artifact_references.extend(
            [
                f"- Brent ERPT table: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_tables['brent_erpt_table'])}`",
                f"- Brent ERPT figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['brent_erpt_horizon_profiles'])}`",
                f"- Brent FX shock figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['brent_irf_fx_profiles'])}`",
                f"- Brent supply shock figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['brent_irf_supply_profiles'])}`",
                f"- Brent monetary shock figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['brent_irf_monetary_profiles'])}`",
                f"- Brent demand shock figure: `{_relative_to_run_dir(run_dir=run_dir, target_path=report_figures['brent_irf_demand_profiles'])}`",
            ]
        )

    lines = [
        "# Final Appendix",
        "",
        "This appendix records diagnostic and warning surfaces from the authoritative machine-readable artifacts.",
        "",
        "## Run Surface",
        f"- Run id: `{run_id}`",
        f"- Exchange-rate variant: `{exchange_rate_provenance['exchange_rate_variant']}`",
        f"- Exchange-rate source: `{exchange_rate_provenance['exchange_rate_source_column']}`",
        f"- Exchange-rate formula: `{exchange_rate_provenance['exchange_rate_formula']}`",
        (
            "- Positive-`ex` interpretation: "
            f"{exchange_rate_provenance['exchange_rate_positive_direction']}"
        ),
        f"- Phase 4 surface count: `{len(phase4_diagnostics['surfaces'])}`",
        f"- Phase 6 warning count: `{len(phase6_results['warnings'])}`",
        f"- Phase 7 warning count: `{len(phase7_results['warnings'])}`",
        f"- Phase 8 branch count: `{len(phase8_results['branch_results'])}`",
        f"- Phase 9 available: `{str(phase9_results is not None).lower()}`",
        "",
        "## ERPT Warning Rows",
    ]
    lines.extend(
        _format_warning_rows(
            warning_rows=list(warning_blocks["baseline_erpt"]["warning_rows"]),
            fields=["warning_code", "regime", "horizon", "affected_draws", "valid_draws_share"],
        )
    )
    lines.extend(["", "## Persistence Warning Rows"])
    lines.extend(
        _format_warning_rows(
            warning_rows=list(warning_blocks["baseline_persistence"]["warning_rows"]),
            fields=["warning_code", "regime", "metric_type", "affected_draws", "valid_draws_share"],
        )
    )
    lines.extend(["", "## Extension Warning Rows"])
    lines.extend(
        _format_warning_rows(
            warning_rows=list(warning_blocks["extension"]["warning_rows"]),
            fields=["warning_code", "anchor_id", "horizon", "affected_draws", "valid_draws_share"],
        )
    )
    if warning_blocks["extension"]["caveats"]:
        lines.extend(["", "## Extension Caveats"])
        for caveat in warning_blocks["extension"]["caveats"]:
            lines.append(f"- {caveat}")

    lines.extend(["", "## Robustness Caveats"])
    if warning_blocks["robustness"]["caveats"]:
        for caveat in warning_blocks["robustness"]["caveats"]:
            lines.append(f"- {caveat}")
    else:
        lines.append("- None.")

    lines.extend(["", "## Brent Caveats"])
    if warning_blocks["brent"]["caveats"]:
        for caveat in warning_blocks["brent"]["caveats"]:
            lines.append(f"- {caveat}")
    else:
        lines.append("- None.")

    lines.extend(["", "## Monetary Identification Diagnosis"])
    if monetary_identification_diagnosis is None:
        lines.append("- Monetary identification diagnosis is unavailable.")
    else:
        lines.append(
            f"- Accepted structural draws: `{monetary_identification_diagnosis['accepted_structural_draw_count']}`"
        )
        target_summary = monetary_identification_diagnosis["monetary_to_i_summary"]
        lines.append(
            (
                "- Median `monetary -> i` FEVD share: `NA`"
                if target_summary.get("median_share") is None
                else (
                    "- Median `monetary -> i` FEVD share: "
                    f"`{float(target_summary['median_share']):.3f}` "
                    f"(16-84 interval `{float(target_summary['interval_lower']):.3f}` to "
                    f"`{float(target_summary['interval_upper']):.3f}`)"
                )
            )
        )
        lines.append(
            (
                "- Mean competitor gap in `i`: `NA`"
                if monetary_identification_diagnosis["monetary_failure_summary"].get("mean_competitor_gap")
                is None
                else f"- Mean competitor gap in `i`: `{float(monetary_identification_diagnosis['monetary_failure_summary']['mean_competitor_gap']):.3f}`"
            )
        )
        for row in monetary_identification_diagnosis["i_owner_distribution"]:
            lines.append(
                (
                    f"- Owner distribution `i`: `{row['shock_name']}` count `{row['owner_draw_count']}`, share `NA`"
                    if row.get("owner_draw_share") is None
                    else f"- Owner distribution `i`: `{row['shock_name']}` count `{row['owner_draw_count']}`, share `{float(row['owner_draw_share']):.3f}`"
                )
            )
        for variable_name, row in monetary_identification_diagnosis[
            "monetary_cross_loading_summary"
        ].items():
            lines.append(
                (
                    f"- Monetary cross-loading `{variable_name}` median share: `NA`"
                    if row.get("median_share") is None
                    else f"- Monetary cross-loading `{variable_name}` median share: `{float(row['median_share']):.3f}`"
                )
            )
        for flag_name, flag_value in monetary_identification_diagnosis[
            "interpretation_flags"
        ].items():
            lines.append(f"- Interpretation flag `{flag_name}`: `{str(bool(flag_value)).lower()}`")

    lines.extend(["", "## Artifact References"])
    lines.extend(artifact_references)
    return "\n".join(lines) + "\n"
