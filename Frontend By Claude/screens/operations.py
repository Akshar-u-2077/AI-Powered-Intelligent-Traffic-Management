"""Screen 1: Traffic & Congestion Control — User-friendly optimization workspace."""

from __future__ import annotations

import streamlit as st

from src.config import AppSettings
from src.demand_generator import get_preset_arrival_rates
from src.optimization_engine import compare_all_optimization_modes, run_traffic_optimization
from src.schemas import ControlStrategy, ScenarioPreset
from components.corridor_svg import build_corridor_svg

TRAFFIC_CONDITIONS = {
    "Asymmetric Cross-Traffic (Heavy North-South)": ScenarioPreset.ASYMMETRIC,
    "Corridor Bottleneck (Heavy East-West Flow)": ScenarioPreset.CORRIDOR_SURGE,
    "Peak Rush Hour (All Approaches Heavy)": ScenarioPreset.PEAK_RUSH_HOUR,
    "Balanced Flow (Moderate Uniform Traffic)": ScenarioPreset.BALANCED,
    "Custom Traffic Load": ScenarioPreset.CUSTOM,
}

STRATEGY_CHOICES = (
    "Coordinated Adaptive (Recommended)",
    "Adaptive Signal Control",
    "Fixed-Time (Traditional Baseline)",
)


def _normalize_strategy_name(label: str) -> str:
    if "Fixed-Time" in label:
        return "Fixed-Time"
    if "Coordinated" in label:
        return "Coordinated Adaptive"
    return "Adaptive"


def render_operations_screen(settings: AppSettings) -> None:
    """Render Screen 1: Intuitive traffic input, congestion control, and corridor monitor."""
    st.title("AI Smart Traffic Optimization & Congestion Control")
    st.caption(
        "Dynamically balance intersection green times and prevent corridor gridlock across Junction A and Junction B."
    )

    with st.container(border=True):
        c1, c2, c3 = st.columns([2.2, 2, 1.3])
        with c1:
            cond_label = st.selectbox(
                "Select Traffic Condition",
                options=list(TRAFFIC_CONDITIONS.keys()),
                index=0,
            )
            preset = TRAFFIC_CONDITIONS[cond_label]
        with c2:
            strategy_choice = st.selectbox(
                "Optimization Strategy",
                options=list(STRATEGY_CHOICES),
                index=0,
            )
        with c3:
            congestion_pct = st.slider(
                "Congestion Limit (%)",
                min_value=40,
                max_value=90,
                value=int(settings.default_congestion_threshold * 100),
                step=5,
                help="Triggers upstream gating at Junction A when connecting road occupancy reaches this limit.",
            )

        rates = get_preset_arrival_rates(
            ScenarioPreset.ASYMMETRIC if preset == ScenarioPreset.CUSTOM else preset
        )
        if preset == ScenarioPreset.CUSTOM:
            sc1, sc2, sc3 = st.columns(3)
            with sc1:
                ns_load = st.slider("North-South Load (veh/hr)", 100, 1200, 650, 50)
            with sc2:
                ew_load = st.slider("East-West Corridor Load (veh/hr)", 100, 1200, 500, 50)
            with sc3:
                horizon_min = st.slider("Analysis Window (min)", 2, 15, 5, 1)
            rates = {
                "J_A_north": float(ns_load),
                "J_A_south": float(ns_load),
                "J_A_west": float(ew_load),
                "J_B_north": float(ns_load * 0.85),
                "J_B_south": float(ns_load * 0.85),
                "J_B_east": float(ew_load * 0.8),
            }
            horizon_sec = horizon_min * 60
        else:
            horizon_sec = 300

        b1, b2, b_pad = st.columns([1.8, 1, 3.2])
        with b1:
            optimize_clicked = st.button("Optimize Traffic Flow", type="primary", width="stretch")
        with b2:
            reset_clicked = st.button("Reset", width="stretch")

    if reset_clicked:
        st.session_state["active_result"] = None
        st.session_state["strategy_results"] = {}
        st.session_state["comparison"] = None
        st.session_state["sim_status"] = "idle"
        st.session_state["sim_message"] = "Ready — select a traffic condition and click Optimize Traffic Flow."
        st.session_state["ai_analysis"] = None
        st.session_state["ai_qa_answer"] = None
        st.rerun()

    if optimize_clicked:
        strat_key = _normalize_strategy_name(strategy_choice)
        threshold = congestion_pct / 100.0
        bundle = compare_all_optimization_modes(
            arrival_rates_vph=rates,
            horizon_sec=horizon_sec,
            congestion_threshold=threshold,
            preset=preset,
        )
        results = bundle["results"]
        active = results[strat_key]
        st.session_state["strategy_results"] = results
        st.session_state["active_result"] = active
        st.session_state["comparison"] = bundle["comparison"]
        st.session_state["sim_status"] = "optimized"
        st.session_state["sim_message"] = (
            f"{strat_key} active — Avg Wait: {active.metrics.avg_waiting_time_sec:.1f}s | "
            f"Avg Queue: {active.metrics.avg_queue_length:.1f} veh | "
            f"Vehicles Cleared: {active.metrics.total_vehicles_completed}/{active.metrics.total_vehicles_spawned}."
        )
        st.session_state["sim_step_idx"] = max(0, len(active.telemetry) - 1)

    active_result = st.session_state.get("active_result")
    msg = st.session_state.get("sim_message") or "Ready — select a traffic condition and click Optimize Traffic Flow."

    # Compact status & live KPI strip
    if active_result is not None:
        m = active_result.metrics
        k1, k2, k3, k4 = st.columns(4)
        with k1:
            st.metric("Average Wait Time", f"{m.avg_waiting_time_sec:.1f} s")
        with k2:
            st.metric("Average Queue", f"{m.avg_queue_length:.1f} veh")
        with k3:
            st.metric("Vehicles Cleared", f"{m.total_vehicles_completed} / {m.total_vehicles_spawned}")
        with k4:
            st.metric("Congestion Gating Events", f"{m.coordination_events_count}")
    else:
        st.info(msg)

    step_idx = 0
    if active_result is not None and active_result.telemetry:
        max_idx = len(active_result.telemetry) - 1
        default_idx = min(st.session_state.get("sim_step_idx", max_idx), max_idx)
        step_idx = st.slider(
            "Inspect Corridor Timeline (seconds)",
            min_value=0,
            max_value=max_idx,
            value=default_idx,
            key="ops_step_slider",
        )
        st.session_state["sim_step_idx"] = step_idx

    svg_markup = build_corridor_svg(
        result=active_result,
        step_index=step_idx,
        congestion_threshold=congestion_pct / 100.0,
    )
    st.markdown(svg_markup, unsafe_allow_html=True)
