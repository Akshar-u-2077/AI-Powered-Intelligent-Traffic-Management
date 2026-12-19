"""Export-content tests for optional AI explanation persistence."""

import json
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from app import _build_export
from src.signal_optimizer import allocate_green_times, fixed_time_baseline
from src.traffic_analyst import AnalystResponse
from src.traffic_data import analyze_traffic, validate_traffic_data


def _export(ai_explanation: AnalystResponse | None) -> dict[str, object]:
    observations = validate_traffic_data(
        pd.DataFrame(
            [
                {"direction": "North", "vehicle_count": 4, "avg_waiting_time_sec": 3},
                {"direction": "South", "vehicle_count": 3, "avg_waiting_time_sec": 2},
                {"direction": "East", "vehicle_count": 8, "avg_waiting_time_sec": 6},
                {"direction": "West", "vehicle_count": 2, "avg_waiting_time_sec": 1},
            ]
        )
    )
    analysis = analyze_traffic(observations)
    scores = {str(row["direction"]): float(row["demand_score"]) for row in analysis}
    encoded = _build_export(
        "test input",
        False,
        observations,
        analysis,
        allocate_green_times(scores),
        fixed_time_baseline(),
        ai_explanation=ai_explanation,
    )
    return json.loads(encoded)


def test_export_does_not_invent_an_ai_explanation() -> None:
    payload = _export(None)

    assert "ai_explanation" not in payload


def test_export_includes_generated_ai_explanation_and_provenance() -> None:
    explanation = AnalystResponse(
        text="East had the largest observed demand.",
        source="Local rule-based fallback",
        notice="No API key configured.",
    )

    payload = _export(explanation)

    assert payload["ai_explanation"] == {
        "text": explanation.text,
        "source": explanation.source,
        "notice": explanation.notice,
    }


def test_overview_download_uses_current_optional_explanation() -> None:
    captured_downloads: list[str] = []

    def capture_download(*args: object, **kwargs: object) -> bool:
        captured_downloads.append(str(kwargs["data"]))
        return False

    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app_test = AppTest.from_file(str(app_path))
    with patch("streamlit.download_button", side_effect=capture_download):
        app_test.run(timeout=20)
        without_explanation = json.loads(captured_downloads[-1])

        app_test.session_state["traffic_explanation"] = AnalystResponse(
            text="East had the largest observed demand.",
            source="Local rule-based fallback",
        )
        app_test.run(timeout=20)
        with_explanation = json.loads(captured_downloads[-1])

    assert "ai_explanation" not in without_explanation
    assert with_explanation["ai_explanation"]["text"] == (
        "East had the largest observed demand."
    )
