"""Main Streamlit entry point for the AI Smart Traffic Optimization Application."""

from __future__ import annotations

import sys
from pathlib import Path

# Connect Frontend By Claude to existing backend at project root
FRONTEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = FRONTEND_DIR.parent
for path_str in (str(PROJECT_ROOT), str(FRONTEND_DIR)):
    if path_str not in sys.path:
        sys.path.insert(0, path_str)

import streamlit as st

from src.config import get_settings
from screens.operations import render_operations_screen
from screens.performance import render_performance_screen
from screens.signal_control import render_signal_control_screen


def _load_css() -> None:
    css_path = FRONTEND_DIR / "assets" / "styles.css"
    if css_path.is_file():
        st.markdown(
            f"<style>{css_path.read_text(encoding='utf-8')}</style>",
            unsafe_allow_html=True,
        )


def _init_state() -> None:
    defaults = {
        "sim_status": "idle",
        "sim_message": None,
        "active_result": None,
        "strategy_results": {},
        "comparison": None,
        "sim_step_idx": 0,
        "ai_analysis": None,
        "ai_qa_answer": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def main() -> None:
    """Render the 3-screen Smart Traffic Optimization & Congestion Control application."""
    st.set_page_config(
        page_title="AI Smart Traffic Optimization & Congestion Control",
        layout="wide",
    )
    _load_css()
    _init_state()

    settings = get_settings()

    with st.sidebar:
        st.markdown("### AI Traffic Optimizer")
        screen = st.radio(
            "Navigation",
            options=[
                "1. Traffic & Congestion Control",
                "2. Signal Optimizer & AI Analyst",
                "3. Before vs. After Impact",
            ],
            label_visibility="collapsed",
        )
        st.divider()
        st.caption(
            f"**Optimization Engine:** Active  \n"
            f"**AI Analyst:** {'OpenAI ' + settings.openai_model if settings.is_openai_configured else 'Rule-Based Analyst Ready'}"
        )

    if screen == "1. Traffic & Congestion Control":
        render_operations_screen(settings)
    elif screen == "2. Signal Optimizer & AI Analyst":
        render_signal_control_screen(settings)
    else:
        render_performance_screen(settings)


if __name__ == "__main__":
    main()
