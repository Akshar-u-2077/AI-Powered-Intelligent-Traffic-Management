"""Compact AI Traffic Analyst component grounded in actual telemetry."""

from __future__ import annotations

from typing import Optional

import streamlit as st

from src.ai_explainer import AITrafficExplainer
from src.config import AppSettings
from src.schemas import AIExplanationResponse, SimulationResult, StrategyComparison


def _render_response(resp: AIExplanationResponse) -> None:
    """Render grounded summary, observations, and recommendations."""
    engine = (
        "Rule-Based Fallback (No OpenAI API Key)"
        if resp.is_fallback
        else f"OpenAI `{resp.model_used}`"
    )
    st.caption(f"Explanation Layer: **{engine}** (separate from signal controller)")
    st.write(resp.summary)

    if resp.congestion_root_causes:
        st.markdown("**Observations (Congestion & Decisions)**")
        for item in resp.congestion_root_causes:
            st.markdown(f"- {item}")

    if resp.recommendations:
        st.markdown("**Recommendations**")
        for item in resp.recommendations:
            st.markdown(f"- {item}")


def render_analyst_panel(
    settings: AppSettings,
    active_result: Optional[SimulationResult],
    comparison: Optional[StrategyComparison],
) -> None:
    """Render compact AI Traffic Analyst panel."""
    st.markdown("#### AI Traffic Analyst")
    st.caption(
        "LLM-powered explanation layer (`gpt-4o-mini` with rule-based fallback) "
        "grounded strictly in measured simulation telemetry."
    )

    if active_result is None and comparison is None:
        st.info("Run a simulation on Screen 1 first to analyze telemetry.")
        return

    explainer = AITrafficExplainer(settings=settings)
    b1, b2, b3, b4 = st.columns(4)
    with b1:
        if st.button("Summarize Run", width="stretch") and active_result is not None:
            st.session_state["ai_analysis"] = explainer.summarize_run(active_result.metrics)
    with b2:
        if st.button("Why Congestion?", width="stretch"):
            st.session_state["ai_analysis"] = explainer.answer_question(
                question="Why did congestion occur and what did the controller do?",
                comparison=comparison,
                run_metrics=active_result.metrics if active_result else None,
            )
    with b3:
        if st.button("Compare Strategies", width="stretch") and comparison is not None:
            st.session_state["ai_analysis"] = explainer.explain_comparison(comparison)
    with b4:
        if st.button("Recommend Tuning", width="stretch"):
            st.session_state["ai_analysis"] = explainer.answer_question(
                question="What signal timing improvements are recommended based on these results?",
                comparison=comparison,
                run_metrics=active_result.metrics if active_result else None,
            )

    if st.session_state.get("ai_analysis") is not None:
        _render_response(st.session_state["ai_analysis"])

    with st.form("compact_analyst_qa", clear_on_submit=False):
        q = st.text_input(
            "Ask a question about the active simulation",
            placeholder="e.g., How did Adaptive compare against Fixed-Time?",
        )
        submitted = st.form_submit_button("Ask Analyst")

    if submitted:
        if not q.strip():
            st.warning("Enter a question first.")
        else:
            st.session_state["ai_qa_answer"] = explainer.answer_question(
                question=q,
                comparison=comparison,
                run_metrics=active_result.metrics if active_result else None,
            )

    if st.session_state.get("ai_qa_answer") is not None:
        st.markdown("**Answer**")
        _render_response(st.session_state["ai_qa_answer"])
