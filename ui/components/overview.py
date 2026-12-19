"""Overview Dashboard component: simulation status, environment readiness, and KPI cards."""

from __future__ import annotations

from typing import Optional

import streamlit as st

from src.config import AppSettings, NETWORK_NET_FILE
from src.schemas import ControlStrategy, SimulationResult

_STATUS_STYLES = {
    "idle": ("#64748B", "#F1F5F9", "Idle — Ready to Simulate"),
    "running": ("#2563EB", "#EFF6FF", "Running SUMO Simulation..."),
    "completed": ("#0D9488", "#F0FDFA", "Completed"),
    "stopped": ("#D97706", "#FFFBEB", "Stopped by User"),
    "error": ("#DC2626", "#FEF2F2", "Execution Error"),
}


def strategy_display_label(result: Optional[SimulationResult]) -> str:
    """Return human-readable active strategy name including coordination mode."""
    if result is None:
        return "—"
    if result.strategy == ControlStrategy.FIXED_TIME:
        return "Fixed-Time"
    if result.config.controller.enable_coordination:
        return "Coordinated Adaptive"
    return "Adaptive"


def render_overview(
    settings: AppSettings,
    status: str,
    status_message: Optional[str],
    active_result: Optional[SimulationResult],
) -> None:
    """Display status banner, environment readiness, and 8 core KPI cards."""
    st.subheader("Overview Dashboard")

    fg, bg, default_label = _STATUS_STYLES.get(status, _STATUS_STYLES["idle"])
    label = status_message or default_label
    st.markdown(
        f"""
        <div style="background:{bg}; border:1px solid {fg}33; border-left:4px solid {fg};
                    padding:10px 14px; border-radius:8px; margin-bottom:12px;">
            <span style="color:{fg}; font-weight:600;">Simulation Status:</span>
            <span style="color:#0F172A;"> {label}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    net_compiled = NETWORK_NET_FILE.is_file() and NETWORK_NET_FILE.stat().st_size > 250
    env_c1, env_c2, env_c3, env_c4 = st.columns(4)
    with env_c1:
        st.caption(
            f"SUMO Engine: **{'Detected' if settings.is_sumo_available else 'Not Found'}**"
        )
    with env_c2:
        st.caption(
            f"Network: **{'Compiled' if net_compiled else 'Not Compiled'}**"
        )
    with env_c3:
        st.caption(
            f"AI Analyst: **{'OpenAI ' + settings.openai_model if settings.is_openai_configured else 'Rule-Based Fallback'}**"
        )
    with env_c4:
        st.caption(f"Active Strategy: **{strategy_display_label(active_result)}**")

    m = active_result.metrics if active_result is not None else None
    latest_step = (
        active_result.telemetry[-1]
        if active_result is not None and active_result.telemetry
        else None
    )
    avg_density_pct = (
        (
            sum(r.connecting_road_occupancy for r in active_result.telemetry)
            / len(active_result.telemetry)
            * 100.0
        )
        if active_result is not None and active_result.telemetry
        else 0.0
    )

    row1 = st.columns(4)
    with row1[0]:
        st.metric("Total Vehicles Simulated", f"{m.total_vehicles_spawned}" if m else "—")
    with row1[1]:
        st.metric("Vehicles Completed", f"{m.total_vehicles_completed}" if m else "—")
    with row1[2]:
        st.metric("Average Waiting Time", f"{m.avg_waiting_time_sec:.2f} s" if m else "—")
    with row1[3]:
        st.metric("Average Travel Time", f"{m.avg_travel_time_sec:.2f} s" if m else "—")

    row2 = st.columns(4)
    with row2[0]:
        st.metric("Average Speed", f"{m.avg_speed_mps:.2f} m/s" if m else "—")
    with row2[1]:
        if latest_step is not None:
            st.metric(
                "Current Traffic Density",
                f"{latest_step.connecting_road_occupancy * 100:.1f}%",
                delta=f"Avg {avg_density_pct:.1f}%",
                delta_color="off",
            )
        else:
            st.metric("Current Traffic Density", "—")
    with row2[2]:
        st.metric("Active Control Strategy", strategy_display_label(active_result))
    with row2[3]:
        st.metric(
            "Peak / Avg Queue",
            f"{m.peak_queue_length} / {m.avg_queue_length:.1f}" if m else "—",
        )
