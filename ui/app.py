"""Streamlit dashboard entry point for AI Traffic Intelligence."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict

# Ensure project root is importable when launched via `streamlit run ui/app.py`
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st

from src.analytics import compare_strategies
from src.config import get_settings
from src.schemas import ControlStrategy, SimulationResult
from src.simulation_runner import (
    SimulationError,
    prepare_route_file,
    run_simulation,
)
from ui.components.ai_panel import render_ai_panel
from ui.components.charts import render_analytics_charts
from ui.components.comparison import render_strategy_comparison
from ui.components.export_panel import render_export_panel
from ui.components.history import render_simulation_history
from ui.components.network_view import render_network_view
from ui.components.overview import render_overview
from ui.components.sidebar import render_sidebar


def _inject_saas_styles(dark_mode: bool) -> None:
    """Apply clean SaaS card and typography styling for Light or Dark mode."""
    if dark_mode:
        app_bg = "#0B1220"
        text_col = "#F8FAFC"
        card_bg = "#111827"
        border_col = "#1F2937"
    else:
        app_bg = "#F8FAFC"
        text_col = "#0F172A"
        card_bg = "#FFFFFF"
        border_col = "#E2E8F0"

    st.markdown(
        f"""
        <style>
        .stApp {{ background-color: {app_bg}; color: {text_col}; }}
        div[data-testid="stMetric"] {{
            background-color: {card_bg};
            border: 1px solid {border_col};
            border-radius: 10px;
            padding: 12px 14px;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _init_session_state() -> None:
    """Initialize Streamlit session keys for simulation execution state."""
    defaults = {
        "sim_status": "idle",
        "sim_message": None,
        "active_result": None,
        "strategy_results": {},
        "comparison": None,
        "stop_requested": False,
        "ai_analysis": None,
        "ai_qa_answer": None,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def main() -> None:
    """Render the AI Traffic Intelligence dashboard."""
    st.set_page_config(
        page_title="AI Traffic Intelligence — Smart Traffic Simulation",
        layout="wide",
    )
    _init_session_state()

    settings = get_settings()
    action = render_sidebar(settings)
    dark_mode = action.theme_mode == "Dark"
    _inject_saas_styles(dark_mode)

    st.title("AI Traffic Intelligence")
    st.caption(
        "AI Smart Traffic Simulation & Optimization • BIT CSE (BCS515B) • "
        "Junction A & Junction B (300 m Arterial Corridor)"
    )

    if action.reset_clicked:
        st.session_state["active_result"] = None
        st.session_state["strategy_results"] = {}
        st.session_state["comparison"] = None
        st.session_state["ai_analysis"] = None
        st.session_state["ai_qa_answer"] = None
        st.session_state["sim_status"] = "idle"
        st.session_state["sim_message"] = "Reset completed — ready for new simulation."
        st.session_state["stop_requested"] = False

    if action.stop_clicked:
        st.session_state["stop_requested"] = True
        st.session_state["sim_status"] = "stopped"
        st.session_state["sim_message"] = "Stop requested."

    if action.run_single_clicked:
        st.session_state["stop_requested"] = False
        st.session_state["sim_status"] = "running"
        progress_bar = st.progress(0.0, text="Preparing deterministic route demand...")
        try:
            route_file = prepare_route_file(action.config)

            def _on_progress(step_done: int, total: int, _snap: object) -> None:
                progress_bar.progress(
                    min(1.0, step_done / max(1, total)),
                    text=f"Simulating step {step_done}/{total} ({action.strategy_label})...",
                )

            result = run_simulation(
                config=action.config,
                strategy=action.selected_strategy,
                route_file=route_file,
                settings=settings,
                progress_callback=_on_progress,
                stop_check=lambda: bool(st.session_state.get("stop_requested", False)),
            )
            st.session_state["active_result"] = result
            st.session_state["strategy_results"] = {action.strategy_label: result}
            st.session_state["comparison"] = None
            st.session_state["ai_analysis"] = None
            st.session_state["ai_qa_answer"] = None
            st.session_state["sim_status"] = "completed"
            st.session_state["sim_message"] = (
                f"Completed {action.strategy_label} "
                f"({len(result.telemetry)} steps, seed={action.config.random_seed})."
            )
            progress_bar.empty()
        except SimulationError as exc:
            progress_bar.empty()
            st.session_state["sim_status"] = "error"
            st.session_state["sim_message"] = str(exc)

    if action.compare_all_clicked:
        st.session_state["stop_requested"] = False
        st.session_state["sim_status"] = "running"
        progress_bar = st.progress(0.0, text="Generating shared demand for 3-strategy benchmark...")
        try:
            shared_route = prepare_route_file(action.config)

            cfg_no_coord = action.config.model_copy(
                update={
                    "controller": action.config.controller.model_copy(
                        update={"enable_coordination": False}
                    )
                }
            )
            cfg_coord = action.config.model_copy(
                update={
                    "controller": action.config.controller.model_copy(
                        update={"enable_coordination": True}
                    )
                }
            )

            runs: Dict[str, SimulationResult] = {}
            plan = [
                ("Fixed-Time", ControlStrategy.FIXED_TIME, cfg_no_coord, 0.0),
                ("Adaptive", ControlStrategy.ADAPTIVE, cfg_no_coord, 0.33),
                ("Coordinated Adaptive", ControlStrategy.ADAPTIVE, cfg_coord, 0.66),
            ]
            for label, strat, cfg_item, base_pct in plan:
                progress_bar.progress(base_pct, text=f"Running {label}...")
                runs[label] = run_simulation(
                    config=cfg_item,
                    strategy=strat,
                    route_file=shared_route,
                    settings=settings,
                    stop_check=lambda: bool(st.session_state.get("stop_requested", False)),
                )

            progress_bar.progress(1.0, text="Benchmark complete.")
            progress_bar.empty()

            st.session_state["strategy_results"] = runs
            st.session_state["active_result"] = runs["Coordinated Adaptive"]
            st.session_state["comparison"] = compare_strategies(
                baseline=runs["Fixed-Time"].metrics,
                candidate=runs["Coordinated Adaptive"].metrics,
            )
            st.session_state["ai_analysis"] = None
            st.session_state["ai_qa_answer"] = None
            st.session_state["sim_status"] = "completed"
            st.session_state["sim_message"] = (
                f"Compared Fixed-Time, Adaptive, and Coordinated Adaptive on {shared_route.name}."
            )
        except SimulationError as exc:
            progress_bar.empty()
            st.session_state["sim_status"] = "error"
            st.session_state["sim_message"] = str(exc)

    active_result = st.session_state["active_result"]
    strategy_results = st.session_state["strategy_results"]
    comparison = st.session_state["comparison"]

    tab_overview, tab_analytics, tab_compare, tab_ai, tab_history = st.tabs(
        [
            "Overview & Network",
            "Performance Analytics",
            "Strategy Comparison",
            "AI Traffic Analyst",
            "History & Export",
        ]
    )

    with tab_overview:
        render_overview(
            settings=settings,
            status=st.session_state["sim_status"],
            status_message=st.session_state["sim_message"],
            active_result=active_result,
        )
        st.divider()
        render_network_view(
            active_result=active_result,
            congestion_threshold=action.config.controller.downstream_congestion_threshold,
            dark_mode=dark_mode,
        )

    with tab_analytics:
        render_analytics_charts(
            active_result=active_result,
            strategy_results=strategy_results,
            congestion_threshold=action.config.controller.downstream_congestion_threshold,
            dark_mode=dark_mode,
        )

    with tab_compare:
        render_strategy_comparison(
            comparison=comparison,
            strategy_results=strategy_results,
            dark_mode=dark_mode,
        )

    with tab_ai:
        render_ai_panel(
            settings=settings,
            active_result=active_result,
            comparison=comparison,
        )

    with tab_history:
        render_export_panel(
            active_result=active_result,
            strategy_results=strategy_results,
            ai_analysis=st.session_state.get("ai_analysis"),
        )
        st.divider()
        render_simulation_history()


if __name__ == "__main__":
    main()
