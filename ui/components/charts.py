"""Performance Analytics Plotly charts component."""

from __future__ import annotations

from typing import Dict, Optional

import plotly.graph_objects as go
import streamlit as st

from src.analytics import telemetry_to_records
from src.schemas import SimulationResult

_PHASE_TO_NUMERIC = {
    "ns_green": 3,
    "ns_yellow": 2,
    "ew_green": 1,
    "ew_yellow": 0,
}

_STRATEGY_COLORS = {
    "Fixed-Time": "#DC2626",
    "Adaptive": "#2563EB",
    "Coordinated Adaptive": "#0D9488",
}


def _apply_chart_theme(fig: go.Figure, dark_mode: bool, height: int = 290) -> None:
    """Apply consistent SaaS chart styling."""
    bg = "#0F172A" if dark_mode else "#FFFFFF"
    fg = "#F8FAFC" if dark_mode else "#0F172A"
    grid = "#1E293B" if dark_mode else "#E2E8F0"
    fig.update_layout(
        height=height,
        paper_bgcolor=bg,
        plot_bgcolor=bg,
        font=dict(color=fg),
        hovermode="x unified",
        margin=dict(l=40, r=20, t=42, b=36),
        xaxis=dict(gridcolor=grid),
        yaxis=dict(gridcolor=grid),
    )


def render_analytics_charts(
    active_result: Optional[SimulationResult],
    strategy_results: Optional[Dict[str, SimulationResult]] = None,
    congestion_threshold: float = 0.75,
    dark_mode: bool = False,
) -> None:
    """Render all 7 interactive Plotly analytics charts from actual telemetry."""
    st.subheader("Performance Analytics")

    if active_result is None or not active_result.telemetry:
        st.info("Run a simulation or load a saved run to populate performance graphs.")
        return

    all_rows = telemetry_to_records(active_result.telemetry)
    max_step = all_rows[-1]["step"]

    f_col1, f_col2 = st.columns([2, 1])
    with f_col1:
        step_range = (
            st.slider(
                "Time Window Filter (s)",
                min_value=0,
                max_value=max_step,
                value=(0, max_step),
                key="analytics_step_window",
            )
            if max_step > 0
            else (0, 0)
        )
    with f_col2:
        junction_filter = st.selectbox(
            "Intersection Focus",
            options=["Both (J_A & J_B)", "Junction A (J_A)", "Junction B (J_B)"],
            key="analytics_junction_filter",
        )

    rows = [r for r in all_rows if step_range[0] <= r["step"] <= step_range[1]]
    if not rows:
        st.warning("No telemetry steps in selected time window.")
        return

    steps = [r["step"] for r in rows]

    # Compute per-step average waiting time per active vehicle
    avg_wait_series = []
    for r in rows:
        vehs = max(r["total_vehicle_count"], 1)
        avg_wait_series.append(round(r["total_waiting_time_sec"] / vehs, 3))

    c1, c2 = st.columns(2)
    with c1:
        # 1. Queue length over time
        fig_q = go.Figure()
        if strategy_results and len(strategy_results) > 1:
            for label, res in strategy_results.items():
                s_rows = [
                    r
                    for r in telemetry_to_records(res.telemetry)
                    if step_range[0] <= r["step"] <= step_range[1]
                ]
                fig_q.add_trace(
                    go.Scatter(
                        x=[r["step"] for r in s_rows],
                        y=[r["total_queue"] for r in s_rows],
                        mode="lines",
                        name=label,
                        line=dict(color=_STRATEGY_COLORS.get(label, "#2563EB"), width=2),
                    )
                )
        else:
            fig_q.add_trace(
                go.Scatter(
                    x=steps,
                    y=[r["total_queue"] for r in rows],
                    mode="lines",
                    name="Total Queue",
                    line=dict(color="#2563EB", width=2),
                )
            )
        fig_q.update_layout(
            title="1. Queue Length Over Time",
            xaxis_title="Step (s)",
            yaxis_title="Vehicles Queued",
        )
        _apply_chart_theme(fig_q, dark_mode)
        st.plotly_chart(fig_q, width="stretch")

    with c2:
        # 2. Average waiting time over time
        fig_w = go.Figure()
        fig_w.add_trace(
            go.Scatter(
                x=steps,
                y=avg_wait_series,
                mode="lines",
                name="Avg Wait / Vehicle (s)",
                line=dict(color="#D97706", width=2),
            )
        )
        fig_w.update_layout(
            title="2. Average Waiting Time Over Time",
            xaxis_title="Step (s)",
            yaxis_title="Seconds / Vehicle",
        )
        _apply_chart_theme(fig_w, dark_mode)
        st.plotly_chart(fig_w, width="stretch")

    c3, c4 = st.columns(2)
    with c3:
        # 3. Vehicle throughput
        fig_t = go.Figure()
        fig_t.add_trace(
            go.Scatter(
                x=steps,
                y=[r["throughput_cumulative"] for r in rows],
                mode="lines",
                name="Cumulative Throughput",
                line=dict(color="#0D9488", width=2),
            )
        )
        fig_t.update_layout(
            title="3. Vehicle Throughput Over Time",
            xaxis_title="Step (s)",
            yaxis_title="Completed Trips",
        )
        _apply_chart_theme(fig_t, dark_mode)
        st.plotly_chart(fig_t, width="stretch")

    with c4:
        # 4. Average speed
        fig_spd = go.Figure()
        fig_spd.add_trace(
            go.Scatter(
                x=steps,
                y=[r["avg_network_speed_mps"] for r in rows],
                mode="lines",
                name="Avg Network Speed (m/s)",
                line=dict(color="#2563EB", width=2),
            )
        )
        fig_spd.update_layout(
            title="4. Average Network Speed Over Time",
            xaxis_title="Step (s)",
            yaxis_title="Speed (m/s)",
        )
        _apply_chart_theme(fig_spd, dark_mode)
        st.plotly_chart(fig_spd, width="stretch")

    c5, c6 = st.columns(2)
    with c5:
        # 5. Intersection-wise congestion
        fig_int = go.Figure()
        if junction_filter in ("Both (J_A & J_B)", "Junction A (J_A)"):
            fig_int.add_trace(
                go.Scatter(
                    x=steps,
                    y=[r["ja_queue_total"] for r in rows],
                    mode="lines",
                    name="Junction A Queue",
                    line=dict(color="#2563EB", width=2),
                )
            )
        if junction_filter in ("Both (J_A & J_B)", "Junction B (J_B)"):
            fig_int.add_trace(
                go.Scatter(
                    x=steps,
                    y=[r["jb_queue_total"] for r in rows],
                    mode="lines",
                    name="Junction B Queue",
                    line=dict(color="#0D9488", width=2),
                )
            )
        fig_int.update_layout(
            title="5. Intersection-Wise Congestion",
            xaxis_title="Step (s)",
            yaxis_title="Queued Vehicles",
        )
        _apply_chart_theme(fig_int, dark_mode)
        st.plotly_chart(fig_int, width="stretch")

    with c6:
        # 7. Connecting-road occupancy
        fig_occ = go.Figure()
        fig_occ.add_trace(
            go.Scatter(
                x=steps,
                y=[r["connecting_road_occupancy"] * 100.0 for r in rows],
                mode="lines",
                name="Connecting Road Occupancy (%)",
                line=dict(color="#3B82F6", width=2),
            )
        )
        fig_occ.add_hline(
            y=congestion_threshold * 100.0,
            line_dash="dash",
            line_color="#DC2626",
            annotation_text=f"Threshold ({congestion_threshold * 100:.0f}%)",
        )
        fig_occ.update_layout(
            title="7. Connecting-Road Occupancy (A ↔ B)",
            xaxis_title="Step (s)",
            yaxis_title="Occupancy (%)",
            yaxis=dict(range=[0, 105]),
        )
        _apply_chart_theme(fig_occ, dark_mode)
        st.plotly_chart(fig_occ, width="stretch")

    # 6. Traffic signal phase timelines
    fig_phase = go.Figure()
    if junction_filter in ("Both (J_A & J_B)", "Junction A (J_A)"):
        fig_phase.add_trace(
            go.Scatter(
                x=steps,
                y=[_PHASE_TO_NUMERIC[r["ja_phase"]] for r in rows],
                mode="lines",
                line_shape="hv",
                name="Junction A Phase",
                line=dict(color="#2563EB", width=2),
            )
        )
    if junction_filter in ("Both (J_A & J_B)", "Junction B (J_B)"):
        fig_phase.add_trace(
            go.Scatter(
                x=steps,
                y=[_PHASE_TO_NUMERIC[r["jb_phase"]] for r in rows],
                mode="lines",
                line_shape="hv",
                name="Junction B Phase",
                line=dict(color="#0D9488", width=2, dash="dot"),
            )
        )
    fig_phase.update_layout(
        title="6. Traffic Signal Phase Timelines",
        xaxis_title="Step (s)",
        yaxis=dict(
            tickmode="array",
            tickvals=[0, 1, 2, 3],
            ticktext=["EW Yellow", "EW Green", "NS Yellow", "NS Green"],
        ),
    )
    _apply_chart_theme(fig_phase, dark_mode, height=250)
    st.plotly_chart(fig_phase, width="stretch")
