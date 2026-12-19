"""Tests for deterministic, bounded green-time allocation."""

import pytest

from src.signal_optimizer import allocate_green_times, fixed_time_baseline


def test_recommendation_is_bounded_and_uses_exact_budget() -> None:
    scores = {"North": 0.4, "South": 0.2, "East": 1.0, "West": 0.1}

    first = allocate_green_times(scores, total_green_sec=100, min_green_sec=10, max_green_sec=40)
    second = allocate_green_times(scores, total_green_sec=100, min_green_sec=10, max_green_sec=40)

    assert first == second
    assert sum(first.values()) == 100
    assert all(10 <= seconds <= 40 for seconds in first.values())
    assert first["East"] > first["West"]


def test_baseline_uses_same_budget_and_is_equal() -> None:
    baseline = fixed_time_baseline(total_green_sec=100, min_green_sec=10, max_green_sec=40)

    assert set(baseline.values()) == {25}
    assert sum(baseline.values()) == 100


@pytest.mark.parametrize(
    "values",
    [
        {"North": 1, "South": 1, "East": 1},
        {"North": 1, "South": 1, "East": -1, "West": 1},
    ],
)
def test_invalid_scores_are_rejected(values: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        allocate_green_times(values)


def test_infeasible_minimum_and_maximum_are_reported() -> None:
    with pytest.raises(ValueError, match="too small"):
        allocate_green_times(
            {"North": 1, "South": 1, "East": 1, "West": 1},
            total_green_sec=39,
            min_green_sec=10,
            max_green_sec=40,
        )
    with pytest.raises(ValueError, match="too large"):
        allocate_green_times(
            {"North": 1, "South": 1, "East": 1, "West": 1},
            total_green_sec=161,
            min_green_sec=10,
            max_green_sec=40,
        )
