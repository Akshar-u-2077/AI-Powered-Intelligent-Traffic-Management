"""What-If scenario generation and comparison for single-intersection analysis."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping, Sequence

import pandas as pd

from src.signal_optimizer import allocate_green_times, fixed_time_baseline
from src.traffic_data import (
    ApproachObservation,
    DIRECTIONS,
    analyze_traffic,
    validate_traffic_data,
)

SCENARIO_BALANCED = "Balanced Traffic"
SCENARIO_PEAK_HOUR = "Peak-Hour Traffic"
SCENARIO_SURGE = "Sudden Traffic Surge (+50% on a selected direction)"
SCENARIO_REDUCED = "Reduced Traffic (-50% across all directions)"
SCENARIO_CUSTOM = "Custom Scenario"

SCENARIO_NAMES = (
    SCENARIO_BALANCED,
    SCENARIO_PEAK_HOUR,
    SCENARIO_SURGE,
    SCENARIO_REDUCED,
    SCENARIO_CUSTOM,
)

_SAMPLE_DIR = Path(__file__).resolve().parent.parent / "data" / "samples"
_PRESET_FILES = {
    SCENARIO_BALANCED: _SAMPLE_DIR / "balanced_traffic.csv",
    SCENARIO_PEAK_HOUR: _SAMPLE_DIR / "peak_hour_congestion.csv",
}


def _scale_observation(item: ApproachObservation, factor: float) -> ApproachObservation:
    """Scale traffic metrics by a non-negative factor without fabricating missing fields."""
    if factor < 0:
        raise ValueError("Scenario multiplier must be non-negative.")
    scaled_queue = int(round(item.queue_length * factor)) if item.queue_length is not None else None
    return ApproachObservation(
        direction=item.direction,
        vehicle_count=int(round(item.vehicle_count * factor)),
        avg_waiting_time_sec=round(item.avg_waiting_time_sec * factor, 1),
        queue_length=scaled_queue,
        observation_interval_sec=item.observation_interval_sec,
        timestamp=item.timestamp,
    )


def build_scenario_observations(
    base_observations: Sequence[ApproachObservation],
    scenario_name: str,
    *,
    surge_direction: str = "East",
    custom_multipliers: Mapping[str, float] | None = None,
) -> tuple[list[ApproachObservation], str, bool]:
    """Generate validated scenario observations plus description and synthetic flag.

    Returns ``(observations, description, uses_synthetic_preset)``.
    """
    if scenario_name in _PRESET_FILES:
        preset_df = pd.read_csv(_PRESET_FILES[scenario_name])
        preset_obs = validate_traffic_data(preset_df)
        desc = (
            "Synthetic balanced baseline across all four approaches."
            if scenario_name == SCENARIO_BALANCED
            else "Synthetic peak-hour congestion across all four approaches."
        )
        return preset_obs, desc, True

    if scenario_name == SCENARIO_SURGE:
        if surge_direction not in DIRECTIONS:
            raise ValueError(f"surge_direction must be one of {', '.join(DIRECTIONS)}.")
        scenario_obs = [
            _scale_observation(item, 1.5) if item.direction == surge_direction else item
            for item in base_observations
        ]
        desc = (
            f"+50% surge applied to {surge_direction} vehicle count, waiting time, "
            "and queue length (when present); other approaches unchanged."
        )
        return scenario_obs, desc, False

    if scenario_name == SCENARIO_REDUCED:
        scenario_obs = [_scale_observation(item, 0.5) for item in base_observations]
        desc = (
            "-50% reduction applied to vehicle count, waiting time, and queue length "
            "(when present) across all four approaches."
        )
        return scenario_obs, desc, False

    if scenario_name == SCENARIO_CUSTOM:
        multipliers = custom_multipliers or {}
        scenario_obs = [
            _scale_observation(item, float(multipliers.get(item.direction, 1.0)))
            for item in base_observations
        ]
        summary = ", ".join(
            f"{item.direction} {float(multipliers.get(item.direction, 1.0)):.1f}x"
            for item in base_observations
        )
        return scenario_obs, f"Custom per-approach multipliers: {summary}.", False

    raise ValueError(f"Unknown scenario: {scenario_name}")


def observations_to_dataframe(observations: Sequence[ApproachObservation]) -> pd.DataFrame:
    """Convert validated observations back to a DataFrame without inventing optional columns."""
    rows: list[dict[str, object]] = []
    for item in observations:
        row: dict[str, object] = {
            "direction": item.direction,
            "vehicle_count": item.vehicle_count,
            "avg_waiting_time_sec": item.avg_waiting_time_sec,
        }
        if item.queue_length is not None:
            row["queue_length"] = item.queue_length
        if item.observation_interval_sec is not None:
            row["observation_interval_sec"] = item.observation_interval_sec
        if item.timestamp is not None:
            row["timestamp"] = item.timestamp
        rows.append(row)
    return pd.DataFrame(rows)


def compare_scenarios(
    current_observations: Sequence[ApproachObservation],
    scenario_observations: Sequence[ApproachObservation],
    *,
    demand_weights: Mapping[str, float],
    congestion_threshold: float,
    total_green_sec: int,
    min_green_sec: int,
    max_green_sec: int,
) -> dict[str, object]:
    """Compare current and what-if scenario demand rankings and bounded green allocations."""
    current_analysis = analyze_traffic(
        current_observations,
        demand_weights=demand_weights,
        congestion_threshold=congestion_threshold,
    )
    scenario_analysis = analyze_traffic(
        scenario_observations,
        demand_weights=demand_weights,
        congestion_threshold=congestion_threshold,
    )
    current_scores = {str(r["direction"]): float(r["demand_score"]) for r in current_analysis}
    scenario_scores = {str(r["direction"]): float(r["demand_score"]) for r in scenario_analysis}

    baseline = fixed_time_baseline(
        total_green_sec=total_green_sec,
        min_green_sec=min_green_sec,
        max_green_sec=max_green_sec,
    )
    current_green = allocate_green_times(
        current_scores,
        total_green_sec=total_green_sec,
        min_green_sec=min_green_sec,
        max_green_sec=max_green_sec,
    )
    scenario_green = allocate_green_times(
        scenario_scores,
        total_green_sec=total_green_sec,
        min_green_sec=min_green_sec,
        max_green_sec=max_green_sec,
    )

    cur_by_dir = {str(r["direction"]): r for r in current_analysis}
    scen_by_dir = {str(r["direction"]): r for r in scenario_analysis}

    comparison_rows: list[dict[str, object]] = []
    for direction in DIRECTIONS:
        cur = cur_by_dir[direction]
        scen = scen_by_dir[direction]
        comparison_rows.append(
            {
                "Approach": direction,
                "Current Vehicles": int(cur["vehicle_count"]),
                "Scenario Vehicles": int(scen["vehicle_count"]),
                "Vehicle Delta": int(scen["vehicle_count"]) - int(cur["vehicle_count"]),
                "Current Score": float(cur["demand_score"]),
                "Scenario Score": float(scen["demand_score"]),
                "Current Rank": int(cur["demand_rank"]),
                "Scenario Rank": int(scen["demand_rank"]),
                "Baseline Green (s)": baseline[direction],
                "Current Green (s)": current_green[direction],
                "Scenario Green (s)": scenario_green[direction],
                "Green Shift (s)": scenario_green[direction] - current_green[direction],
            }
        )

    current_priority = max(
        current_analysis,
        key=lambda row: (float(row["demand_score"]), str(row["direction"])),
    )
    scenario_priority = max(
        scenario_analysis,
        key=lambda row: (float(row["demand_score"]), str(row["direction"])),
    )

    return {
        "current_analysis": current_analysis,
        "scenario_analysis": scenario_analysis,
        "baseline": baseline,
        "current_green": current_green,
        "scenario_green": scenario_green,
        "current_priority": str(current_priority["direction"]),
        "scenario_priority": str(scenario_priority["direction"]),
        "current_total_vehicles": sum(item.vehicle_count for item in current_observations),
        "scenario_total_vehicles": sum(item.vehicle_count for item in scenario_observations),
        "current_congested": [str(r["direction"]) for r in current_analysis if r["is_congested"]],
        "scenario_congested": [str(r["direction"]) for r in scenario_analysis if r["is_congested"]],
        "comparison_rows": comparison_rows,
    }
