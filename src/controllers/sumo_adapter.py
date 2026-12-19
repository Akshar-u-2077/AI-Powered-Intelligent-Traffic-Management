"""Adapter translating controller SignalPhase decisions to compiled SUMO phases."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Tuple

from src.schemas import SignalPhase


def _classify_edge_orientation(shape_attr: str) -> str:
    """Classify an edge as 'NS' or 'EW' from its SUMO shape coordinate string."""
    points = []
    for pair in shape_attr.strip().split():
        x_str, y_str = pair.split(",")[:2]
        points.append((float(x_str), float(y_str)))
    if len(points) < 2:
        raise ValueError(f"Edge shape must have at least 2 points, got '{shape_attr}'.")
    dx = abs(points[-1][0] - points[0][0])
    dy = abs(points[-1][1] - points[0][1])
    return "NS" if dy >= dx else "EW"


def _classify_phase_state(
    state_str: str,
    link_orientations: Mapping[int, str],
) -> SignalPhase | None:
    """Infer SignalPhase from a SUMO tlLogic phase state string and link orientations."""
    ns_chars = {
        state_str[idx]
        for idx, orient in link_orientations.items()
        if orient == "NS" and idx < len(state_str)
    }
    ew_chars = {
        state_str[idx]
        for idx, orient in link_orientations.items()
        if orient == "EW" and idx < len(state_str)
    }

    ns_green = bool(ns_chars & {"G", "g"})
    ns_yellow = bool(ns_chars & {"y", "Y"})
    ew_green = bool(ew_chars & {"G", "g"})
    ew_yellow = bool(ew_chars & {"y", "Y"})

    if ns_green and not ew_green and not ew_yellow and not ns_yellow:
        return SignalPhase.NS_GREEN
    if ns_yellow and not ew_green and not ew_yellow:
        return SignalPhase.NS_YELLOW
    if ew_green and not ns_green and not ns_yellow and not ew_yellow:
        return SignalPhase.EW_GREEN
    if ew_yellow and not ns_green and not ns_yellow:
        return SignalPhase.EW_YELLOW
    return None


def inspect_tl_phases_from_net_xml(
    net_file: Path,
) -> Dict[str, Dict[SignalPhase, int]]:
    """Inspect a compiled SUMO network.net.xml and map SignalPhase -> SUMO phase index.

    This reads actual edge geometries, controlled <connection> linkIndex values, and
    <tlLogic> phase state strings so no link ordering is ever assumed.
    """
    net_file = Path(net_file)
    if not net_file.is_file():
        raise FileNotFoundError(f"Compiled SUMO network file not found: {net_file}")

    root = ET.parse(net_file).getroot()

    # Map edge ID -> 'NS' or 'EW' from lane shape (or edge shape)
    edge_orientation: Dict[str, str] = {}
    for edge in root.findall("edge"):
        eid = edge.attrib.get("id")
        if not eid or edge.attrib.get("function") == "internal":
            continue
        shape = edge.attrib.get("shape")
        if not shape:
            lane = edge.find("lane")
            if lane is not None:
                shape = lane.attrib.get("shape")
        if shape:
            edge_orientation[eid] = _classify_edge_orientation(shape)

    # Map tl_id -> {linkIndex: 'NS' | 'EW'}
    tl_link_orientations: Dict[str, Dict[int, str]] = {}
    for conn in root.findall("connection"):
        tl_id = conn.attrib.get("tl")
        link_idx_raw = conn.attrib.get("linkIndex")
        from_edge = conn.attrib.get("from")
        if tl_id is None or link_idx_raw is None or from_edge is None:
            continue
        orient = edge_orientation.get(from_edge)
        if orient is None:
            raise ValueError(
                f"Unable to determine orientation for controlled edge '{from_edge}'."
            )
        tl_link_orientations.setdefault(tl_id, {})[int(link_idx_raw)] = orient

    phase_map: Dict[str, Dict[SignalPhase, int]] = {}
    for tl_logic in root.findall("tlLogic"):
        tl_id = tl_logic.attrib.get("id")
        if not tl_id:
            continue
        link_orients = tl_link_orientations.get(tl_id)
        if not link_orients:
            raise ValueError(f"No controlled links found in net.xml for tlLogic '{tl_id}'.")

        mapping: Dict[SignalPhase, int] = {}
        for phase_idx, phase_elem in enumerate(tl_logic.findall("phase")):
            state_str = phase_elem.attrib.get("state", "")
            inferred = _classify_phase_state(state_str, link_orients)
            if inferred is not None and inferred not in mapping:
                mapping[inferred] = phase_idx

        missing = [p for p in SignalPhase if p not in mapping]
        if missing:
            raise ValueError(
                f"Traffic light '{tl_id}' in {net_file} missing phase mappings for: {missing}."
            )
        phase_map[tl_id] = mapping

    if not phase_map:
        raise ValueError(f"No <tlLogic> definitions found in {net_file}.")

    return phase_map


class SumoSignalAdapter:
    """Bridges controller SignalPhase decisions to SUMO traffic light phase indices."""

    def __init__(self, phase_map: Mapping[str, Mapping[SignalPhase, int]]) -> None:
        if not phase_map:
            raise ValueError("phase_map must contain at least one traffic light mapping.")
        self._phase_to_index: Dict[str, Dict[SignalPhase, int]] = {
            tl_id: dict(phases) for tl_id, phases in phase_map.items()
        }
        self._index_to_phase: Dict[str, Dict[int, SignalPhase]] = {
            tl_id: {idx: phase for phase, idx in phases.items()}
            for tl_id, phases in phase_map.items()
        }

    @classmethod
    def from_net_xml(cls, net_file: Path) -> "SumoSignalAdapter":
        """Construct adapter by inspecting a compiled SUMO network.net.xml file."""
        return cls(inspect_tl_phases_from_net_xml(net_file))

    @property
    def traffic_light_ids(self) -> Tuple[str, ...]:
        """Return configured SUMO traffic light IDs."""
        return tuple(self._phase_to_index.keys())

    def get_sumo_phase_index(self, junction_id: str, phase: SignalPhase) -> int:
        """Translate a SignalPhase enum to the inspected SUMO phase index."""
        if junction_id not in self._phase_to_index:
            raise KeyError(f"Unknown traffic light ID '{junction_id}'.")
        return self._phase_to_index[junction_id][phase]

    def to_signal_phase(self, junction_id: str, sumo_phase_index: int) -> SignalPhase:
        """Translate a SUMO phase index back to SignalPhase."""
        if junction_id not in self._index_to_phase:
            raise KeyError(f"Unknown traffic light ID '{junction_id}'.")
        if sumo_phase_index not in self._index_to_phase[junction_id]:
            raise KeyError(
                f"Unknown SUMO phase index {sumo_phase_index} for '{junction_id}'."
            )
        return self._index_to_phase[junction_id][sumo_phase_index]

    def apply_phases(
        self,
        traci_conn: Any,
        desired_phases: Mapping[str, SignalPhase],
    ) -> None:
        """Apply desired phases via TraCI, switching only when phase index changes."""
        for junction_id, target_phase in desired_phases.items():
            target_idx = self.get_sumo_phase_index(junction_id, target_phase)
            current_idx = int(traci_conn.trafficlight.getPhase(junction_id))
            if current_idx != target_idx:
                traci_conn.trafficlight.setPhase(junction_id, target_idx)
