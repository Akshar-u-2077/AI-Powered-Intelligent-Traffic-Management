"""Fast in-memory Traffic Optimization & Congestion Control engine (no external simulator)."""

from __future__ import annotations

import math
from typing import Dict, List, Optional

from src.analytics import compare_strategies, compute_run_metrics
from src.controllers.adaptive import AdaptiveController
from src.controllers.coordination import InterJunctionCoordinator
from src.controllers.fixed_time import FixedTimeController
from src.schemas import (
    ApproachTelemetry,
    ControlStrategy,
    ControllerConfig,
    CoordinationEvent,
    JunctionTelemetry,
    RunSummaryMetrics,
    ScenarioConfig,
    ScenarioPreset,
    SignalPhase,
    SimulationConfig,
    SimulationResult,
    StepTelemetry,
    StrategyComparison,
)
from pathlib import Path

# Saturation discharge rate (vehicles/second) per 2-lane green approach
SATURATION_FLOW_VPS = 0.85
# Storage capacity of the 300m connecting arterial road (vehicles across 2 lanes)
CONNECTING_ROAD_CAPACITY_VEH = 60.0
# Average free-flow arterial travel time across 300m at ~50 km/h
BASE_TRAVEL_TIME_SEC = 42.0


def run_traffic_optimization(
    arrival_rates_vph: Dict[str, float],
    strategy_name: str = "Coordinated Adaptive",
    horizon_sec: int = 300,
    congestion_threshold: float = 0.75,
    preset: ScenarioPreset = ScenarioPreset.ASYMMETRIC,
) -> SimulationResult:
    """Evaluate Fixed-Time, Adaptive, or Coordinated Adaptive signal optimization in-memory.

    Uses the actual FixedTimeController, AdaptiveController, and InterJunctionCoordinator
    against a deterministic macroscopic queue-discharge model so results are computed
    in milliseconds with zero external simulator dependencies.
    """
    if horizon_sec < 60:
        raise ValueError("horizon_sec must be at least 60 seconds.")

    if strategy_name == "Fixed-Time":
        strategy = ControlStrategy.FIXED_TIME
        enable_coord = False
    elif strategy_name == "Adaptive":
        strategy = ControlStrategy.ADAPTIVE
        enable_coord = False
    else:
        strategy = ControlStrategy.ADAPTIVE
        enable_coord = True

    ctrl_cfg = ControllerConfig(
        enable_coordination=enable_coord,
        downstream_congestion_threshold=congestion_threshold,
    )
    sim_cfg = SimulationConfig(
        duration_sec=horizon_sec,
        random_seed=42,
        headless=True,
        scenario=ScenarioConfig(preset=preset, arrival_rates_vph=arrival_rates_vph),
        controller=ctrl_cfg,
    )

    if strategy == ControlStrategy.FIXED_TIME:
        controller = FixedTimeController(ctrl_cfg)
        coordinator: Optional[InterJunctionCoordinator] = None
    else:
        coordinator = (
            InterJunctionCoordinator(congestion_threshold=congestion_threshold)
            if enable_coord
            else None
        )
        controller = AdaptiveController(ctrl_cfg, coordinator=coordinator)

    controller.reset()

    # Per-second arrival rates (vehicles/sec)
    ja_ns_arr = (arrival_rates_vph.get("J_A_north", 400.0) + arrival_rates_vph.get("J_A_south", 400.0)) / 3600.0
    ja_ew_arr = arrival_rates_vph.get("J_A_west", 300.0) / 3600.0
    jb_ns_arr = (arrival_rates_vph.get("J_B_north", 350.0) + arrival_rates_vph.get("J_B_south", 350.0)) / 3600.0
    jb_ew_arr = arrival_rates_vph.get("J_B_east", 300.0) / 3600.0

    # Continuous queue state
    q_ja_ns = 0.0
    q_ja_ew = 0.0
    q_jb_ns = 0.0
    q_jb_ew = 0.0  # Includes vehicles on connecting road + E_B approach
    conn_road_veh = 0.0

    w_ja_ns = 0.0
    w_ja_ew = 0.0
    w_jb_ns = 0.0
    w_jb_ew = 0.0

    ja_phase = SignalPhase.NS_GREEN
    jb_phase = SignalPhase.NS_GREEN
    ja_elapsed = 0
    jb_elapsed = 0

    total_spawned = 0.0
    total_completed = 0.0
    travel_time_samples: List[float] = []
    telemetry: List[StepTelemetry] = []

    for step in range(horizon_sec):
        # 1. External arrivals
        q_ja_ns += ja_ns_arr
        q_ja_ew += ja_ew_arr
        q_jb_ns += jb_ns_arr
        q_jb_ew += jb_ew_arr
        total_spawned += ja_ns_arr + ja_ew_arr + jb_ns_arr + jb_ew_arr

        # 2. Signal discharge & arterial transfer
        if ja_phase == SignalPhase.NS_GREEN:
            discharged_ns = min(q_ja_ns, SATURATION_FLOW_VPS)
            q_ja_ns -= discharged_ns
            # 25% of NS turns onto connecting road toward J_B; 75% exits locally
            to_conn = discharged_ns * 0.25
            conn_road_veh = min(CONNECTING_ROAD_CAPACITY_VEH, conn_road_veh + to_conn)
            q_jb_ew += to_conn
            total_completed += discharged_ns * 0.75
            w_ja_ns = max(0.0, w_ja_ns - discharged_ns * 2.0)
        elif ja_phase == SignalPhase.EW_GREEN:
            discharged_ew = min(q_ja_ew, SATURATION_FLOW_VPS)
            q_ja_ew -= discharged_ew
            # 70% of J_A Westbound-to-Eastbound travels along connecting road to J_B
            to_conn = discharged_ew * 0.70
            conn_road_veh = min(CONNECTING_ROAD_CAPACITY_VEH, conn_road_veh + to_conn)
            q_jb_ew += to_conn
            total_completed += discharged_ew * 0.30
            w_ja_ew = max(0.0, w_ja_ew - discharged_ew * 2.0)

        if jb_phase == SignalPhase.NS_GREEN:
            discharged_ns = min(q_jb_ns, SATURATION_FLOW_VPS)
            q_jb_ns -= discharged_ns
            total_completed += discharged_ns
            w_jb_ns = max(0.0, w_jb_ns - discharged_ns * 2.0)
        elif jb_phase == SignalPhase.EW_GREEN:
            discharged_ew = min(q_jb_ew, SATURATION_FLOW_VPS)
            q_jb_ew -= discharged_ew
            conn_road_veh = max(0.0, conn_road_veh - discharged_ew * 0.75)
            total_completed += discharged_ew
            w_jb_ew = max(0.0, w_jb_ew - discharged_ew * 2.0)

        # 3. Accumulate waiting time for queued vehicles
        w_ja_ns += q_ja_ns
        w_ja_ew += q_ja_ew
        w_jb_ns += q_jb_ns
        w_jb_ew += q_jb_ew

        conn_occ = min(1.0, max(0.0, conn_road_veh / CONNECTING_ROAD_CAPACITY_VEH))
        total_q = q_ja_ns + q_ja_ew + q_jb_ns + q_jb_ew
        avg_speed = max(2.5, 13.89 * (1.0 - min(0.80, total_q / 90.0)))
        travel_time_samples.append(BASE_TRAVEL_TIME_SEC + (total_q * 0.85))

        ja_snap = JunctionTelemetry(
            junction_id="J_A",
            active_phase=ja_phase,
            phase_elapsed_sec=ja_elapsed,
            ns_metrics=ApproachTelemetry(
                queue_length=int(round(q_ja_ns)),
                halting_vehicles=int(round(q_ja_ns)),
                waiting_time_sec=round(w_ja_ns, 2),
                vehicle_count=int(math.ceil(q_ja_ns)) + (1 if ja_phase == SignalPhase.NS_GREEN else 0),
                avg_speed_mps=round(avg_speed, 2),
            ),
            ew_metrics=ApproachTelemetry(
                queue_length=int(round(q_ja_ew)),
                halting_vehicles=int(round(q_ja_ew)),
                waiting_time_sec=round(w_ja_ew, 2),
                vehicle_count=int(math.ceil(q_ja_ew)) + (1 if ja_phase == SignalPhase.EW_GREEN else 0),
                avg_speed_mps=round(avg_speed, 2),
            ),
        )
        jb_snap = JunctionTelemetry(
            junction_id="J_B",
            active_phase=jb_phase,
            phase_elapsed_sec=jb_elapsed,
            ns_metrics=ApproachTelemetry(
                queue_length=int(round(q_jb_ns)),
                halting_vehicles=int(round(q_jb_ns)),
                waiting_time_sec=round(w_jb_ns, 2),
                vehicle_count=int(math.ceil(q_jb_ns)) + (1 if jb_phase == SignalPhase.NS_GREEN else 0),
                avg_speed_mps=round(avg_speed, 2),
            ),
            ew_metrics=ApproachTelemetry(
                queue_length=int(round(q_jb_ew)),
                halting_vehicles=int(round(q_jb_ew)),
                waiting_time_sec=round(w_jb_ew, 2),
                vehicle_count=int(math.ceil(q_jb_ew)) + (1 if jb_phase == SignalPhase.EW_GREEN else 0),
                avg_speed_mps=round(avg_speed, 2),
            ),
        )

        # 4. Ask actual controller for next signal decision
        decisions = controller.decide_phases(
            step=step,
            junction_states={"J_A": ja_snap, "J_B": jb_snap},
            connecting_road_occupancy=conn_occ,
        )
        gating_active = bool(getattr(coordinator, "is_gating_active", False))

        telemetry.append(
            StepTelemetry(
                step=step,
                junction_a=ja_snap,
                junction_b=jb_snap,
                connecting_road_occupancy=round(conn_occ, 4),
                throughput_cumulative=int(round(total_completed)),
                coordination_gating_active=gating_active,
                avg_network_speed_mps=round(avg_speed, 2),
                total_vehicle_count=int(math.ceil(total_q + conn_road_veh)),
            )
        )

        next_ja = decisions["J_A"]
        next_jb = decisions["J_B"]
        ja_elapsed = ja_elapsed + 1 if next_ja == ja_phase else 0
        jb_elapsed = jb_elapsed + 1 if next_jb == jb_phase else 0
        ja_phase = next_ja
        jb_phase = next_jb

    coord_events: List[CoordinationEvent] = (
        list(coordinator.events) if coordinator is not None else []
    )
    avg_tt = sum(travel_time_samples) / len(travel_time_samples)
    metrics: RunSummaryMetrics = compute_run_metrics(
        strategy=strategy,
        telemetry=telemetry,
        total_vehicles_spawned=max(int(round(total_spawned)), int(round(total_completed))),
        avg_travel_time_sec=round(avg_tt, 2),
        coordination_events_count=len(coord_events),
    )

    return SimulationResult(
        config=sim_cfg,
        strategy=strategy,
        route_file=Path(f"in_memory_{preset.value}.json"),
        telemetry=telemetry,
        metrics=metrics,
        coordination_events=coord_events,
    )


def compare_all_optimization_modes(
    arrival_rates_vph: Dict[str, float],
    horizon_sec: int = 300,
    congestion_threshold: float = 0.75,
    preset: ScenarioPreset = ScenarioPreset.ASYMMETRIC,
) -> Dict[str, object]:
    """Run Fixed-Time, Adaptive, and Coordinated Adaptive on identical traffic demand."""
    fixed = run_traffic_optimization(
        arrival_rates_vph=arrival_rates_vph,
        strategy_name="Fixed-Time",
        horizon_sec=horizon_sec,
        congestion_threshold=congestion_threshold,
        preset=preset,
    )
    adaptive = run_traffic_optimization(
        arrival_rates_vph=arrival_rates_vph,
        strategy_name="Adaptive",
        horizon_sec=horizon_sec,
        congestion_threshold=congestion_threshold,
        preset=preset,
    )
    coordinated = run_traffic_optimization(
        arrival_rates_vph=arrival_rates_vph,
        strategy_name="Coordinated Adaptive",
        horizon_sec=horizon_sec,
        congestion_threshold=congestion_threshold,
        preset=preset,
    )
    comparison: StrategyComparison = compare_strategies(
        baseline=fixed.metrics,
        candidate=coordinated.metrics,
    )
    return {
        "results": {
            "Fixed-Time": fixed,
            "Adaptive": adaptive,
            "Coordinated Adaptive": coordinated,
        },
        "comparison": comparison,
    }
