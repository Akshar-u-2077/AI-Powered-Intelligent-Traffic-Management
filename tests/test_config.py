"""Unit tests for configuration loading and Pydantic schema validation."""

import pytest
from pydantic import ValidationError

from src.config import SignalTimingDefaults, get_settings
from src.schemas import ControllerConfig, ScenarioConfig


def test_get_settings_defaults() -> None:
    """Verify runtime settings load with expected default timing values."""
    settings = get_settings()
    assert settings.default_duration_sec >= 60
    assert 0.0 < settings.default_congestion_threshold <= 1.0
    assert settings.timing == SignalTimingDefaults()


def test_scenario_config_rejects_negative_arrival_rate() -> None:
    """Ensure negative arrival rates raise a Pydantic ValidationError."""
    with pytest.raises(ValidationError):
        ScenarioConfig(arrival_rates_vph={"J_A_north": -10.0})


def test_controller_config_validates_green_bounds() -> None:
    """Ensure adaptive_max_green_sec cannot be smaller than adaptive_min_green_sec."""
    with pytest.raises(ValidationError):
        ControllerConfig(adaptive_min_green_sec=40, adaptive_max_green_sec=20)
