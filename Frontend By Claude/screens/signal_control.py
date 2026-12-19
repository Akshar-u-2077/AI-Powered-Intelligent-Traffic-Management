"""Screen 2: AI Signal Control — Controller Decision Logic & AI Explanation Layer."""

from __future__ import annotations

from typing import Tuple

import streamlit as st

from src.config import AppSettings
from src.schemas import ControlStrategy, JunctionTelemetry, SignalPhase, SimulationResult, StepTelemetry
from components.analyst import render_analyst_panel


def _active_strategy_name(res: SimulationResult) -> str:
    if res.strategy == ControlStrategy.FIXED_TIME:
        return "Fixed-Time"
    if res.config.controller.enable_coordination:
        return "Coordinated Adaptive"
    return "Adaptive"


def _compute_phase_span_sec(
    result: SimulationResult,
    step_idx: int,
    junction_id: str,
) -> int:
    """Measure the actual contiguous duration (seconds) of the active phase around step_idx."""
    records = result.telemetry
    if not records:
        return 0
    target_phase = (
        records[step_idx].junction_a.active_phase
        if junction_id == "J_A"
        else records[step_idx].junction_b.active_phase
    )
    start = step_idx
    while start > 0:
        prev_p = (
            records[start - 1].junction_a.active_phase
            if junction_id == "J_A"
            else records[start - 1].junction_b.active_phase
        )
        if prev_p != target_phase:
            break
        start -= 1

    end = step_idx
    while end + 1 < len(records):
        next_p = (
            records[end + 1].junction_a.active_phase
            if junction_id == "J_A"
            else records[end + 1].junction_b.active_phase
        )
        if next_p != target_phase:
            break
        end += 1

    return (end - start) + 1


def _explain_controller_decision(
    result: SimulationResult,
    snapshot: StepTelemetry,
    junction_id: str,
    phase_span_sec: int,
) -> Tuple[str, str, str, str]:
    """Return (green_direction, green_duration_text, reason, coordination_summary)."""
    j_state: JunctionTelemetry = (
        snapshot.junction_a if junction_id == "J_A" else snapshot.junction_b
    )
    cfg = result.config.controller
    phase = j_state.active_phase
    ns_q = j_state.ns_metrics.queue_length
    ew_q = j_state.ew_metrics.queue_length
    ns_w = j_state.ns_metrics.waiting_time_sec
    ew_w = j_state.ew_metrics.waiting_time_sec
    occ = snapshot.connecting_road_occupancy

    if phase == SignalPhase.NS_GREEN:
        direction = "North-South (Green)"
    elif phase == SignalPhase.EW_GREEN:
        direction = "East-West (Green)"
    elif phase == SignalPhase.NS_YELLOW:
        direction = "North-South Clearance (Yellow)"
    else:
        direction = "East-West Clearance (Yellow)"

    if result.strategy == ControlStrategy.FIXED_TIME:
        dur_text = f"{phase_span_sec}s (Fixed schedule: {cfg.fixed_ns_green_sec}s NS / {cfg.fixed_ew_green_sec}s EW)"
        reason = (
            f"Fixed-Time controller follows a rigid {cfg.fixed_ns_green_sec + cfg.fixed_ew_green_sec + 2 * cfg.yellow_sec}s "
            f"cycle regardless of approach queues (NS Q={ns_q}, EW Q={ew_q})."
        )
        coord = "Coordination inactive under Fixed-Time baseline."
        return direction, dur_text, reason, coord

    dur_text = f"{phase_span_sec}s actual phase window (bounds: {cfg.adaptive_min_green_sec}s–{cfg.adaptive_max_green_sec}s)"

    if phase in (SignalPhase.NS_YELLOW, SignalPhase.EW_YELLOW):
        reason = f"Mandatory {cfg.yellow_sec}s yellow clearance interval before transitioning green."
    elif snapshot.coordination_gating_active and junction_id == "J_A":
        reason = (
            f"Downstream connecting-road occupancy ({occ * 100:.1f}%) reached the "
            f"{cfg.downstream_congestion_threshold * 100:.0f}% threshold; J_A restricts Eastbound releases toward J_B."
        )
    elif j_state.phase_elapsed_sec < cfg.adaptive_min_green_sec:
        reason = (
            f"Minimum green ({cfg.adaptive_min_green_sec}s) enforced to maintain intersection stability "
            f"(NS Q={ns_q}, EW Q={ew_q})."
        )
    else:
        lead = "North-South" if (ns_q + 0.1 * ns_w) >= (ew_q + 0.1 * ew_w) else "East-West"
        reason = (
            f"{lead} demand score leads (NS: Q={ns_q}, Wait={ns_w:.1f}s vs. "
            f"EW: Q={ew_q}, Wait={ew_w:.1f}s); anti-starvation limit {cfg.starvation_limit_sec}s."
        )

    if not cfg.enable_coordination:
        coord = "Inter-junction coordination is disabled."
    elif snapshot.coordination_gating_active:
        coord = (
            f"GATING ACTIVE — Connecting road at {occ * 100:.1f}% "
            f"(>= {cfg.downstream_congestion_threshold * 100:.0f}% threshold); J_A holds Eastbound releases."
        )
    else:
        coord = (
            f"Normal corridor flow — Connecting road at {occ * 100:.1f}% "
            f"(< {cfg.downstream_congestion_threshold * 100:.0f}% threshold)."
        )

    return direction, dur_text, reason, coord


def render_signal_control_screen(settings: AppSettings) -> None:
    """Render Screen 2: AI Signal Control & Grounded Explanation Layer."""
    st.title("AI Signal Control")
    st.caption(
        "Transparent view of active signal decisions and inter-junction coordination, "
        "distinct from the OpenAI natural-language explanation layer."
    )

    active_result = st.session_state.get("active_result")
    comparison = st.session_state.get("comparison")

    if active_result is None or not active_result.telemetry:
        st.info("No active traffic optimization data yet. Click Optimize Traffic Flow on Screen 1 first.")
        render_analyst_panel(settings, active_result, comparison)
        return

    records = active_result.telemetry
    strategy_name = _active_strategy_name(active_result)

    top_c1, top_c2, top_c3 = st.columns([1.4, 1, 2.2])
    with top_c1:
        st.metric("Active Control Strategy", strategy_name)
    with top_c2:
        junction_id = st.selectbox("Inspect Junction", options=["J_A", "J_B"], index=0)
    with top_c3:
        step_idx = st.slider(
            "Observation Timestamp (s)",
            min_value=0,
            max_value=len(records) - 1,
            value=min(st.session_state.get("sim_step_idx", len(records) - 1), len(records) - 1),
            key="ctrl_step_slider",
        )

    snapshot = records[step_idx]
    j_state = snapshot.junction_a if junction_id == "J_A" else snapshot.junction_b
    span_sec = _compute_phase_span_sec(active_result, step_idx, junction_id)
    direction, dur_text, reason, coord = _explain_controller_decision(
        active_result, snapshot, junction_id, span_sec
    )

    col_cond, col_dec = st.columns(2)
    with col_cond:
        with st.container(border=True):
            st.markdown("#### Current Traffic Conditions")
            m1, m2 = st.columns(2)
            with m1:
                st.metric("North-South Queue", f"{j_state.ns_metrics.queue_length} veh")
                st.metric("NS Waiting Time", f"{j_state.ns_metrics.waiting_time_sec:.1f} s")
            with m2:
                st.metric("East-West Queue", f"{j_state.ew_metrics.queue_length} veh")
                st.metric("EW Waiting Time", f"{j_state.ew_metrics.waiting_time_sec:.1f} s")
            st.caption(
                f"Corridor Connecting-Road Occupancy: **{snapshot.connecting_road_occupancy * 100:.1f}%**"
            )

    with col_dec:
        with st.container(border=True):
            st.markdown("#### Signal Controller Decision (Algorithmic)")
            st.markdown(f"**Direction Receiving Green:** {direction}")
            st.markdown(f"**Selected Green / Phase Duration:** {dur_text}")
            st.markdown(f"**Why This Decision:** {reason}")
            st.markdown(f"**Inter-Junction Coordination (`J_A` ↔ `J_B`):** {coord}")

    if active_result.coordination_events:
        with st.expander(
            f"Coordination Event Log ({len(active_result.coordination_events)} events)",
            expanded=False,
        ):
            st.dataframe(
                [
                    {
                        "Time (s)": ev.step,
                        "Action": ev.action,
                        "Occupancy": f"{ev.connecting_road_occupancy * 100:.1f}%",
                        "Reason": ev.reason,
                    }
                    for ev in active_result.coordination_events
                ],
                width="stretch",
                hide_index=True,
            )

    st.divider()
    render_analyst_panel(settings, active_result, comparison)
