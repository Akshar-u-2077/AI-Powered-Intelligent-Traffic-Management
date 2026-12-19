"""Dashboard smoke tests using Streamlit AppTest."""

from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest


def _click_nav(at: AppTest, page_name: str) -> AppTest:
    btn = next(b for b in at.button if b.label == page_name)
    return btn.click().run(timeout=20)


def test_dashboard_renders_all_sections_cleanly() -> None:
    """Verify the redesigned UI renders all button-navigated tabs without Demand score."""
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app_path)).run(timeout=20)
    assert len(at.exception) == 0
    assert [t.value for t in at.title] == ["AI-Powered Intelligent Traffic Management"]
    assert any(m.label == "Priority Approach" and m.value == "East" for m in at.metric)
    # Screenshot table removed from Overview; raw Demand score is hidden
    assert len(at.dataframe) == 0
    assert not any("demand score" in m.value.lower() for m in at.markdown)

    # 5 main navigation buttons (AI Analyst is a persistent right sidebar)
    nav_labels = [b.label for b in at.button[:5]]
    assert nav_labels == [
        "Overview",
        "Traffic Lab",
        "What-If",
        "Signal Plan",
        "Traffic Data",
    ]
    assert any("AI Traffic Analyzer" in m.value for m in at.markdown)

    for page in ("Traffic Lab", "What-If", "Signal Plan", "Traffic Data"):
        at = _click_nav(at, page)
        assert len(at.exception) == 0

    explain_btn = next(b for b in at.button if b.label == "Analyze Traffic")
    with patch("src.traffic_analyst._call_ollama_chat", side_effect=OSError("offline")):
        explain_btn.click().run(timeout=20)
    assert len(at.exception) == 0
    assert any("- **Priority Approach:**" in m.value for m in at.markdown)

    at.radio[0].set_value("Enter manually").run(timeout=20)
    assert len(at.exception) == 0


def test_interactive_lab_modify_run_and_reset() -> None:
    """Verify East can be scaled from 80 to 160 vehicles, analyzed, and reset."""
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app_path)).run(timeout=20)
    at = _click_nav(at, "Traffic Lab")
    assert len(at.exception) == 0

    east_slider = next(s for s in at.slider if s.label == "Vehicle count (East)")
    assert east_slider.value == 80
    east_slider.set_value(160).run(timeout=20)
    assert len(at.exception) == 0
    assert any("unapplied changes" in w.value.lower() for w in at.warning)

    run_btn = next(b for b in at.button if b.label == "Run Traffic Analysis")
    run_btn.click().run(timeout=20)
    assert len(at.exception) == 0
    assert not any("unapplied changes" in w.value.lower() for w in at.warning)
    assert len(at.dataframe) >= 1  # Change vs. Original table

    updated_east = next(s for s in at.slider if s.label == "Vehicle count (East)")
    assert updated_east.value == 160

    reset_btn = next(b for b in at.button if b.label == "Reset to Original Dataset")
    reset_btn.click().run(timeout=20)
    assert len(at.exception) == 0

    reset_east = next(s for s in at.slider if s.label == "Vehicle count (East)")
    assert reset_east.value == 80


def test_what_if_scenarios_tab_renders_and_applies() -> None:
    """Verify all five What-If scenarios render cleanly and can be applied."""
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app_path)).run(timeout=20)
    at = _click_nav(at, "What-If")
    assert len(at.exception) == 0

    for name in (
        "Balanced Traffic",
        "Peak-Hour Traffic",
        "Sudden Traffic Surge (+50% on a selected direction)",
        "Reduced Traffic (-50% across all directions)",
        "Custom Scenario",
    ):
        scenario_box = next(sb for sb in at.selectbox if sb.label == "Choose a scenario")
        scenario_box.set_value(name).run(timeout=20)
        assert len(at.exception) == 0

    apply_btn = next(b for b in at.button if b.label == "Apply Scenario to Active Dataset")
    apply_btn.click().run(timeout=20)
    assert len(at.exception) == 0
