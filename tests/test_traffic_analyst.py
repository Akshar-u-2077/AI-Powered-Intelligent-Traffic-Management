"""Offline behavior checks for grounded Ollama and fallback analyst responses."""

import io
import json
from unittest.mock import patch

import pandas as pd

from src.config import AppSettings
from src.signal_optimizer import allocate_green_times, fixed_time_baseline
from src.traffic_analyst import (
    build_grounded_context,
    check_ollama_status,
    explain_traffic,
)
from src.traffic_data import analyze_traffic, validate_traffic_data


def test_local_analyst_explains_current_input_without_api_key() -> None:
    observations = validate_traffic_data(
        pd.DataFrame(
            [
                {"direction": "North", "vehicle_count": 45, "avg_waiting_time_sec": 60, "queue_length": 12},
                {"direction": "South", "vehicle_count": 25, "avg_waiting_time_sec": 30, "queue_length": 6},
                {"direction": "East", "vehicle_count": 80, "avg_waiting_time_sec": 95, "queue_length": 22},
                {"direction": "West", "vehicle_count": 20, "avg_waiting_time_sec": 20, "queue_length": 4},
            ]
        )
    )
    analysis = analyze_traffic(observations)
    scores = {str(row["direction"]): float(row["demand_score"]) for row in analysis}
    recommended = allocate_green_times(scores)
    baseline = fixed_time_baseline()
    settings = AppSettings(
        openai_api_key=None,
        openai_model="test",
        sumo_home=None,
        sumo_binary=None,
        sumo_gui_binary=None,
        netconvert_binary=None,
        default_duration_sec=300,
        default_random_seed=42,
        default_congestion_threshold=0.75,
    )

    with patch("src.traffic_analyst._call_ollama_chat", side_effect=OSError("offline")):
        response = explain_traffic(
            observations,
            analysis,
            recommended,
            baseline,
            question="Why does East receive more green time?",
            settings=settings,
        )

    assert response.source == "Local rule-based fallback"
    assert "80 observed vehicles" in response.text
    assert f"{recommended['East']}s" in response.text
    assert "not a measured traffic improvement" in response.text


def _offline_settings() -> AppSettings:
    return AppSettings(
        openai_api_key=None,
        openai_model="test",
        sumo_home=None,
        sumo_binary=None,
        sumo_gui_binary=None,
        netconvert_binary=None,
        default_duration_sec=300,
        default_random_seed=42,
        default_congestion_threshold=0.75,
    )


def _sample_inputs():
    observations = validate_traffic_data(
        pd.DataFrame(
            [
                {"direction": "North", "vehicle_count": 45, "avg_waiting_time_sec": 60, "queue_length": 12},
                {"direction": "South", "vehicle_count": 25, "avg_waiting_time_sec": 30, "queue_length": 6},
                {"direction": "East", "vehicle_count": 80, "avg_waiting_time_sec": 95, "queue_length": 22},
                {"direction": "West", "vehicle_count": 20, "avg_waiting_time_sec": 20, "queue_length": 4},
            ]
        )
    )
    analysis = analyze_traffic(observations)
    scores = {str(row["direction"]): float(row["demand_score"]) for row in analysis}
    recommended = allocate_green_times(scores)
    baseline = fixed_time_baseline()
    return observations, analysis, recommended, baseline


def test_analyst_supports_followup_and_recommendations() -> None:
    observations, analysis, recommended, baseline = _sample_inputs()
    settings = _offline_settings()

    history = [
        {"role": "user", "content": "Why does East receive more green time?"},
        {"role": "assistant", "content": "East has 80 observed vehicles."},
    ]
    with patch("src.traffic_analyst._call_ollama_chat", side_effect=OSError("offline")):
        followup = explain_traffic(
            observations,
            analysis,
            recommended,
            baseline,
            question="What about its queue length?",
            history=history,
            settings=settings,
        )
        rec = explain_traffic(
            observations,
            analysis,
            recommended,
            baseline,
            question="Which approaches need attention and why?",
            settings=settings,
        )
    assert "East" in followup.text
    assert "22 queued vehicles" in followup.text
    assert "East" in rec.text
    assert "not a measured traffic improvement" in rec.text


def test_analyst_compares_active_data_with_what_if_scenario() -> None:
    observations, analysis, recommended, baseline = _sample_inputs()
    settings = _offline_settings()

    scenario_context = {
        "scenario_name": "Sudden Traffic Surge (+50% on a selected direction)",
        "current_priority": "East",
        "scenario_priority": "East",
        "current_total_vehicles": 170,
        "scenario_total_vehicles": 210,
        "comparison_rows": [
            {
                "Approach": "East",
                "Current Vehicles": 80,
                "Scenario Vehicles": 120,
                "Current Green (s)": recommended["East"],
                "Scenario Green (s)": 40,
                "Current Rank": 1,
                "Scenario Rank": 1,
            }
        ],
    }
    with patch("src.traffic_analyst._call_ollama_chat", side_effect=OSError("offline")):
        response = explain_traffic(
            observations,
            analysis,
            recommended,
            baseline,
            question="Compare current traffic with the What-If scenario.",
            scenario_context=scenario_context,
            settings=settings,
        )
    assert "Sudden Traffic Surge" in response.text
    assert "170 to 210" in response.text
    assert "80→120 vehicles" in response.text


def test_build_grounded_context_contains_all_required_sections() -> None:
    observations, analysis, recommended, baseline = _sample_inputs()
    scenario_context = {"scenario_name": "Balanced Traffic", "scenario_priority": "North"}

    ctx = build_grounded_context(
        observations,
        analysis,
        recommended,
        baseline,
        scenario_context=scenario_context,
    )

    assert len(ctx["observations"]) == 4
    assert set(ctx["demand_scores"].keys()) == {"North", "South", "East", "West"}
    assert [r["rank"] for r in ctx["congestion_rankings"]] == [1, 2, 3, 4]
    assert ctx["optimized_green_seconds"] == recommended
    assert ctx["fixed_time_baseline_green_seconds"] == baseline
    assert ctx["scenario_comparison"] == scenario_context


def test_ollama_primary_response_and_history_payload() -> None:
    observations, analysis, recommended, baseline = _sample_inputs()
    captured: dict[str, object] = {}

    class _FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self) -> bytes:
            return json.dumps(
                {"message": {"content": "East leads with 80 vehicles and gets 33s green."}}
            ).encode("utf-8")

    def fake_urlopen(req, timeout=30.0):
        captured["url"] = req.full_url
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return _FakeResp()

    history = [
        {"role": "user", "content": "Which direction is busiest?"},
        {"role": "assistant", "content": "East has 80 observed vehicles."},
    ]
    with patch("src.traffic_analyst.urllib.request.urlopen", side_effect=fake_urlopen):
        response = explain_traffic(
            observations,
            analysis,
            recommended,
            baseline,
            question="How much green time does it get?",
            history=history,
            settings=_offline_settings(),
        )

    assert response.source == "Local Ollama (qwen2.5:1.5b)"
    assert "Locally generated by Qwen" in (response.notice or "")
    assert "East leads" in response.text
    assert captured["url"] == "http://localhost:11434/api/chat"
    body = captured["body"]
    assert body["model"] == "qwen2.5:1.5b"
    assert body["stream"] is False
    roles = [m["role"] for m in body["messages"]]
    assert roles == ["system", "user", "assistant", "user"]
    assert "DATA_JSON:" in body["messages"][0]["content"]
    assert "optimized_green_seconds" in body["messages"][0]["content"]


def test_check_ollama_status_variants() -> None:
    def _resp(payload: dict[str, object]):
        raw = json.dumps(payload).encode("utf-8")
        cm = io.BytesIO(raw)
        cm.__enter__ = lambda self: self
        cm.__exit__ = lambda self, *args: False
        return cm

    with patch(
        "src.traffic_analyst.urllib.request.urlopen",
        return_value=_resp({"models": [{"name": "qwen2.5:1.5b"}]}),
    ):
        ok, msg = check_ollama_status()
        assert ok is True
        assert "qwen2.5:1.5b" in msg

    with patch(
        "src.traffic_analyst.urllib.request.urlopen",
        return_value=_resp({"models": [{"name": "llama3:8b"}]}),
    ):
        ok, msg = check_ollama_status()
        assert ok is False
        assert "not installed" in msg

    with patch(
        "src.traffic_analyst.urllib.request.urlopen",
        side_effect=OSError("connection refused"),
    ):
        ok, msg = check_ollama_status()
        assert ok is False
        assert "unavailable" in msg.lower()

