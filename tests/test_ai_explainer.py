"""Unit tests for Stage 7 AITrafficExplainer (OpenAI SDK mock + rule-based fallback)."""

import json
from unittest.mock import MagicMock

import pytest

from src.ai_explainer import AITrafficExplainer
from src.config import AppSettings
from src.schemas import ControlStrategy, RunSummaryMetrics, StrategyComparison


def _sample_metrics(strategy: ControlStrategy = ControlStrategy.ADAPTIVE) -> RunSummaryMetrics:
    return RunSummaryMetrics(
        strategy=strategy,
        total_vehicles_spawned=120,
        total_vehicles_completed=110,
        avg_waiting_time_sec=14.2,
        max_waiting_time_sec=38.5,
        avg_queue_length=5.4,
        peak_queue_length=16,
        avg_travel_time_sec=44.0,
        avg_speed_mps=8.3,
        coordination_events_count=3,
    )


def _sample_comparison() -> StrategyComparison:
    base = RunSummaryMetrics(
        strategy=ControlStrategy.FIXED_TIME,
        total_vehicles_spawned=120,
        total_vehicles_completed=92,
        avg_waiting_time_sec=28.4,
        max_waiting_time_sec=75.0,
        avg_queue_length=11.0,
        peak_queue_length=31,
        avg_travel_time_sec=62.0,
        avg_speed_mps=5.1,
        coordination_events_count=0,
    )
    cand = _sample_metrics(ControlStrategy.ADAPTIVE)
    return StrategyComparison(
        baseline_strategy=ControlStrategy.FIXED_TIME,
        candidate_strategy=ControlStrategy.ADAPTIVE,
        baseline_metrics=base,
        candidate_metrics=cand,
        waiting_time_reduction_pct=50.0,
        queue_length_reduction_pct=50.91,
        throughput_change_pct=19.57,
        travel_time_reduction_pct=29.03,
    )


def _no_key_settings() -> AppSettings:
    return AppSettings(
        openai_api_key=None,
        openai_model="gpt-4o-mini",
        sumo_home=None,
        sumo_binary=None,
        sumo_gui_binary=None,
        netconvert_binary=None,
        default_duration_sec=600,
        default_random_seed=42,
        default_congestion_threshold=0.75,
    )


def test_ai_explainer_uses_rule_based_fallback_when_no_api_key() -> None:
    """Missing API key triggers deterministic grounded fallback without errors."""
    explainer = AITrafficExplainer(settings=_no_key_settings())
    metrics = _sample_metrics()
    cmp = _sample_comparison()

    run_resp = explainer.summarize_run(metrics)
    assert run_resp.is_fallback is True
    assert run_resp.model_used == "rule-based-fallback"
    assert "14.20s" in run_resp.summary
    assert "110/120" in run_resp.summary

    cmp_resp = explainer.explain_comparison(cmp)
    assert cmp_resp.is_fallback is True
    assert "+50.00%" in cmp_resp.summary

    qa_resp = explainer.answer_question("Why did adaptive improve wait times?", comparison=cmp)
    assert qa_resp.is_fallback is True
    assert "28.40s" in qa_resp.summary


def test_ai_explainer_calls_openai_client_with_grounded_payload() -> None:
    """When OpenAI client succeeds, returns parsed AIExplanationResponse with gpt-4o-mini."""
    mock_client = MagicMock()
    mock_msg = MagicMock()
    mock_msg.content = json.dumps(
        {
            "summary": "Adaptive reduced average waiting time from 28.4s to 14.2s (-50.0%).",
            "congestion_root_causes": ["Fixed-Time reached peak queue of 31 vehicles."],
            "recommendations": ["Keep coordination enabled at 0.75 threshold."],
        }
    )
    mock_choice = MagicMock(message=mock_msg)
    mock_client.chat.completions.create.return_value = MagicMock(choices=[mock_choice])

    settings = _no_key_settings()
    explainer = AITrafficExplainer(settings=settings, client=mock_client)
    resp = explainer.explain_comparison(_sample_comparison())

    assert resp.is_fallback is False
    assert resp.model_used == "gpt-4o-mini"
    assert "14.2s" in resp.summary
    assert len(resp.congestion_root_causes) == 1
    assert len(resp.recommendations) == 1

    call_kwargs = mock_client.chat.completions.create.call_args.kwargs
    assert call_kwargs["model"] == "gpt-4o-mini"
    assert "28.4" in call_kwargs["messages"][1]["content"]


def test_ai_explainer_falls_back_gracefully_on_api_error() -> None:
    """API exceptions fall back cleanly without crashing."""
    mock_client = MagicMock()
    mock_client.chat.completions.create.side_effect = RuntimeError("429 Rate Limit")

    explainer = AITrafficExplainer(settings=_no_key_settings(), client=mock_client)
    resp = explainer.summarize_run(_sample_metrics())

    assert resp.is_fallback is True
    assert resp.model_used == "rule-based-fallback"
    assert "14.20s" in resp.summary


def test_ai_explainer_handles_empty_question_and_missing_context() -> None:
    """Empty questions raise ValueError; missing telemetry returns clear notice."""
    explainer = AITrafficExplainer(settings=_no_key_settings())
    with pytest.raises(ValueError):
        explainer.answer_question("   ")

    no_data = explainer.answer_question("What happened?")
    assert no_data.is_fallback is True
    assert "No simulation metrics" in no_data.summary
