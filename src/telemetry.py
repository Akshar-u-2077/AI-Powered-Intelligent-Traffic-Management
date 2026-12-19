"""Per-step SUMO telemetry collector."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from src.config import CONNECTING_EDGES
from src.controllers.sumo_adapter import SumoSignalAdapter
from src.schemas import (
    ApproachTelemetry,
    CoordinationEvent,
    JunctionTelemetry,
    SignalPhase,
    StepTelemetry,
)

# Incoming edges grouped by junction and approach axis (NS vs EW)
JUNCTION_APPROACH_EDGES: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "J_A": {
        "ns": ("N_A_to_J_A", "S_A_to_J_A"),
        "ew": ("W_A_to_J_A", "J_B_to_J_A"),
    },
    "J_B": {
        "ns": ("N_B_to_J_B", "S_B_to_J_B"),
        "ew": ("J_A_to_J_B", "E_B_to_J_B"),
    },
}


class TelemetryCollector:
    """Collects per-second traffic metrics, vehicle travel times, and coordination events."""

    def __init__(self) -> None:
        self._records: List[StepTelemetry] = []
        self._coordination_events: List[CoordinationEvent] = []
        self._depart_times: Dict[str, float] = {}
        self._completed_travel_times: List[float] = []
        self._spawned_ids: Set[str] = set()
        self._arrived_ids: Set[str] = set()
        self._phase_tracking: Dict[str, Tuple[Optional[SignalPhase], int]] = {}

    @property
    def records(self) -> List[StepTelemetry]:
        """Return collected per-step telemetry records."""
        return list(self._records)

    @property
    def coordination_events(self) -> List[CoordinationEvent]:
        """Return collected inter-junction coordination events."""
        return list(self._coordination_events)

    @property
    def total_vehicles_spawned(self) -> int:
        """Return total unique vehicles departed into the simulation."""
        return len(self._spawned_ids)

    @property
    def total_vehicles_completed(self) -> int:
        """Return total unique vehicles that reached their destination."""
        return len(self._arrived_ids)

    @property
    def avg_travel_time_sec(self) -> float:
        """Return average travel time (seconds) across completed trips."""
        if not self._completed_travel_times:
            return 0.0
        return sum(self._completed_travel_times) / len(self._completed_travel_times)

    def reset(self) -> None:
        """Clear all stored telemetry, travel times, and coordination events."""
        self._records.clear()
        self._coordination_events.clear()
        self._depart_times.clear()
        self._completed_travel_times.clear()
        self._spawned_ids.clear()
        self._arrived_ids.clear()
        self._phase_tracking.clear()

    def record_step(self, step_telemetry: StepTelemetry) -> StepTelemetry:
        """Append a pre-built StepTelemetry snapshot."""
        self._records.append(step_telemetry)
        return step_telemetry

    def record_coordination_events(self, events: Sequence[CoordinationEvent]) -> None:
        """Replace or store coordination events captured during the run."""
        self._coordination_events = list(events)

    def _update_phase_elapsed(self, junction_id: str, phase: SignalPhase) -> int:
        """Track elapsed seconds in the current signal phase for a junction."""
        prev_phase, elapsed = self._phase_tracking.get(junction_id, (None, 0))
        new_elapsed = elapsed + 1 if prev_phase == phase else 0
        self._phase_tracking[junction_id] = (phase, new_elapsed)
        return new_elapsed

    @staticmethod
    def _collect_approach_metrics(
        traci_conn: Any,
        edges: Iterable[str],
    ) -> ApproachTelemetry:
        """Aggregate queue, waiting time, vehicle count, and speed across approach edges."""
        total_halting = 0
        total_wait = 0.0
        total_vehicles = 0
        weighted_speed_sum = 0.0

        for edge_id in edges:
            halting = int(traci_conn.edge.getLastStepHaltingNumber(edge_id))
            wait_sec = float(traci_conn.edge.getWaitingTime(edge_id))
            veh_count = int(traci_conn.edge.getLastStepVehicleNumber(edge_id))
            mean_speed = float(traci_conn.edge.getLastStepMeanSpeed(edge_id))

            total_halting += max(0, halting)
            total_wait += max(0.0, wait_sec)
            total_vehicles += max(0, veh_count)
            if veh_count > 0 and mean_speed >= 0.0:
                weighted_speed_sum += mean_speed * veh_count

        avg_speed = (
            weighted_speed_sum / total_vehicles if total_vehicles > 0 else 0.0
        )
        return ApproachTelemetry(
            queue_length=total_halting,
            halting_vehicles=total_halting,
            waiting_time_sec=round(total_wait, 3),
            vehicle_count=total_vehicles,
            avg_speed_mps=round(avg_speed, 3),
        )

    def collect_step(
        self,
        step: int,
        coordination_gating_active: bool = False,
        traci_conn: Optional[Any] = None,
        signal_adapter: Optional[SumoSignalAdapter] = None,
        junction_edges: Mapping[str, Mapping[str, Tuple[str, ...]]] = JUNCTION_APPROACH_EDGES,
    ) -> StepTelemetry:
        """Query TraCI for per-step queues, wait times, speeds, phases, and throughput."""
        if traci_conn is None or signal_adapter is None:
            raise ValueError(
                "collect_step requires active 'traci_conn' and 'signal_adapter' instances."
            )
        if step < 0:
            raise ValueError(f"step must be non-negative, got {step}.")

        sim_time = float(traci_conn.simulation.getTime())
        for veh_id in traci_conn.simulation.getDepartedIDList():
            if veh_id not in self._spawned_ids:
                self._spawned_ids.add(veh_id)
                self._depart_times[veh_id] = sim_time

        for veh_id in traci_conn.simulation.getArrivedIDList():
            if veh_id not in self._arrived_ids:
                self._arrived_ids.add(veh_id)
                depart_t = self._depart_times.get(veh_id)
                if depart_t is not None and sim_time >= depart_t:
                    self._completed_travel_times.append(sim_time - depart_t)

        junction_snapshots: Dict[str, JunctionTelemetry] = {}
        for jid in ("J_A", "J_B"):
            phase_idx = int(traci_conn.trafficlight.getPhase(jid))
            active_phase = signal_adapter.to_signal_phase(jid, phase_idx)
            elapsed_sec = self._update_phase_elapsed(jid, active_phase)

            ns_metrics = self._collect_approach_metrics(
                traci_conn, junction_edges[jid]["ns"]
            )
            ew_metrics = self._collect_approach_metrics(
                traci_conn, junction_edges[jid]["ew"]
            )
            junction_snapshots[jid] = JunctionTelemetry(
                junction_id=jid,
                active_phase=active_phase,
                phase_elapsed_sec=elapsed_sec,
                ns_metrics=ns_metrics,
                ew_metrics=ew_metrics,
            )

        # Downstream connecting-road occupancy (clamped to [0.0, 1.0])
        raw_occupancies = [
            float(traci_conn.edge.getLastStepOccupancy(edge_id))
            for edge_id in CONNECTING_EDGES
        ]
        conn_occupancy = max(0.0, min(1.0, max(raw_occupancies, default=0.0)))

        # Network-wide vehicle count and speed
        active_ids = list(traci_conn.vehicle.getIDList())
        total_veh_count = len(active_ids)
        if total_veh_count > 0:
            speeds = [max(0.0, float(traci_conn.vehicle.getSpeed(vid))) for vid in active_ids]
            avg_net_speed = sum(speeds) / len(speeds)
        else:
            avg_net_speed = 0.0

        snapshot = StepTelemetry(
            step=step,
            junction_a=junction_snapshots["J_A"],
            junction_b=junction_snapshots["J_B"],
            connecting_road_occupancy=round(conn_occupancy, 4),
            throughput_cumulative=len(self._arrived_ids),
            coordination_gating_active=coordination_gating_active,
            avg_network_speed_mps=round(avg_net_speed, 3),
            total_vehicle_count=total_veh_count,
        )
        return self.record_step(snapshot)
