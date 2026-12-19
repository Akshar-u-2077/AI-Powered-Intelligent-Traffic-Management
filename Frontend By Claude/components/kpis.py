"""Essential 4-KPI summary cards component."""

from __future__ import annotations

from typing import Optional

import streamlit as st

from src.schemas import SimulationResult, StrategyComparison


def render_essential_kpis(
    active_result: Optional[SimulationResult],
    comparison: Optional[StrategyComparison] = None,
) -> None:
    """Render only the 4 essential metrics from actual simulation results."""
    if active_result is None:
        st.info("No active simulation metrics yet. Run a simulation or comparison below.")
        return

    m = active_result.metrics
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric(
            "Average Waiting Time",
            f"{m.avg_waiting_time_sec:.2f} s",
            delta=f"{comparison.waiting_time_reduction_pct:+.1f}% vs Fixed"
            if comparison
            else None,
        )
    with c2:
        st.metric(
            "Average Queue Length",
            f"{m.avg_queue_length:.2f} veh",
            delta=f"{comparison.queue_length_reduction_pct:+.1f}% vs Fixed"
            if comparison
            else None,
        )
    with c3:
        st.metric(
            "Vehicles Completed",
            f"{m.total_vehicles_completed} / {m.total_vehicles_spawned}",
            delta=f"{comparison.throughput_change_pct:+.1f}% vs Fixed"
            if comparison
            else None,
        )
    with c4:
        st.metric(
            "Average Travel Time",
            f"{m.avg_travel_time_sec:.2f} s",
            delta=f"{comparison.travel_time_reduction_pct:+.1f}% vs Fixed"
            if comparison
            else None,
        )
