"""Deterministic SUMO vehicle demand and route XML generator."""

from __future__ import annotations

import hashlib
import random
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Set, Tuple

from src.config import (
    APPROACH_TO_ENTRY_EDGE,
    NETWORK_CONNECTIONS_FILE,
    NETWORK_EDGES_FILE,
    SCENARIO_PRESET_RATES,
)
from src.schemas import ScenarioConfig, ScenarioPreset


@dataclass(frozen=True)
class RouteDefinition:
    """Named SUMO route with edge sequence and relative selection weight."""

    route_id: str
    approach: str
    edges: Tuple[str, ...]
    weight: float


# Valid routes per approach covering local turns and A<->B corridor movements.
APPROACH_ROUTE_CATALOG: Dict[str, Tuple[RouteDefinition, ...]] = {
    "J_A_north": (
        RouteDefinition("r_JA_N_S", "J_A_north", ("N_A_to_J_A", "J_A_to_S_A"), 0.50),
        RouteDefinition("r_JA_N_W", "J_A_north", ("N_A_to_J_A", "J_A_to_W_A"), 0.20),
        RouteDefinition("r_JA_N_E_B", "J_A_north", ("N_A_to_J_A", "J_A_to_J_B", "J_B_to_E_B"), 0.15),
        RouteDefinition("r_JA_N_N_B", "J_A_north", ("N_A_to_J_A", "J_A_to_J_B", "J_B_to_N_B"), 0.08),
        RouteDefinition("r_JA_N_S_B", "J_A_north", ("N_A_to_J_A", "J_A_to_J_B", "J_B_to_S_B"), 0.07),
    ),
    "J_A_south": (
        RouteDefinition("r_JA_S_N", "J_A_south", ("S_A_to_J_A", "J_A_to_N_A"), 0.50),
        RouteDefinition("r_JA_S_W", "J_A_south", ("S_A_to_J_A", "J_A_to_W_A"), 0.20),
        RouteDefinition("r_JA_S_E_B", "J_A_south", ("S_A_to_J_A", "J_A_to_J_B", "J_B_to_E_B"), 0.15),
        RouteDefinition("r_JA_S_N_B", "J_A_south", ("S_A_to_J_A", "J_A_to_J_B", "J_B_to_N_B"), 0.08),
        RouteDefinition("r_JA_S_S_B", "J_A_south", ("S_A_to_J_A", "J_A_to_J_B", "J_B_to_S_B"), 0.07),
    ),
    "J_A_west": (
        RouteDefinition("r_JA_W_E_B", "J_A_west", ("W_A_to_J_A", "J_A_to_J_B", "J_B_to_E_B"), 0.50),
        RouteDefinition("r_JA_W_N_B", "J_A_west", ("W_A_to_J_A", "J_A_to_J_B", "J_B_to_N_B"), 0.15),
        RouteDefinition("r_JA_W_S_B", "J_A_west", ("W_A_to_J_A", "J_A_to_J_B", "J_B_to_S_B"), 0.15),
        RouteDefinition("r_JA_W_N", "J_A_west", ("W_A_to_J_A", "J_A_to_N_A"), 0.10),
        RouteDefinition("r_JA_W_S", "J_A_west", ("W_A_to_J_A", "J_A_to_S_A"), 0.10),
    ),
    "J_B_north": (
        RouteDefinition("r_JB_N_S", "J_B_north", ("N_B_to_J_B", "J_B_to_S_B"), 0.50),
        RouteDefinition("r_JB_N_E", "J_B_north", ("N_B_to_J_B", "J_B_to_E_B"), 0.20),
        RouteDefinition("r_JB_N_W_A", "J_B_north", ("N_B_to_J_B", "J_B_to_J_A", "J_A_to_W_A"), 0.15),
        RouteDefinition("r_JB_N_N_A", "J_B_north", ("N_B_to_J_B", "J_B_to_J_A", "J_A_to_N_A"), 0.08),
        RouteDefinition("r_JB_N_S_A", "J_B_north", ("N_B_to_J_B", "J_B_to_J_A", "J_A_to_S_A"), 0.07),
    ),
    "J_B_south": (
        RouteDefinition("r_JB_S_N", "J_B_south", ("S_B_to_J_B", "J_B_to_N_B"), 0.50),
        RouteDefinition("r_JB_S_E", "J_B_south", ("S_B_to_J_B", "J_B_to_E_B"), 0.20),
        RouteDefinition("r_JB_S_W_A", "J_B_south", ("S_B_to_J_B", "J_B_to_J_A", "J_A_to_W_A"), 0.15),
        RouteDefinition("r_JB_S_N_A", "J_B_south", ("S_B_to_J_B", "J_B_to_J_A", "J_A_to_N_A"), 0.08),
        RouteDefinition("r_JB_S_S_A", "J_B_south", ("S_B_to_J_B", "J_B_to_J_A", "J_A_to_S_A"), 0.07),
    ),
    "J_B_east": (
        RouteDefinition("r_JB_E_W_A", "J_B_east", ("E_B_to_J_B", "J_B_to_J_A", "J_A_to_W_A"), 0.50),
        RouteDefinition("r_JB_E_N_A", "J_B_east", ("E_B_to_J_B", "J_B_to_J_A", "J_A_to_N_A"), 0.15),
        RouteDefinition("r_JB_E_S_A", "J_B_east", ("E_B_to_J_B", "J_B_to_J_A", "J_A_to_S_A"), 0.15),
        RouteDefinition("r_JB_E_N", "J_B_east", ("E_B_to_J_B", "J_B_to_N_B"), 0.10),
        RouteDefinition("r_JB_E_S", "J_B_east", ("E_B_to_J_B", "J_B_to_S_B"), 0.10),
    ),
}


@dataclass(frozen=True)
class RouteValidationReport:
    """Summary returned after validating a generated SUMO route XML file."""

    route_file: Path
    total_vehicles: int
    car_count: int
    bus_count: int
    approach_counts: Dict[str, int]
    min_depart_sec: Optional[float]
    max_depart_sec: Optional[float]


def get_preset_arrival_rates(
    preset: ScenarioPreset,
    presets_config: Optional[Mapping[str, Mapping[str, float]]] = None,
) -> Dict[str, float]:
    """Return arrival rates (vehicles/hour) for a named scenario preset."""
    source = presets_config or SCENARIO_PRESET_RATES
    if preset.value in source:
        return dict(source[preset.value])
    return dict(source[ScenarioPreset.ASYMMETRIC.value])


def build_scenario_config(
    preset: ScenarioPreset,
    bus_ratio: float = 0.0,
    overrides: Optional[Mapping[str, float]] = None,
) -> ScenarioConfig:
    """Build a validated ScenarioConfig from a preset and optional approach overrides."""
    rates = get_preset_arrival_rates(preset)
    if overrides:
        for approach, rate in overrides.items():
            if approach not in APPROACH_TO_ENTRY_EDGE:
                raise ValueError(f"Unknown approach '{approach}'.")
            rates[approach] = float(rate)
    return ScenarioConfig(preset=preset, arrival_rates_vph=rates, bus_ratio=bus_ratio)


def load_network_topology(
    edges_file: Path = NETWORK_EDGES_FILE,
    connections_file: Path = NETWORK_CONNECTIONS_FILE,
) -> Tuple[Set[str], Set[Tuple[str, str]]]:
    """Parse edge IDs and valid (from_edge, to_edge) transitions from SUMO XML files."""
    if not edges_file.is_file():
        raise FileNotFoundError(f"SUMO edges file not found: {edges_file}")
    if not connections_file.is_file():
        raise FileNotFoundError(f"SUMO connections file not found: {connections_file}")

    edges_root = ET.parse(edges_file).getroot()
    edge_ids: Set[str] = {
        elem.attrib["id"]
        for elem in edges_root.findall("edge")
        if "id" in elem.attrib
    }

    conns_root = ET.parse(connections_file).getroot()
    transitions: Set[Tuple[str, str]] = {
        (elem.attrib["from"], elem.attrib["to"])
        for elem in conns_root.findall("connection")
        if "from" in elem.attrib and "to" in elem.attrib
    }
    return edge_ids, transitions


def validate_route_edges(
    edges: Sequence[str],
    edge_ids: Set[str],
    transitions: Set[Tuple[str, str]],
) -> None:
    """Ensure every edge exists and consecutive edges form valid network connections."""
    if len(edges) < 2:
        raise ValueError(f"Route must contain at least 2 edges, got {edges}.")

    for edge in edges:
        if edge not in edge_ids:
            raise ValueError(f"Route references unknown SUMO edge '{edge}'.")

    for src_edge, dst_edge in zip(edges[:-1], edges[1:]):
        if (src_edge, dst_edge) not in transitions:
            raise ValueError(
                f"Disconnected route transition '{src_edge}' -> '{dst_edge}'."
            )


def _derive_approach_seed(random_seed: int, approach: str) -> int:
    """Derive a cross-process deterministic integer seed per approach."""
    digest = hashlib.sha256(f"{random_seed}:{approach}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], byteorder="big", signed=False)


def _validate_approach_catalog(
    edge_ids: Set[str],
    transitions: Set[Tuple[str, str]],
) -> None:
    """Verify all catalog routes match the SUMO network edge and connection XMLs."""
    for approach, routes in APPROACH_ROUTE_CATALOG.items():
        expected_entry = APPROACH_TO_ENTRY_EDGE[approach]
        for route_def in routes:
            if route_def.edges[0] != expected_entry:
                raise ValueError(
                    f"Route '{route_def.route_id}' must start on '{expected_entry}'."
                )
            validate_route_edges(route_def.edges, edge_ids, transitions)


def generate_route_file(
    scenario: ScenarioConfig,
    duration_sec: int,
    random_seed: int,
    output_path: Path,
    edges_file: Path = NETWORK_EDGES_FILE,
    connections_file: Path = NETWORK_CONNECTIONS_FILE,
) -> Path:
    """Generate a deterministic SUMO .rou.xml file for Junction A and Junction B.

    Args:
        scenario: Traffic arrival rates (vehicles/hour) and vehicle mix configuration.
        duration_sec: Simulation horizon in seconds (vehicles depart in [0, duration_sec)).
        random_seed: Seed guaranteeing identical demand across strategies.
        output_path: Destination .rou.xml path.
        edges_file: Path to SUMO edges XML used for route edge validation.
        connections_file: Path to SUMO connections XML used for transition validation.

    Returns:
        Path to the generated SUMO route XML file.
    """
    if duration_sec <= 0:
        raise ValueError(f"duration_sec must be positive, got {duration_sec}.")
    if random_seed < 0:
        raise ValueError(f"random_seed must be non-negative, got {random_seed}.")

    edge_ids, transitions = load_network_topology(edges_file, connections_file)
    _validate_approach_catalog(edge_ids, transitions)

    for approach in scenario.arrival_rates_vph:
        if approach not in APPROACH_ROUTE_CATALOG:
            raise ValueError(
                f"Unknown entry approach '{approach}'. Valid approaches: {sorted(APPROACH_ROUTE_CATALOG)}."
            )

    # Generate arrivals deterministically per approach, then sort by depart time
    pending_vehicles: List[Tuple[float, str, int, str, str]] = []

    for approach in sorted(scenario.arrival_rates_vph.keys()):
        rate_vph = float(scenario.arrival_rates_vph[approach])
        if rate_vph <= 0.0:
            continue

        rate_per_sec = rate_vph / 3600.0
        rng = random.Random(_derive_approach_seed(random_seed, approach))
        routes = APPROACH_ROUTE_CATALOG[approach]
        weights = [r.weight for r in routes]

        current_time = round(rng.expovariate(rate_per_sec), 2)
        seq = 0
        while current_time < float(duration_sec):
            chosen_route = rng.choices(routes, weights=weights, k=1)[0]
            vtype = "bus" if rng.random() < scenario.bus_ratio else "car"
            pending_vehicles.append(
                (current_time, approach, seq, vtype, chosen_route.route_id)
            )
            seq += 1
            current_time = round(current_time + rng.expovariate(rate_per_sec), 2)

    pending_vehicles.sort(key=lambda item: (item[0], item[1], item[2]))

    routes_root = ET.Element(
        "routes",
        {
            "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
            "xsi:noNamespaceSchemaLocation": "http://sumo.dlr.de/xsd/routes_file.xsd",
        },
    )

    ET.SubElement(
        routes_root,
        "vType",
        {
            "id": "car",
            "vClass": "passenger",
            "accel": "2.6",
            "decel": "4.5",
            "sigma": "0.5",
            "length": "4.5",
            "minGap": "2.5",
            "maxSpeed": "13.89",
            "color": "0.2,0.6,1.0",
        },
    )
    ET.SubElement(
        routes_root,
        "vType",
        {
            "id": "bus",
            "vClass": "bus",
            "accel": "1.2",
            "decel": "4.0",
            "sigma": "0.5",
            "length": "12.0",
            "minGap": "3.0",
            "maxSpeed": "11.11",
            "guiShape": "bus",
            "color": "1.0,0.7,0.1",
        },
    )

    for approach in sorted(APPROACH_ROUTE_CATALOG.keys()):
        for route_def in APPROACH_ROUTE_CATALOG[approach]:
            ET.SubElement(
                routes_root,
                "route",
                {
                    "id": route_def.route_id,
                    "edges": " ".join(route_def.edges),
                },
            )

    for idx, (depart, approach, _seq, vtype, route_id) in enumerate(pending_vehicles):
        ET.SubElement(
            routes_root,
            "vehicle",
            {
                "id": f"veh_{idx:05d}_{vtype}",
                "type": vtype,
                "route": route_id,
                "depart": f"{depart:.2f}",
                "departLane": "best",
                "departSpeed": "max",
            },
        )

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tree = ET.ElementTree(routes_root)
    ET.indent(tree, space="    ")
    tree.write(output_path, encoding="utf-8", xml_declaration=True)
    return output_path


def validate_route_file(
    route_file: Path,
    duration_sec: Optional[int] = None,
    edges_file: Path = NETWORK_EDGES_FILE,
    connections_file: Path = NETWORK_CONNECTIONS_FILE,
) -> RouteValidationReport:
    """Statically validate XML structure, vehicle IDs, depart ordering, and route edges."""
    route_file = Path(route_file)
    if not route_file.is_file():
        raise FileNotFoundError(f"Route file not found: {route_file}")

    edge_ids, transitions = load_network_topology(edges_file, connections_file)
    root = ET.parse(route_file).getroot()
    if root.tag != "routes":
        raise ValueError(f"Expected <routes> root element, got <{root.tag}>.")

    vtypes = {
        elem.attrib["id"]
        for elem in root.findall("vType")
        if "id" in elem.attrib
    }
    if "car" not in vtypes:
        raise ValueError("Route file must define 'car' <vType>.")

    route_edges_by_id: Dict[str, List[str]] = {}
    for elem in root.findall("route"):
        rid = elem.attrib.get("id")
        edges_str = elem.attrib.get("edges", "")
        if not rid or not edges_str.strip():
            raise ValueError("Encountered <route> element missing 'id' or 'edges'.")
        edges = edges_str.split()
        validate_route_edges(edges, edge_ids, transitions)
        route_edges_by_id[rid] = edges

    entry_edge_to_approach = {v: k for k, v in APPROACH_TO_ENTRY_EDGE.items()}
    seen_ids: Set[str] = set()
    approach_counts: Dict[str, int] = {k: 0 for k in APPROACH_TO_ENTRY_EDGE}
    car_count = 0
    bus_count = 0
    prev_depart = -1.0
    min_depart: Optional[float] = None
    max_depart: Optional[float] = None

    for veh in root.findall("vehicle"):
        vid = veh.attrib.get("id")
        vtype = veh.attrib.get("type")
        rid = veh.attrib.get("route")
        depart_raw = veh.attrib.get("depart")

        if not vid or not vtype or not rid or depart_raw is None:
            raise ValueError("Vehicle element missing required attributes.")
        if vid in seen_ids:
            raise ValueError(f"Duplicate vehicle ID detected: '{vid}'.")
        seen_ids.add(vid)

        if vtype not in vtypes:
            raise ValueError(f"Vehicle '{vid}' references undefined vType '{vtype}'.")
        if rid not in route_edges_by_id:
            raise ValueError(f"Vehicle '{vid}' references undefined route '{rid}'.")

        depart = float(depart_raw)
        if depart < 0.0:
            raise ValueError(f"Vehicle '{vid}' has negative depart time: {depart}.")
        if duration_sec is not None and depart >= float(duration_sec):
            raise ValueError(
                f"Vehicle '{vid}' depart={depart} exceeds duration_sec={duration_sec}."
            )
        if depart < prev_depart:
            raise ValueError(
                f"Vehicle depart times must be non-decreasing ({depart} < {prev_depart})."
            )
        prev_depart = depart

        if min_depart is None or depart < min_depart:
            min_depart = depart
        if max_depart is None or depart > max_depart:
            max_depart = depart

        if vtype == "car":
            car_count += 1
        elif vtype == "bus":
            bus_count += 1

        entry_edge = route_edges_by_id[rid][0]
        approach = entry_edge_to_approach.get(entry_edge)
        if approach is not None:
            approach_counts[approach] += 1

    return RouteValidationReport(
        route_file=route_file,
        total_vehicles=len(seen_ids),
        car_count=car_count,
        bus_count=bus_count,
        approach_counts=approach_counts,
        min_depart_sec=min_depart,
        max_depart_sec=max_depart,
    )
