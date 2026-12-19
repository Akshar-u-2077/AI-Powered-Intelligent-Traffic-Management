"""Export and Reporting component for CSV, JSON, and Markdown downloads."""

from __future__ import annotations

import csv
import io
from typing import Dict, Optional

import streamlit as st

from src.analytics import telemetry_to_dataframe
from src.schemas import AIExplanationResponse, SimulationResult
from ui.components.comparison import build_comparison_rows


def _build_markdown_report(
    active_result: SimulationResult,
    strategy_results: Optional[Dict[str, SimulationResult]],
    ai_analysis: Optional[AIExplanationResponse],
) -> str:
    """Build a report-ready Markdown summary grounded in measured telemetry."""
    m = active_result.metrics
    lines = [
        "# AI Traffic Intelligence — Simulation Report",
        "",
        f"- **Scenario:** `{active_result.config.scenario.preset.value}`",
        f"- **Duration:** `{active_result.config.duration_sec}s`",
        f"- **Random Seed:** `{active_result.config.random_seed}`",
        f"- **Active Strategy:** `{m.strategy.value}` (Coordination: `{active_result.config.controller.enable_coordination}`)",
        "",
        "## Active Run KPIs",
        "",
        "| Metric | Value |",
        "| :--- | :--- |",
        f"| Total Vehicles Spawned | {m.total_vehicles_spawned} |",
        f"| Vehicles Completed | {m.total_vehicles_completed} |",
        f"| Average Waiting Time | {m.avg_waiting_time_sec:.3f} s |",
        f"| Max Step Avg Waiting Time | {m.max_waiting_time_sec:.3f} s |",
        f"| Average Queue Length | {m.avg_queue_length:.3f} veh |",
        f"| Peak Queue Length | {m.peak_queue_length} veh |",
        f"| Average Travel Time | {m.avg_travel_time_sec:.3f} s |",
        f"| Average Speed | {m.avg_speed_mps:.3f} m/s |",
        f"| Coordination Gating Events | {m.coordination_events_count} |",
        "",
    ]

    if strategy_results and len(strategy_results) > 1:
        rows = build_comparison_rows(strategy_results)
        headers = list(rows[0].keys())
        lines.append("## Strategy Comparison")
        lines.append("")
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
        for row in rows:
            lines.append("| " + " | ".join(str(row[h]) for h in headers) + " |")
        lines.append("")

    if ai_analysis is not None:
        lines.append("## AI Traffic Analyst Summary")
        lines.append("")
        lines.append(f"*Engine: {ai_analysis.model_used}*")
        lines.append("")
        lines.append(ai_analysis.summary)
        if ai_analysis.congestion_root_causes:
            lines.append("")
            lines.append("### Congestion Root Causes")
            for c in ai_analysis.congestion_root_causes:
                lines.append(f"- {c}")
        if ai_analysis.recommendations:
            lines.append("")
            lines.append("### Recommendations")
            for r in ai_analysis.recommendations:
                lines.append(f"- {r}")

    return "\n".join(lines)


def render_export_panel(
    active_result: Optional[SimulationResult],
    strategy_results: Optional[Dict[str, SimulationResult]] = None,
    ai_analysis: Optional[AIExplanationResponse] = None,
) -> None:
    """Render download buttons for telemetry CSV, metrics JSON, comparison CSV, and Markdown report."""
    st.subheader("Export & Reporting")

    if active_result is None:
        st.info("Run or load a simulation to export telemetry CSV, summary JSON, or Markdown reports.")
        return

    stem = (
        f"{active_result.strategy.value}_"
        f"{active_result.config.scenario.preset.value}_"
        f"seed{active_result.config.random_seed}"
    )

    df = telemetry_to_dataframe(active_result.telemetry)
    telemetry_csv = df.to_csv(index=False).encode("utf-8")
    metrics_json = active_result.metrics.model_dump_json(indent=2).encode("utf-8")
    report_md = _build_markdown_report(active_result, strategy_results, ai_analysis).encode("utf-8")

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.download_button(
            "Download Telemetry (CSV)",
            data=telemetry_csv,
            file_name=f"{stem}_telemetry.csv",
            mime="text/csv",
            width="stretch",
        )
    with c2:
        st.download_button(
            "Download Summary (JSON)",
            data=metrics_json,
            file_name=f"{stem}_metrics.json",
            mime="application/json",
            width="stretch",
        )
    with c3:
        if strategy_results and len(strategy_results) > 1:
            rows = build_comparison_rows(strategy_results)
            buf = io.StringIO()
            writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
            st.download_button(
                "Download Comparison (CSV)",
                data=buf.getvalue().encode("utf-8"),
                file_name=f"{active_result.config.scenario.preset.value}_comparison.csv",
                mime="text/csv",
                width="stretch",
            )
        else:
            st.button("Download Comparison (CSV)", disabled=True, width="stretch")
    with c4:
        st.download_button(
            "Download Report (Markdown)",
            data=report_md,
            file_name=f"{stem}_report.md",
            mime="text/markdown",
            width="stretch",
        )
