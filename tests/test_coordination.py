"""Unit tests for inter-junction coordination and adaptive gating recovery."""

import pytest

from src.controllers import AdaptiveController, InterJunctionCoordinator
from src.schemas import (
    ApproachTelemetry,
    ControllerConfig,
    JunctionTelemetry,
    SignalPhase,
)


def _junction(jid: str, ns_q: int, ew_q: int, ew_wait: float = 0.0) -> JunctionTelemetry:
    return JunctionTelemetry(
        junction_id=jid,
        active_phase=SignalPhase.NS_GREEN,
        phase_elapsed_sec=0,
        ns_metrics=ApproachTelemetry(
            queue_length=ns_q,
            halting_vehicles=ns_q,
            waiting_time_sec=0.0,
            vehicle_count=ns_q,
        ),
        ew_metrics=ApproachTelemetry(
            queue_length=ew_q,
            halting_vehicles=ew_q,
            waiting_time_sec=ew_wait,
            vehicle_count=ew_q,
        ),
    )


def test_coordinator_threshold_validation() -> None:
    """Coordinator threshold must stay within (0.0, 1.0]."""
    with pytest.raises(ValueError):
        InterJunctionCoordinator(congestion_threshold=0.0)
    with pytest.raises(ValueError):
        InterJunctionCoordinator(congestion_threshold=1.2)


def test_should_gate_upstream_threshold_behavior() -> None:
    """Gating activates at/above threshold and clears below threshold."""
    coordinator = InterJunctionCoordinator(congestion_threshold=0.75)
    assert coordinator.should_gate_upstream(0.50) is False
    assert coordinator.should_gate_upstream(0.75) is True
    assert coordinator.should_gate_upstream(0.90) is True
    coordinator.reset()
    assert coordinator.events == []


def test_evaluate_gating_logs_activation_and_recovery_transitions() -> None:
    """Transition events should be logged once per activation and once per release."""
    coordinator = InterJunctionCoordinator(congestion_threshold=0.75)

    assert coordinator.evaluate_gating(0, 0.50) is False
    assert len(coordinator.events) == 0

    assert coordinator.evaluate_gating(10, 0.80) is True
    assert coordinator.evaluate_gating(11, 0.85) is True  # No duplicate event
    assert len(coordinator.events) == 1
    assert coordinator.events[0].action == "GATE_UPSTREAM_EW"

    assert coordinator.evaluate_gating(20, 0.60) is False
    assert len(coordinator.events) == 2
    assert coordinator.events[1].action == "RELEASE_UPSTREAM_GATE"


def test_adaptive_coordination_gates_upstream_ja_and_recovers() -> None:
    """When connecting road > threshold, J_A restricts EW_GREEN and recovers once clear."""
    cfg = ControllerConfig(
        adaptive_min_green_sec=10,
        adaptive_max_green_sec=60,
        yellow_sec=3,
        enable_coordination=True,
        downstream_congestion_threshold=0.75,
    )
    coordinator = InterJunctionCoordinator(congestion_threshold=0.75)
    ctrl = AdaptiveController(cfg, coordinator=coordinator)

    # Heavy EW demand at J_A and J_B
    states = {
        "J_A": _junction("J_A", ns_q=2, ew_q=30, ew_wait=150.0),
        "J_B": _junction("J_B", ns_q=2, ew_q=30, ew_wait=150.0),
    }

    # Steps 0..13: uncongested -> both J_A and J_B move to EW_GREEN
    for t in range(14):
        phases = ctrl.decide_phases(t, states, connecting_road_occupancy=0.40)
    assert phases["J_A"] == SignalPhase.EW_GREEN
    assert phases["J_B"] == SignalPhase.EW_GREEN

    # Steps 14..26: downstream connecting road exceeds 75% -> J_A must gate EW_GREEN after min_green
    for t in range(14, 28):
        phases = ctrl.decide_phases(t, states, connecting_road_occupancy=0.82)
    assert phases["J_A"] == SignalPhase.NS_GREEN
    assert phases["J_B"] == SignalPhase.EW_GREEN  # J_B keeps draining connecting road

    # While occupancy stays high, J_A remains gated on NS_GREEN
    for t in range(28, 45):
        phases = ctrl.decide_phases(t, states, connecting_road_occupancy=0.80)
    assert phases["J_A"] == SignalPhase.NS_GREEN

    # Occupancy falls below threshold -> J_A recovers and serves EW queue again
    for t in range(45, 55):
        phases = ctrl.decide_phases(t, states, connecting_road_occupancy=0.50)
    assert phases["J_A"] == SignalPhase.EW_GREEN
    assert len(coordinator.events) == 2
    assert coordinator.events[0].action == "GATE_UPSTREAM_EW"
    assert coordinator.events[1].action == "RELEASE_UPSTREAM_GATE"


def test_custom_configurable_coordination_threshold() -> None:
    """Custom threshold (e.g., 0.60) controls gating activation."""
    coordinator = InterJunctionCoordinator(congestion_threshold=0.60)
    assert coordinator.evaluate_gating(0, 0.59) is False
    assert coordinator.evaluate_gating(1, 0.61) is True


def test_coordination_rejects_invalid_inputs() -> None:
    """Negative steps and out-of-range occupancy raise ValueError."""
    coordinator = InterJunctionCoordinator(congestion_threshold=0.75)
    with pytest.raises(ValueError):
        coordinator.evaluate_gating(-1, 0.5)
    with pytest.raises(ValueError):
        coordinator.evaluate_gating(0, 1.5)
    with pytest.raises(ValueError):
        coordinator.should_gate_upstream(-0.1)
