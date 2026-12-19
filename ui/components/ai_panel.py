"""AI Traffic Analyst panel backed by AITrafficExplainer."""

from __future__ import annotations

from typing import Optional

import streamlit as st

from src.ai_explainer import AITrafficExplainer
from src.config import AppSettings
from src.schemas import AIExplanationResponse, SimulationResult, StrategyComparison


def _render_ai_response(response: AIExplanationResponse) -> None:
    """Display structured summary, congestion root causes, and recommendations."""
    badge = (
        "Rule-Based Fallback (No OpenAI API Key / Offline)"
        if response.is_fallback
        else f"OpenAI `{response.model_used}`"
    )
    st.caption(f"Analysis Engine: **{badge}**")
    st.write(response.summary)

    if response.congestion_root_causes:
        st.markdown("**Observed Congestion Root Causes**")
        for item in response.congestion_root_causes:
            st.markdown(f"- {item}")

    if response.recommendations:
        st.markdown("**Signal Timing & Optimization Recommendations**")
        for item in response.recommendations:
            st.markdown(f"- {item}")


def render_ai_panel(
    settings: AppSettings,
    active_result: Optional[SimulationResult],
    comparison: Optional[StrategyComparison],
) -> None:
    """Render AI Traffic Analyst summary, comparison, quick diagnostics, and Q&A."""
    st.subheader("AI Traffic Analyst")

    mode_text = (
        f"Configured model: `{settings.openai_model}` (API key loaded from environment)."
        if settings.is_openai_configured
        else "OpenAI API key not configured — deterministic rule-based fallback is active."
    )
    st.caption(mode_text)

    if active_result is None and comparison is None:
        st.info(
            "Run a simulation or load a saved run from Simulation History to generate "
            "grounded AI explanations and ask questions."
        )
        return

    explainer = AITrafficExplainer(settings=settings)

    col_b1, col_b2, col_b3, col_b4 = st.columns(4)
    with col_b1:
        if st.button("Summarize Active Run", width="stretch") and active_result is not None:
            with st.spinner("Generating grounded run analysis..."):
                st.session_state["ai_analysis"] = explainer.summarize_run(active_result.metrics)
    with col_b2:
        if (
            st.button("Explain Fixed-Time vs. Adaptive", width="stretch")
            and comparison is not None
        ):
            with st.spinner("Generating comparative AI analysis..."):
                st.session_state["ai_analysis"] = explainer.explain_comparison(comparison)
    with col_b3:
        if st.button("Diagnose Congestion Causes", width="stretch"):
            with st.spinner("Analyzing congestion causes..."):
                st.session_state["ai_analysis"] = explainer.answer_question(
                    question="What are the primary causes of congestion and queue buildup in this run?",
                    comparison=comparison,
                    run_metrics=active_result.metrics if active_result else None,
                )
    with col_b4:
        if st.button("Recommend Timing Tuning", width="stretch"):
            with st.spinner("Generating timing recommendations..."):
                st.session_state["ai_analysis"] = explainer.answer_question(
                    question="What signal timing or coordination threshold improvements are recommended based on these metrics?",
                    comparison=comparison,
                    run_metrics=active_result.metrics if active_result else None,
                )

    if "ai_analysis" in st.session_state and st.session_state["ai_analysis"] is not None:
        _render_ai_response(st.session_state["ai_analysis"])

    st.divider()
    with st.form("ai_qa_form", clear_on_submit=False):
        question = st.text_input(
            "Ask a natural-language question about the simulation results",
            placeholder="e.g., How much did Adaptive reduce waiting time compared to Fixed-Time?",
        )
        ask_submitted = st.form_submit_button("Ask AI Traffic Analyst")

    if ask_submitted:
        if not question.strip():
            st.warning("Please enter a question.")
        else:
            with st.spinner("Analyzing measured telemetry..."):
                answer = explainer.answer_question(
                    question=question,
                    comparison=comparison,
                    run_metrics=active_result.metrics if active_result else None,
                )
                st.session_state["ai_qa_answer"] = answer

    if "ai_qa_answer" in st.session_state and st.session_state["ai_qa_answer"] is not None:
        st.markdown("**Q&A Response**")
        _render_ai_response(st.session_state["ai_qa_answer"])
