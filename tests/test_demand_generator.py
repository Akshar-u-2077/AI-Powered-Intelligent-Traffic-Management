"""Unit and static validation tests for SUMO network XMLs and demand generator."""

import math
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from src.config import (
    APPROACH_TO_ENTRY_EDGE,
    NETWORK_CONNECTIONS_FILE,
    NETWORK_EDGES_FILE,
    NETWORK_NODES_FILE,
    SIMULATION_CONFIG_FILE,
)
from src.demand_generator import (
    build_scenario_config,
    generate_route_file,
    get_preset_arrival_rates,
    load_network_topology,
    validate_route_file,
)
from src.schemas import ScenarioConfig, ScenarioPreset


def test_sumo_network_xml_topology_and_geometry() -> None:
    """Validate nodes, 300m connecting arterial, lanes, and connection integrity."""
    nodes_root = ET.parse(NETWORK_NODES_FILE).getroot()
    nodes = {n.attrib["id"]: n.attrib for n in nodes_root.findall("node")}

    assert "J_A" in nodes and "J_B" in nodes
    assert nodes["J_A"]["type"] == "traffic_light"
    assert nodes["J_B"]["type"] == "traffic_light"
    assert nodes["J_A"]["tl"] == "J_A"
    assert nodes["J_B"]["tl"] == "J_B"

    dx = float(nodes["J_B"]["x"]) - float(nodes["J_A"]["x"])
    dy = float(nodes["J_B"]["y"]) - float(nodes["J_A"]["y"])
    assert math.isclose(math.hypot(dx, dy), 300.0, rel_tol=1e-6)

    edges_root = ET.parse(NETWORK_EDGES_FILE).getroot()
    edges = {e.attrib["id"]: e.attrib for e in edges_root.findall("edge")}
    assert "J_A_to_J_B" in edges and "J_B_to_J_A" in edges
    assert int(edges["J_A_to_J_B"]["numLanes"]) >= 2
    assert int(edges["J_B_to_J_A"]["numLanes"]) >= 2

    for edge_id, attrs in edges.items():
        assert attrs["from"] in nodes, f"Edge {edge_id} references unknown from-node."
        assert attrs["to"] in nodes, f"Edge {edge_id} references unknown to-node."

    edge_ids, transitions = load_network_topology()
    assert len(edge_ids) == 14
    assert len(transitions) == 24
    assert SIMULATION_CONFIG_FILE.is_file()


@pytest.mark.parametrize(
    "preset",
    [
        ScenarioPreset.BALANCED,
        ScenarioPreset.ASYMMETRIC,
        ScenarioPreset.CORRIDOR_SURGE,
        ScenarioPreset.PEAK_RUSH_HOUR,
    ],
)
def test_preset_arrival_rates_non_negative(preset: ScenarioPreset) -> None:
    """All predefined presets should return six non-negative approach rates."""
    rates = get_preset_arrival_rates(preset)
    assert set(rates.keys()) == set(APPROACH_TO_ENTRY_EDGE.keys())
    assert all(rate >= 0.0 for rate in rates.values())


def test_generate_route_file_and_static_validation(tmp_path: Path) -> None:
    """Generated route XML must be valid, unique-ID, edge-valid, and bounded in duration."""
    scenario = build_scenario_config(ScenarioPreset.BALANCED, bus_ratio=0.1)
    out_file = tmp_path / "balanced.rou.xml"

    generated = generate_route_file(
        scenario=scenario,
        duration_sec=360,
        random_seed=42,
        output_path=out_file,
    )
    assert generated.is_file()

    report = validate_route_file(generated, duration_sec=360)
    assert report.total_vehicles > 0
    assert report.car_count + report.bus_count == report.total_vehicles
    assert report.bus_count > 0
    assert report.min_depart_sec is not None and report.min_depart_sec >= 0.0
    assert report.max_depart_sec is not None and report.max_depart_sec < 360.0
    assert all(count > 0 for count in report.approach_counts.values())


def test_deterministic_generation_same_seed(tmp_path: Path) -> None:
    """Identical scenario, duration, and seed must produce byte-identical route XML."""
    scenario = build_scenario_config(ScenarioPreset.ASYMMETRIC)
    out_a = generate_route_file(scenario, 600, 123, tmp_path / "run_a.rou.xml")
    out_b = generate_route_file(scenario, 600, 123, tmp_path / "run_b.rou.xml")

    assert out_a.read_text(encoding="utf-8") == out_b.read_text(encoding="utf-8")


def test_different_seeds_produce_different_demand(tmp_path: Path) -> None:
    """Different random seeds must produce distinct arrival schedules."""
    scenario = build_scenario_config(ScenarioPreset.ASYMMETRIC)
    out_a = generate_route_file(scenario, 600, 101, tmp_path / "seed_101.rou.xml")
    out_b = generate_route_file(scenario, 600, 202, tmp_path / "seed_202.rou.xml")

    assert out_a.read_text(encoding="utf-8") != out_b.read_text(encoding="utf-8")


def test_scenario_arrival_rates_and_zero_rate_handling(tmp_path: Path) -> None:
    """Arrival counts should reflect configured per-approach rates including zero rate."""
    custom_rates = {
        "J_A_north": 1200.0,
        "J_A_south": 0.0,
        "J_A_west": 120.0,
        "J_B_north": 300.0,
        "J_B_south": 300.0,
        "J_B_east": 300.0,
    }
    scenario = ScenarioConfig(preset=ScenarioPreset.CUSTOM, arrival_rates_vph=custom_rates)
    out_file = generate_route_file(scenario, 600, 7, tmp_path / "custom.rou.xml")

    report = validate_route_file(out_file, duration_sec=600)
    assert report.approach_counts["J_A_south"] == 0
    assert report.approach_counts["J_A_north"] > report.approach_counts["J_A_west"] * 3


def test_corridor_surge_preset_emphasizes_west_approach(tmp_path: Path) -> None:
    """Corridor Surge preset should generate highest arrivals on J_A_west."""
    scenario = build_scenario_config(ScenarioPreset.CORRIDOR_SURGE)
    out_file = generate_route_file(scenario, 600, 42, tmp_path / "surge.rou.xml")
    report = validate_route_file(out_file, duration_sec=600)

    assert report.approach_counts["J_A_west"] > report.approach_counts["J_A_north"]
    assert report.approach_counts["J_A_west"] > report.approach_counts["J_B_east"]


def test_unknown_approach_raises_value_error(tmp_path: Path) -> None:
    """Supplying an invalid approach key should fail fast with ValueError."""
    bad_scenario = ScenarioConfig(
        preset=ScenarioPreset.CUSTOM,
        arrival_rates_vph={"J_X_invalid": 300.0},
    )
    with pytest.raises(ValueError, match="Unknown entry approach"):
        generate_route_file(bad_scenario, 300, 42, tmp_path / "bad.rou.xml")
