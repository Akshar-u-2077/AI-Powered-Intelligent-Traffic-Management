"""Focused validation and analysis tests for static intersection data."""

import pandas as pd
import pytest

from src.traffic_data import (
    TrafficDataValidationError,
    analyze_traffic,
    validate_traffic_data,
)


def _sample_frame() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"direction": "North", "vehicle_count": 40, "avg_waiting_time_sec": 30, "queue_length": 8},
            {"direction": "South", "vehicle_count": 20, "avg_waiting_time_sec": 15, "queue_length": 4},
            {"direction": "East", "vehicle_count": 80, "avg_waiting_time_sec": 60, "queue_length": 16},
            {"direction": "West", "vehicle_count": 10, "avg_waiting_time_sec": 10, "queue_length": 2},
        ]
    )


def test_valid_data_is_ordered_and_demand_ranking_is_explainable() -> None:
    observations = validate_traffic_data(_sample_frame().iloc[::-1])

    assert [item.direction for item in observations] == ["North", "South", "East", "West"]
    result = analyze_traffic(observations)
    east = next(row for row in result if row["direction"] == "East")
    assert east["demand_rank"] == 1
    assert east["vehicle_share_pct"] == 53.3
    assert east["is_congested"] is True
    assert "80 observed vehicles" in east["congestion_reason"]


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (lambda frame: frame.drop(index=0), "exactly four rows"),
        (lambda frame: frame.assign(direction=["North", "North", "East", "West"]), "duplicate"),
        (lambda frame: frame.assign(vehicle_count=[4, -1, 2, 1]), "non-negative integer"),
        (lambda frame: frame.assign(avg_waiting_time_sec=[1, 2, float("nan"), 4]), "required"),
    ],
)
def test_invalid_observations_are_rejected(mutation, message: str) -> None:
    with pytest.raises(TrafficDataValidationError, match=message):
        validate_traffic_data(mutation(_sample_frame()))


def test_missing_queue_is_not_fabricated_and_weights_are_renormalized() -> None:
    frame = _sample_frame().drop(columns="queue_length")

    observations = validate_traffic_data(frame)
    result = analyze_traffic(observations)

    assert all(item.queue_length is None for item in observations)
    assert all(row["queue_length"] is None for row in result)
    assert next(row for row in result if row["direction"] == "East")["demand_rank"] == 1
