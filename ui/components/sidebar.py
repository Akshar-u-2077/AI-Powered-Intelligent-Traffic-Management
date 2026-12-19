"""Simulation Control Center sidebar component."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict

import streamlit as st

from src.config import (
    APPROACH_TO_ENTRY_EDGE,
    AppSettings,
    SCENARIO_PRESET_DESCRIPTIONS,
)
from src.demand_generator import get_preset_arrival_rates
from src.schemas import (
    ControlStrategy,
    ControllerConfig,
    ScenarioConfig,
    ScenarioPreset,
    SimulationConfig,
)

STRATEGY_LABELS = (
    "Fixed-Time",
    "Adaptive",
    "Coordinated Adaptive",
)


@dataclass
class SidebarAction:
    """User-selected configuration and triggered action from the sidebar."""

    config: SimulationConfig
    selected_strategy: ControlStrategy
    strategy_label: str
    theme_mode: str
    run_single_clicked: bool
    compare_all_clicked: bool
    stop_clicked: bool
    reset_clicked: bool


def render_sidebar(settings: AppSettings) -> SidebarAction:
    """Render Simulation Control Center and return validated configuration + action."""
    st.sidebar.markdown("### AI Traffic Intelligence")
    theme_mode = st.sidebar.radio(
        "Appearance",
        options=["Light", "Dark"],
        horizontal=True,
        index=0,
    )
    st.sidebar.divider()
    st.sidebar.header("Simulation Control Center")

    preset_name = st.sidebar.selectbox(
        "Scenario Preset",
        options=[p.value for p in ScenarioPreset],
        index=1,
    )
    preset = ScenarioPreset(preset_name)
    if preset.value in SCENARIO_PRESET_DESCRIPTIONS:
        st.sidebar.caption(SCENARIO_PRESET_DESCRIPTIONS[preset.value])

    default_rates = get_preset_arrival_rates(preset)
    arrival_rates: Dict[str, float] = dict(default_rates)

    if preset == ScenarioPreset.CUSTOM:
        with st.sidebar.expander("Custom Traffic Demand (veh/hr)", expanded=True):
            for approach in sorted(APPROACH_TO_ENTRY_EDGE.keys()):
                arrival_rates[approach] = float(
                    st.slider(
                        approach,
                        min_value=0,
                        max_value=1500,
                        value=int(default_rates.get(approach, 350)),
                        step=50,
                    )
                )

    bus_ratio = st.sidebar.slider(
        "Vehicle Mix — Bus Ratio",
        min_value=0.0,
        max_value=0.30,
        value=0.0,
        step=0.05,
        help="Fraction of generated vehicles that are buses (0.00 = cars only).",
    )

    strategy_label = st.sidebar.selectbox(
        "Control Strategy",
        options=list(STRATEGY_LABELS),
        index=2,
    )
    if strategy_label == "Fixed-Time":
        selected_strategy = ControlStrategy.FIXED_TIME
        enable_coordination = False
    elif strategy_label == "Adaptive":
        selected_strategy = ControlStrategy.ADAPTIVE
        enable_coordination = False
    else:
        selected_strategy = ControlStrategy.ADAPTIVE
        enable_coordination = True

    duration_sec = st.sidebar.slider(
        "Simulation Duration (s)",
        min_value=120,
        max_value=1800,
        value=settings.default_duration_sec,
        step=60,
    )
    random_seed = st.sidebar.number_input(
        "Random Seed",
        min_value=0,
        max_value=99999,
        value=settings.default_random_seed,
        step=1,
    )

    with st.sidebar.expander("Coordination & Signal Timing", expanded=False):
        congestion_threshold = st.slider(
            "Downstream Congestion Threshold",
            min_value=0.40,
            max_value=0.95,
            value=float(settings.default_congestion_threshold),
            step=0.05,
        )
        fixed_ns = st.number_input("Fixed NS Green (s)", 10, 120, 30, 5)
        fixed_ew = st.number_input("Fixed EW Green (s)", 10, 120, 30, 5)
        min_green = st.number_input("Adaptive Min Green (s)", 5, 45, 10, 1)
        max_green = st.number_input("Adaptive Max Green (s)", 15, 180, 60, 5)
        starvation = st.number_input("Starvation Limit (s)", 15, 180, 50, 5)

    sim_config = SimulationConfig(
        duration_sec=int(duration_sec),
        random_seed=int(random_seed),
        headless=True,
        scenario=ScenarioConfig(
            preset=preset,
            arrival_rates_vph=arrival_rates,
            bus_ratio=float(bus_ratio),
        ),
        controller=ControllerConfig(
            fixed_ns_green_sec=int(fixed_ns),
            fixed_ew_green_sec=int(fixed_ew),
            adaptive_min_green_sec=int(min_green),
            adaptive_max_green_sec=max(int(max_green), int(min_green)),
            starvation_limit_sec=int(starvation),
            enable_coordination=bool(enable_coordination),
            downstream_congestion_threshold=float(congestion_threshold),
        ),
    )

    st.sidebar.divider()
    run_single_clicked = st.sidebar.button(
        "Start Simulation",
        type="primary",
        width="stretch",
    )
    compare_all_clicked = st.sidebar.button(
        "Compare All 3 Strategies",
        width="stretch",
        help="Runs Fixed-Time, Adaptive, and Coordinated Adaptive on identical demand & seed.",
    )
    col_stop, col_reset = st.sidebar.columns(2)
    with col_stop:
        stop_clicked = st.button("Stop", width="stretch")
    with col_reset:
        reset_clicked = st.button("Reset", width="stretch")

    return SidebarAction(
        config=sim_config,
        selected_strategy=selected_strategy,
        strategy_label=strategy_label,
        theme_mode=theme_mode,
        run_single_clicked=run_single_clicked,
        compare_all_clicked=compare_all_clicked,
        stop_clicked=stop_clicked,
        reset_clicked=reset_clicked,
    )
