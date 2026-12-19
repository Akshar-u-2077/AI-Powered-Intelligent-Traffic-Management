"""Unit tests for What-If scenario generation and comparison."""

from src.scenarios import (
    SCENARIO_BALANCED,
    SCENARIO_CUSTOM,
    SCENARIO_PEAK_HOUR,
    SCENARIO_REDUCED,
    SCENARIO_SURGE,
    build_scenario_observations,
    compare_scenarios,
    observations_to_dataframe,
)
from src.traffic_data import ApproachObservation, DEFAULT_DEMAND_WEIGHTS, DIRECTIONS


def _base_observations(*, include_queue: bool = True) -> list[ApproachObservation]:
    return [
        ApproachObservation("North", 40, 60.0, 12 if include_queue else None),
        ApproachObservation("South", 20, 30.0, 6 if include_queue else None),
        ApproachObservation("East", 80, 90.0, 22 if include_queue else None),
        ApproachObservation("West", 20, 20.0, 4 if include_queue else None),
    ]


def test_balanced_and_peak_hour_presets_load_synthetic_data() -> None:
    base = _base_observations()
    bal_obs, _, bal_synth = build_scenario_observations(base, SCENARIO_BALANCED)
    peak_obs, _, peak_synth = build_scenario_observations(base, SCENARIO_PEAK_HOUR)

    assert bal_synth is True
    assert peak_synth is True
    assert [o.direction for o in bal_obs] == list(DIRECTIONS)
    assert sum(o.vehicle_count for o in peak_obs) > sum(o.vehicle_count for o in bal_obs)


def test_surge_scales_only_selected_direction_by_50_percent() -> None:
    base = _base_observations()
    scen_obs, _, synth = build_scenario_observations(
        base, SCENARIO_SURGE, surge_direction="North"
    )
    by_dir = {o.direction: o for o in scen_obs}

    assert synth is False
    assert by_dir["North"].vehicle_count == 60
    assert by_dir["North"].avg_waiting_time_sec == 90.0
    assert by_dir["North"].queue_length == 18
    assert by_dir["East"].vehicle_count == 80
    assert by_dir["West"].queue_length == 4


def test_reduced_scales_all_directions_and_preserves_missing_queue() -> None:
    base = _base_observations(include_queue=False)
    scen_obs, _, synth = build_scenario_observations(base, SCENARIO_REDUCED)

    assert synth is False
    assert [o.vehicle_count for o in scen_obs] == [20, 10, 40, 10]
    assert all(o.queue_length is None for o in scen_obs)
    df = observations_to_dataframe(scen_obs)
    assert "queue_length" not in df.columns


def test_custom_scenario_applies_per_direction_multipliers() -> None:
    base = _base_observations()
    scen_obs, desc, _ = build_scenario_observations(
        base,
        SCENARIO_CUSTOM,
        custom_multipliers={"North": 2.0, "South": 1.0, "East": 0.5, "West": 1.5},
    )
    by_dir = {o.direction: o for o in scen_obs}

    assert "Custom" in desc
    assert by_dir["North"].vehicle_count == 80
    assert by_dir["East"].vehicle_count == 40
    assert by_dir["West"].vehicle_count == 30


def test_compare_scenarios_returns_bounded_allocations() -> None:
    base = _base_observations()
    scen_obs, _, _ = build_scenario_observations(
        base, SCENARIO_SURGE, surge_direction="East"
    )
    comp = compare_scenarios(
        base,
        scen_obs,
        demand_weights=DEFAULT_DEMAND_WEIGHTS,
        congestion_threshold=0.65,
        total_green_sec=100,
        min_green_sec=10,
        max_green_sec=40,
    )

    assert sum(comp["current_green"].values()) == 100
    assert sum(comp["scenario_green"].values()) == 100
    assert all(10 <= v <= 40 for v in comp["scenario_green"].values())
    assert comp["scenario_total_vehicles"] == 200
    assert len(comp["comparison_rows"]) == 4
