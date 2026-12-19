"""Validation and explainable analysis for single-intersection observations."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Mapping, Sequence

import pandas as pd


DIRECTIONS = ("North", "South", "East", "West")
REQUIRED_COLUMNS = ("direction", "vehicle_count", "avg_waiting_time_sec")
OPTIONAL_COLUMNS = ("queue_length", "observation_interval_sec", "timestamp")
DEFAULT_DEMAND_WEIGHTS = {
    "vehicle_count": 0.5,
    "avg_waiting_time_sec": 0.3,
    "queue_length": 0.2,
}


class TrafficDataValidationError(ValueError):
    """Raised when an uploaded or manually entered traffic table is invalid."""


@dataclass(frozen=True)
class ApproachObservation:
    """Validated observation for one of the four intersection approaches."""

    direction: str
    vehicle_count: int
    avg_waiting_time_sec: float
    queue_length: int | None = None
    observation_interval_sec: float | None = None
    timestamp: str | None = None


def validate_traffic_data(data: pd.DataFrame) -> list[ApproachObservation]:
    """Validate one observation row per direction without filling missing values."""
    if not isinstance(data, pd.DataFrame) or data.empty:
        raise TrafficDataValidationError("Provide a CSV or table with four direction rows.")

    normalized_columns = [str(column).strip().lower() for column in data.columns]
    if len(set(normalized_columns)) != len(normalized_columns):
        raise TrafficDataValidationError("Column names must be unique (ignoring case and spaces).")
    frame = data.copy()
    frame.columns = normalized_columns

    missing_columns = [name for name in REQUIRED_COLUMNS if name not in frame.columns]
    if missing_columns:
        raise TrafficDataValidationError(
            "Missing required column(s): " + ", ".join(missing_columns) + "."
        )

    allowed = set(REQUIRED_COLUMNS + OPTIONAL_COLUMNS)
    extra_columns = [name for name in frame.columns if name not in allowed]
    if extra_columns:
        raise TrafficDataValidationError(
            "Unsupported column(s): " + ", ".join(extra_columns) + "."
        )
    if len(frame) != len(DIRECTIONS):
        raise TrafficDataValidationError(
            f"Expected exactly four rows, one per direction; received {len(frame)}."
        )

    directions = frame["direction"].astype("string").str.strip().str.title()
    invalid_directions = sorted(set(directions.dropna()) - set(DIRECTIONS))
    if invalid_directions or directions.isna().any() or directions.eq("").any():
        invalid_text = ", ".join(invalid_directions) if invalid_directions else "blank value"
        raise TrafficDataValidationError(
            f"Directions must be North, South, East, and West; invalid: {invalid_text}."
        )
    duplicates = directions[directions.duplicated(keep=False)].unique().tolist()
    missing_directions = [direction for direction in DIRECTIONS if direction not in set(directions)]
    if duplicates or missing_directions:
        details = []
        if duplicates:
            details.append("duplicate direction(s): " + ", ".join(duplicates))
        if missing_directions:
            details.append("missing direction(s): " + ", ".join(missing_directions))
        raise TrafficDataValidationError("; ".join(details) + ".")

    frame["direction"] = directions
    observations: list[ApproachObservation] = []
    for row in frame.to_dict(orient="records"):
        direction = str(row["direction"])
        vehicle_count = _number(row["vehicle_count"], direction, "vehicle_count")
        if vehicle_count < 0 or not vehicle_count.is_integer():
            raise TrafficDataValidationError(
                f"{direction}: vehicle_count must be a non-negative integer."
            )
        waiting = _number(row["avg_waiting_time_sec"], direction, "avg_waiting_time_sec")
        if waiting < 0:
            raise TrafficDataValidationError(
                f"{direction}: avg_waiting_time_sec must be non-negative."
            )

        queue = None
        if "queue_length" in frame.columns:
            queue_value = _number(row["queue_length"], direction, "queue_length")
            if queue_value < 0 or not queue_value.is_integer():
                raise TrafficDataValidationError(
                    f"{direction}: queue_length must be a non-negative integer."
                )
            queue = int(queue_value)

        interval = None
        if "observation_interval_sec" in frame.columns:
            interval = _number(
                row["observation_interval_sec"], direction, "observation_interval_sec"
            )
            if interval <= 0:
                raise TrafficDataValidationError(
                    f"{direction}: observation_interval_sec must be greater than zero."
                )

        timestamp = None
        if "timestamp" in frame.columns:
            timestamp_value = row["timestamp"]
            if pd.isna(timestamp_value) or not str(timestamp_value).strip():
                raise TrafficDataValidationError(f"{direction}: timestamp cannot be blank.")
            timestamp = str(timestamp_value).strip()
            if pd.isna(pd.to_datetime(timestamp, errors="coerce")):
                raise TrafficDataValidationError(
                    f"{direction}: timestamp must be a recognizable date/time."
                )

        observations.append(
            ApproachObservation(
                direction=direction,
                vehicle_count=int(vehicle_count),
                avg_waiting_time_sec=waiting,
                queue_length=queue,
                observation_interval_sec=interval,
                timestamp=timestamp,
            )
        )

    order = {direction: index for index, direction in enumerate(DIRECTIONS)}
    return sorted(observations, key=lambda item: order[item.direction])


def _number(value: object, direction: str, field: str) -> float:
    if pd.isna(value):
        raise TrafficDataValidationError(f"{direction}: {field} is required when the column exists.")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise TrafficDataValidationError(f"{direction}: {field} must be numeric.") from exc
    if not math.isfinite(result):
        raise TrafficDataValidationError(f"{direction}: {field} must be a finite number.")
    return result


def analyze_traffic(
    observations: Sequence[ApproachObservation],
    *,
    demand_weights: Mapping[str, float] | None = None,
    congestion_threshold: float = 0.65,
) -> list[dict[str, object]]:
    """Rank approaches from normalized observations and explain any congestion flag.

    Default score weights are vehicle count 0.5, waiting time 0.3, and queue
    length 0.2. If queue length is not supplied, the remaining weights are
    renormalized; no unobserved values are imputed.
    """
    if len(observations) != len(DIRECTIONS) or {
        item.direction for item in observations
    } != set(DIRECTIONS):
        raise ValueError("Analysis requires one validated observation per direction.")
    if not 0.0 <= congestion_threshold <= 1.0:
        raise ValueError("congestion_threshold must be between 0 and 1.")

    supplied_weights = dict(demand_weights or DEFAULT_DEMAND_WEIGHTS)
    available = ["vehicle_count", "avg_waiting_time_sec"]
    if all(item.queue_length is not None for item in observations):
        available.append("queue_length")
    unknown = set(supplied_weights) - set(DEFAULT_DEMAND_WEIGHTS)
    if unknown:
        raise ValueError("Unknown demand weight(s): " + ", ".join(sorted(unknown)))
    weights = {field: float(supplied_weights.get(field, 0.0)) for field in available}
    if any(not math.isfinite(value) or value < 0 for value in weights.values()):
        raise ValueError("Demand weights must be finite and non-negative.")
    weight_total = sum(weights.values())
    if weight_total <= 0:
        raise ValueError("At least one available demand weight must be greater than zero.")
    weights = {field: value / weight_total for field, value in weights.items()}

    raw_values: dict[str, list[float]] = {
        field: [
            float(getattr(item, field))
            for item in observations
        ]
        for field in available
    }
    maxima = {field: max(values) for field, values in raw_values.items()}
    normalized = {
        field: [
            value / maxima[field] if maxima[field] > 0 else 0.0
            for value in raw_values[field]
        ]
        for field in available
    }
    total_vehicles = sum(item.vehicle_count for item in observations)
    scores = [
        sum(weights[field] * normalized[field][index] for field in available)
        for index in range(len(observations))
    ]
    ranks = {
        direction: rank + 1
        for rank, (direction, _) in enumerate(
            sorted(
                zip((item.direction for item in observations), scores),
                key=lambda pair: (-pair[1], pair[0]),
            )
        )
    }

    results: list[dict[str, object]] = []
    for index, item in enumerate(observations):
        reasons = []
        if item.vehicle_count > 0:
            reasons.append(f"{item.vehicle_count} observed vehicles")
        if item.avg_waiting_time_sec > 0:
            reasons.append(f"{item.avg_waiting_time_sec:g}s average wait")
        if item.queue_length is not None and item.queue_length > 0:
            reasons.append(f"{item.queue_length} queued vehicles")
        congested = scores[index] >= congestion_threshold
        reason = (
            "Congestion indicator: " + " and ".join(reasons) + "."
            if congested and reasons
            else (
                "Congestion indicator is below the configured threshold."
                if not congested
                else "No positive demand values were observed."
            )
        )
        row = asdict(item)
        row.update(
            {
                "vehicle_share_pct": round(
                    item.vehicle_count / total_vehicles * 100.0 if total_vehicles else 0.0,
                    1,
                ),
                "demand_score": round(scores[index], 4),
                "demand_rank": ranks[item.direction],
                "is_congested": congested,
                "congestion_reason": reason,
            }
        )
        results.append(row)
    return results


