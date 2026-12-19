"""Deterministic, bounded green-time allocation for a single intersection."""

from __future__ import annotations

import math
from typing import Mapping

from src.traffic_data import DIRECTIONS


def allocate_green_times(
    demand_scores: Mapping[str, float],
    *,
    total_green_sec: int = 100,
    min_green_sec: int = 10,
    max_green_sec: int = 40,
) -> dict[str, int]:
    """Allocate an exact integer green budget in proportion to demand scores."""
    if set(demand_scores) != set(DIRECTIONS):
        raise ValueError("Demand scores must include North, South, East, and West exactly once.")
    if min_green_sec < 0 or max_green_sec < min_green_sec or total_green_sec < 0:
        raise ValueError("Green-time bounds and budget must be non-negative and consistent.")
    if total_green_sec < len(DIRECTIONS) * min_green_sec:
        raise ValueError("Total green budget is too small to meet every approach's minimum.")
    if total_green_sec > len(DIRECTIONS) * max_green_sec:
        raise ValueError("Total green budget is too large for the configured maximum.")

    scores = {direction: float(demand_scores[direction]) for direction in DIRECTIONS}
    if any(not math.isfinite(score) or score < 0 for score in scores.values()):
        raise ValueError("Demand scores must be finite and non-negative.")
    if sum(scores.values()) == 0:
        scores = {direction: 1.0 for direction in DIRECTIONS}

    allocation = {direction: min_green_sec for direction in DIRECTIONS}
    remaining = total_green_sec - sum(allocation.values())
    active = [direction for direction in DIRECTIONS if allocation[direction] < max_green_sec]

    while remaining > 0 and active:
        score_total = sum(scores[direction] for direction in active)
        weights = (
            {direction: scores[direction] / score_total for direction in active}
            if score_total > 0
            else {direction: 1.0 / len(active) for direction in active}
        )
        proposed = {direction: remaining * weights[direction] for direction in active}
        saturated = [
            direction
            for direction in active
            if proposed[direction] >= max_green_sec - allocation[direction]
        ]
        if saturated:
            for direction in saturated:
                capacity = max_green_sec - allocation[direction]
                allocation[direction] += capacity
                remaining -= capacity
                active.remove(direction)
            continue

        floors = {direction: math.floor(proposed[direction]) for direction in active}
        for direction, seconds in floors.items():
            allocation[direction] += seconds
            remaining -= seconds
        for direction in sorted(
            active,
            key=lambda item: (-(proposed[item] - floors[item]), DIRECTIONS.index(item)),
        ):
            if remaining == 0:
                break
            if allocation[direction] < max_green_sec:
                allocation[direction] += 1
                remaining -= 1

    if remaining != 0:
        raise RuntimeError("Unable to allocate the configured green-time budget.")
    return allocation


def fixed_time_baseline(
    *,
    total_green_sec: int = 100,
    min_green_sec: int = 10,
    max_green_sec: int = 40,
) -> dict[str, int]:
    """Return an equal-demand baseline subject to the same allocation constraints."""
    return allocate_green_times(
        {direction: 1.0 for direction in DIRECTIONS},
        total_green_sec=total_green_sec,
        min_green_sec=min_green_sec,
        max_green_sec=max_green_sec,
    )
