"""3-Strategy Comparison table, winner summary, and grouped Plotly charts."""

from __future__ import annotations

from typing import Dict, Optional

import plotly.graph_objects as go
import streamlit as st

from src.analytics import compare_strategies
from src.schemas import SimulationResult, StrategyComparison


def build_comparison_rows(strategy_results: Dict[str, SimulationResult]) -> list[dict]:
    """Build tabular comparison rows across Fixed-Time, Adaptive, and Coordinated Adaptive."""
    baseline = strategy_results.get("Fixed-Time")
    rows = []
    for label, res in strategy_results.items():
        m = res.metrics
        wait_imp = "Baseline"
        queue_imp = "Baseline"
        tp_imp = "Baseline"
        if baseline is not None and label != "Fixed-Time":
            cmp = compare_strategies(baseline.metrics, m)
            wait_imp = f"{cmp.waiting_time_reduction_pct:+.2f}%"
            queue_imp = f"{cmp.queue_length_reduction_pct:+.2f}%"
            tp_imp = f"{cmp.throughput_change_pct:+.2f}%"

        rows.append(
            {
                "Strategy": label,
                "Spawned": m.total_vehicles_spawned,
                "Completed (Throughput)": m.total_vehicles_completed,
                "Avg Wait (s)": round(m.avg_waiting_time_sec, 3),
                "Wait Improvement": wait_imp,
                "Avg Queue (veh)": round(m.avg_queue_length, 3),
                "Peak Queue": m.peak_queue_length,
                "Queue Improvement": queue_imp,
                "Avg Travel Time (s)": round(m.avg_travel_time_sec, 2),
                "Avg Speed (m/s)": round(m.avg_speed_mps, 2),
                "Throughput Change": tp_imp,
                "Coord Events": m.coordination_events_count,
            }
        )
    return rows


def render_strategy_comparison(
    comparison: Optional[StrategyComparison],
    strategy_results: Optional[Dict[str, SimulationResult]] = None,
    dark_mode: bool = False,
) -> None:
    """Render 3-way strategy comparison cards, table, and grouped Plotly charts."""
    st.subheader("Strategy Comparison (Fixed-Time vs. Adaptive vs. Coordinated Adaptive)")

    results_map: Dict[str, SimulationResult] = dict(strategy_results or {})
    if not results_map and comparison is None:
        st.info(
            "Click **Compare All 3 Strategies** in the sidebar (or compare saved runs in History) "
            "to benchmark Fixed-Time, Adaptive, and Coordinated Adaptive on identical demand."
        )
        return

    if results_map:
        best_label = min(
            results_map.keys(),
            key=lambda lbl: (
                results_map[lbl].metrics.avg_waiting_time_sec,
                results_map[lbl].metrics.avg_queue_length,
            ),
        )
        best_m = results_map[best_label].metrics
        st.success(
            f"**Best Performing Strategy:** `{best_label}` — "
            f"Avg Wait `{best_m.avg_waiting_time_sec:.2f} s`, "
            f"Avg Queue `{best_m.avg_queue_length:.2f} veh`, "
            f"Throughput `{best_m.total_vehicles_completed}/{best_m.total_vehicles_spawned}`."
        )

    if comparison is not None:
        d1, d2, d3, d4 = st.columns(4)
        with d1:
            st.metric(
                "Wait Time Reduction",
                f"{comparison.candidate_metrics.avg_waiting_time_sec:.2f} s",
                delta=f"{comparison.waiting_time_reduction_pct:+.2f}%",
            )
        with d2:
            st.metric(
                "Queue Reduction",
                f"{comparison.candidate_metrics.avg_queue_length:.2f} veh",
                delta=f"{comparison.queue_length_reduction_pct:+.2f}%",
            )
        with d3:
            st.metric(
                "Throughput Change",
                f"{comparison.candidate_metrics.total_vehicles_completed} veh",
                delta=f"{comparison.throughput_change_pct:+.2f}%",
            )
        with d4:
            st.metric(
                "Travel Time Reduction",
                f"{comparison.candidate_metrics.avg_travel_time_sec:.2f} s",
                delta=f"{comparison.travel_time_reduction_pct:+.2f}%",
            )

    if results_map:
        table_rows = build_comparison_rows(results_map)
        st.dataframe(table_rows, width="stretch", hide_index=True)

        bg = "#0F172A" if dark_mode else "#FFFFFF"
        fg = "#F8FAFC" if dark_mode else "#0F172A"
        colors = {
            "Fixed-Time": "#DC2626",
            "Adaptive": "#2563EB",
            "Coordinated Adaptive": "#0D9488",
        }

        col1, col2 = st.columns(2)
        with col1:
            fig_w = go.Figure(
                data=[
                    go.Bar(
                        name=lbl,
                        x=["Avg Wait (s)", "Avg Queue (veh)"],
                        y=[
                            res.metrics.avg_waiting_time_sec,
                            res.metrics.avg_queue_length,
                        ],
                        marker_color=colors.get(lbl, "#2563EB"),
                    )
                    for lbl, res in results_map.items()
                ]
            )
            fig_w.update_layout(
                barmode="group",
                title="Waiting Time & Queue Comparison",
                height=300,
                paper_bgcolor=bg,
                plot_bgcolor=bg,
                font=dict(color=fg),
            )
            st.plotly_chart(fig_w, width="stretch")

        with col2:
            fig_t = go.Figure(
                data=[
                    go.Bar(
                        name=lbl,
                        x=["Avg Travel Time (s)", "Throughput (veh)"],
                        y=[
                            res.metrics.avg_travel_time_sec,
                            res.metrics.total_vehicles_completed,
                        ],
                        marker_color=colors.get(lbl, "#0D9488"),
                    )
                    for lbl, res in results_map.items()
                ]
            )
            fig_t.update_layout(
                barmode="group",
                title="Travel Time & Throughput Comparison",
                height=300,
                paper_bgcolor=bg,
                plot_bgcolor=bg,
                font=dict(color=fg),
            )
            st.plotly_chart(fig_t, width="stretch")
