"""Screen 3: Before vs. After Impact — Strategy Comparison & Report Export."""

from __future__ import annotations

import csv
import io
from typing import Dict, List

import streamlit as st

from src.analytics import compare_strategies, telemetry_to_dataframe
from src.config import AppSettings
from src.demand_generator import get_preset_arrival_rates
from src.optimization_engine import compare_all_optimization_modes
from src.schemas import ScenarioPreset, SimulationResult
from components.charts import render_results_charts
from components.kpis import render_essential_kpis


def _build_comparison_table(strategy_results: Dict[str, SimulationResult]) -> List[dict]:
    baseline = strategy_results.get("Fixed-Time")
    rows: List[dict] = []
    for label, res in strategy_results.items():
        m = res.metrics
        wait_imp = "Baseline"
        queue_imp = "Baseline"
        travel_imp = "Baseline"
        if baseline is not None and label != "Fixed-Time":
            cmp = compare_strategies(baseline.metrics, m)
            wait_imp = f"{cmp.waiting_time_reduction_pct:+.2f}%"
            queue_imp = f"{cmp.queue_length_reduction_pct:+.2f}%"
            travel_imp = f"{cmp.travel_time_reduction_pct:+.2f}%"

        rows.append(
            {
                "Control Strategy": label,
                "Avg Wait (s)": round(m.avg_waiting_time_sec, 2),
                "Wait Reduction": wait_imp,
                "Avg Queue (veh)": round(m.avg_queue_length, 2),
                "Queue Reduction": queue_imp,
                "Vehicles Cleared": f"{m.total_vehicles_completed}/{m.total_vehicles_spawned}",
                "Avg Travel Time (s)": round(m.avg_travel_time_sec, 2),
                "Travel Time Reduction": travel_imp,
                "Gating Events": m.coordination_events_count,
            }
        )
    return rows


def render_performance_screen(settings: AppSettings) -> None:
    """Render Screen 3: Before vs. After optimization comparison & exports."""
    st.title("Before vs. After Optimization Impact")
    st.caption(
        "Compare traditional Fixed-Time signals against AI Adaptive and Coordinated Congestion Control."
    )

    active_result = st.session_state.get("active_result")
    comparison = st.session_state.get("comparison")
    strategy_results: Dict[str, SimulationResult] = st.session_state.get("strategy_results", {})

    if not strategy_results:
        with st.container(border=True):
            st.write("Run a quick comparison across all three strategies on Asymmetric Cross-Traffic:")
            if st.button("Compare Traditional vs. AI Optimization", type="primary"):
                bundle = compare_all_optimization_modes(
                    arrival_rates_vph=get_preset_arrival_rates(ScenarioPreset.ASYMMETRIC),
                    horizon_sec=300,
                    congestion_threshold=settings.default_congestion_threshold,
                    preset=ScenarioPreset.ASYMMETRIC,
                )
                st.session_state["strategy_results"] = bundle["results"]
                st.session_state["active_result"] = bundle["results"]["Coordinated Adaptive"]
                st.session_state["comparison"] = bundle["comparison"]
                st.rerun()

    render_essential_kpis(active_result, comparison)

    if strategy_results:
        st.markdown("#### Strategy Performance Comparison")
        st.dataframe(_build_comparison_table(strategy_results), width="stretch", hide_index=True)
        render_results_charts(strategy_results)

    with st.expander("Export Report & Data", expanded=False):
        if active_result is None:
            st.caption("Run optimization on Screen 1 to enable CSV and JSON exports.")
        else:
            stem = f"{active_result.strategy.value}_{active_result.config.scenario.preset.value}"
            df = telemetry_to_dataframe(active_result.telemetry)
            e1, e2, e3 = st.columns(3)
            with e1:
                st.download_button(
                    "Download Metrics (CSV)",
                    data=df.to_csv(index=False).encode("utf-8"),
                    file_name=f"{stem}_timeline.csv",
                    mime="text/csv",
                    width="stretch",
                )
            with e2:
                st.download_button(
                    "Download Summary (JSON)",
                    data=active_result.metrics.model_dump_json(indent=2).encode("utf-8"),
                    file_name=f"{stem}_summary.json",
                    mime="application/json",
                    width="stretch",
                )
            with e3:
                if strategy_results:
                    rows = _build_comparison_table(strategy_results)
                    buf = io.StringIO()
                    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
                    writer.writeheader()
                    writer.writerows(rows)
                    st.download_button(
                        "Download Comparison (CSV)",
                        data=buf.getvalue().encode("utf-8"),
                        file_name=f"{stem}_comparison.csv",
                        mime="text/csv",
                        width="stretch",
                    )
