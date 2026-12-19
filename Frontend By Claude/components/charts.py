"""Two focused Plotly charts for Results & Learning."""

from __future__ import annotations

from typing import Dict

import plotly.graph_objects as go
import streamlit as st

from src.analytics import telemetry_to_records
from src.schemas import SimulationResult

_STRATEGY_COLORS = {
    "Fixed-Time": "#B91C1C",
    "Adaptive": "#2F4F80",
    "Coordinated Adaptive": "#0F766E",
}


def render_results_charts(strategy_results: Dict[str, SimulationResult]) -> None:
    """Render at most two clear Plotly comparison charts from actual telemetry."""
    if not strategy_results:
        return

    c1, c2 = st.columns(2)

    with c1:
        fig_q = go.Figure()
        for label, res in strategy_results.items():
            rows = telemetry_to_records(res.telemetry)
            fig_q.add_trace(
                go.Scatter(
                    x=[r["step"] for r in rows],
                    y=[r["total_queue"] for r in rows],
                    mode="lines",
                    name=label,
                    line=dict(color=_STRATEGY_COLORS.get(label, "#2F4F80"), width=2),
                )
            )
        fig_q.update_layout(
            title="Queue Length Over Time",
            xaxis_title="Simulation Step (s)",
            yaxis_title="Total Queue (veh)",
            height=300,
            paper_bgcolor="#FFFFFF",
            plot_bgcolor="#FFFFFF",
            font=dict(color="#14213D"),
            margin=dict(l=40, r=16, t=40, b=36),
            hovermode="x unified",
        )
        st.plotly_chart(fig_q, width="stretch")

    with c2:
        fig_bar = go.Figure(
            data=[
                go.Bar(
                    name=label,
                    x=["Avg Wait (s)", "Avg Queue (veh)", "Avg Travel (s)"],
                    y=[
                        res.metrics.avg_waiting_time_sec,
                        res.metrics.avg_queue_length,
                        res.metrics.avg_travel_time_sec,
                    ],
                    marker_color=_STRATEGY_COLORS.get(label, "#2F4F80"),
                )
                for label, res in strategy_results.items()
            ]
        )
        fig_bar.update_layout(
            barmode="group",
            title="Strategy KPI Comparison",
            height=300,
            paper_bgcolor="#FFFFFF",
            plot_bgcolor="#FFFFFF",
            font=dict(color="#14213D"),
            margin=dict(l=40, r=16, t=40, b=36),
        )
        st.plotly_chart(fig_bar, width="stretch")
