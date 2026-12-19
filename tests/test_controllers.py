"""Unit tests for Fixed-Time, Adaptive, and SUMO Signal Adapter logic."""

from pathlib import Path
from typing import Dict
from unittest.mock import MagicMock

import pytest

from src.controllers import (
    AdaptiveController,
    BaseTrafficController,
    FixedTimeController,
    SumoSignalAdapter,
)
from src.schemas import (
    ApproachTelemetry,
    ControllerConfig,
    JunctionTelemetry,
    SignalPhase,
)


def _make_junction(
    junction_id: str,
    ns_queue: int = 0,
    ew_queue: int = 0,
    ns_wait: float = 0.0,
    ew_wait: float = 0.0,
    phase: SignalPhase = SignalPhase.NS_GREEN,
) -> JunctionTelemetry:
    return JunctionTelemetry(
        junction_id=junction_id,
        active_phase=phase,
        phase_elapsed_sec=0,
        ns_metrics=ApproachTelemetry(
            queue_length=ns_queue,
            halting_vehicles=ns_queue,
            waiting_time_sec=ns_wait,
            vehicle_count=ns_queue,
        ),
        ew_metrics=ApproachTelemetry(
            queue_length=ew_queue,
            halting_vehicles=ew_queue,
            waiting_time_sec=ew_wait,
            vehicle_count=ew_queue,
        ),
    )


def _make_network_states(
    ja_ns: int = 0,
    ja_ew: int = 0,
    jb_ns: int = 0,
    jb_ew: int = 0,
    ja_ns_wait: float = 0.0,
    ja_ew_wait: float = 0.0,
) -> Dict[str, JunctionTelemetry]:
    return {
        "J_A": _make_junction("J_A", ja_ns, ja_ew, ja_ns_wait, ja_ew_wait),
        "J_B": _make_junction("J_B", jb_ns, jb_ew),
    }


def test_controllers_implement_base_interface() -> None:
    """Fixed-Time and Adaptive controllers must share BaseTrafficController."""
    cfg = ControllerConfig()
    fixed = FixedTimeController(cfg)
    adaptive = AdaptiveController(cfg)

    assert isinstance(fixed, BaseTrafficController)
    assert isinstance(adaptive, BaseTrafficController)
    assert fixed.name == "fixed_time"
    assert adaptive.name == "adaptive"
    fixed.reset()
    adaptive.reset()


def test_fixed_time_exact_phase_sequence_and_repeat() -> None:
    """Fixed-Time must follow 30s NS Green, 3s Yellow, 30s EW Green, 3s Yellow."""
    cfg = ControllerConfig(fixed_ns_green_sec=30, fixed_ew_green_sec=30, yellow_sec=3)
    ctrl = FixedTimeController(cfg)
    states = _make_network_states(ja_ns=0, ja_ew=50)  # Heavy EW should be ignored

    phases = [
        ctrl.decide_phases(step=t, junction_states=states, connecting_road_occupancy=0.0)["J_A"]
        for t in range(132)  # Two full 66s cycles
    ]

    for cycle_offset in (0, 66):
        assert all(p == SignalPhase.NS_GREEN for p in phases[cycle_offset : cycle_offset + 30])
        assert all(p == SignalPhase.NS_YELLOW for p in phases[cycle_offset + 30 : cycle_offset + 33])
        assert all(p == SignalPhase.EW_GREEN for p in phases[cycle_offset + 33 : cycle_offset + 63])
        assert all(p == SignalPhase.EW_YELLOW for p in phases[cycle_offset + 63 : cycle_offset + 66])


def test_adaptive_enforces_min_green_and_yellow_transition() -> None:
    """Adaptive must hold min_green=10s and transition through 3s yellow before EW Green."""
    cfg = ControllerConfig(adaptive_min_green_sec=10, adaptive_max_green_sec=60, yellow_sec=3)
    ctrl = AdaptiveController(cfg)
    heavy_ew = _make_network_states(ja_ns=0, ja_ew=40, ja_ew_wait=200.0)

    decisions = [
        ctrl.decide_phases(step=t, junction_states=heavy_ew, connecting_road_occupancy=0.2)["J_A"]
        for t in range(16)
    ]

    # Steps 0..9: must stay NS_GREEN for full 10s min_green
    assert all(p == SignalPhase.NS_GREEN for p in decisions[:10])
    # Steps 10..12: exact 3s yellow transition
    assert all(p == SignalPhase.NS_YELLOW for p in decisions[10:13])
    # Step 13+: switches to EW_GREEN
    assert all(p == SignalPhase.EW_GREEN for p in decisions[13:])


def test_adaptive_enforces_max_green_when_opposing_waits() -> None:
    """Adaptive must switch at max_green=60s even if active queue stays larger."""
    cfg = ControllerConfig(
        adaptive_min_green_sec=10,
        adaptive_max_green_sec=60,
        starvation_limit_sec=120,  # Disable starvation trigger so max_green is tested
        yellow_sec=3,
    )
    ctrl = AdaptiveController(cfg)
    states = _make_network_states(ja_ns=50, ja_ew=5, ja_ns_wait=300.0, ja_ew_wait=10.0)

    decisions = [
        ctrl.decide_phases(step=t, junction_states=states, connecting_road_occupancy=0.1)["J_A"]
        for t in range(64)
    ]

    assert all(p == SignalPhase.NS_GREEN for p in decisions[:60])
    assert all(p == SignalPhase.NS_YELLOW for p in decisions[60:63])
    assert decisions[63] == SignalPhase.EW_GREEN


def test_adaptive_starvation_prevention() -> None:
    """An opposing approach with small demand must be served once starvation_limit is hit."""
    cfg = ControllerConfig(
        adaptive_min_green_sec=10,
        adaptive_max_green_sec=90,
        starvation_limit_sec=25,
        yellow_sec=3,
    )
    ctrl = AdaptiveController(cfg)
    states = _make_network_states(ja_ns=40, ja_ew=2, ja_ns_wait=100.0, ja_ew_wait=0.0)

    decisions = [
        ctrl.decide_phases(step=t, junction_states=states, connecting_road_occupancy=0.1)["J_A"]
        for t in range(30)
    ]

    # Steps 0..24 (25 steps waiting on red) -> triggers switch at step 25
    assert all(p == SignalPhase.NS_GREEN for p in decisions[:25])
    assert all(p == SignalPhase.NS_YELLOW for p in decisions[25:28])
    assert decisions[28] == SignalPhase.EW_GREEN


def test_adaptive_avoids_unnecessary_switching_on_balanced_or_empty_queues() -> None:
    """Adaptive must not oscillate when queues are similar or opposing road is empty."""
    cfg = ControllerConfig(
        adaptive_min_green_sec=10,
        adaptive_max_green_sec=60,
        starvation_limit_sec=50,
    )
    ctrl = AdaptiveController(cfg)

    # Balanced queues (10 vs 10): should hold NS_GREEN past min_green without thrashing
    balanced = _make_network_states(ja_ns=10, ja_ew=10)
    for t in range(25):
        phase = ctrl.decide_phases(t, balanced, 0.2)["J_A"]
        assert phase == SignalPhase.NS_GREEN

    # Empty opposing road past max_green: should not switch to an empty approach
    ctrl.reset()
    empty_opposing = _make_network_states(ja_ns=8, ja_ew=0)
    for t in range(75):
        phase = ctrl.decide_phases(t, empty_opposing, 0.2)["J_A"]
        assert phase == SignalPhase.NS_GREEN


def test_adaptive_junctions_decide_independently_when_uncongested() -> None:
    """J_A and J_B can select different phases based on their own local demand."""
    cfg = ControllerConfig(adaptive_min_green_sec=10, yellow_sec=3)
    ctrl = AdaptiveController(cfg)
    states = _make_network_states(ja_ns=20, ja_ew=0, jb_ns=0, jb_ew=25)

    for t in range(14):
        res = ctrl.decide_phases(t, states, connecting_road_occupancy=0.2)

    assert res["J_A"] == SignalPhase.NS_GREEN
    assert res["J_B"] == SignalPhase.EW_GREEN


@pytest.mark.parametrize("bad_step", [-1, -10])
def test_controllers_reject_negative_step(bad_step: int) -> None:
    """Negative simulation steps must raise ValueError."""
    cfg = ControllerConfig()
    states = _make_network_states()
    for ctrl in (FixedTimeController(cfg), AdaptiveController(cfg)):
        with pytest.raises(ValueError):
            ctrl.decide_phases(bad_step, states, 0.0)


@pytest.mark.parametrize("bad_occ", [-0.01, 1.05])
def test_controllers_reject_invalid_occupancy(bad_occ: float) -> None:
    """Occupancy outside [0.0, 1.0] must raise ValueError."""
    cfg = ControllerConfig()
    states = _make_network_states()
    for ctrl in (FixedTimeController(cfg), AdaptiveController(cfg)):
        with pytest.raises(ValueError):
            ctrl.decide_phases(0, states, bad_occ)


def test_controllers_reject_empty_junction_states() -> None:
    """Empty junction_states must raise ValueError."""
    cfg = ControllerConfig()
    for ctrl in (FixedTimeController(cfg), AdaptiveController(cfg)):
        with pytest.raises(ValueError):
            ctrl.decide_phases(0, {}, 0.0)


def test_sumo_signal_adapter_inspects_net_xml_without_assumptions(tmp_path: Path) -> None:
    """SumoSignalAdapter must dynamically map phase indices from net.xml link orientations."""
    # Intentionally put EW Green at phase index 0 and NS Green at index 2 to verify
    # no hardcoded phase index ordering is assumed.
    net_xml = tmp_path / "sample.net.xml"
    net_xml.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<net version="1.16">
    <edge id="N_A_to_J_A"><lane id="N_A_to_J_A_0" shape="0.0,200.0 0.0,0.0"/></edge>
    <edge id="W_A_to_J_A"><lane id="W_A_to_J_A_0" shape="-200.0,0.0 0.0,0.0"/></edge>
    <tlLogic id="J_A" type="static" programID="0" offset="0">
        <phase duration="30" state="rG"/>
        <phase duration="3"  state="ry"/>
        <phase duration="30" state="Gr"/>
        <phase duration="3"  state="yr"/>
    </tlLogic>
    <connection from="N_A_to_J_A" to="J_A_to_S_A" tl="J_A" linkIndex="0"/>
    <connection from="W_A_to_J_A" to="J_A_to_J_B" tl="J_A" linkIndex="1"/>
</net>
""",
        encoding="utf-8",
    )

    adapter = SumoSignalAdapter.from_net_xml(net_xml)
    assert adapter.traffic_light_ids == ("J_A",)
    assert adapter.get_sumo_phase_index("J_A", SignalPhase.EW_GREEN) == 0
    assert adapter.get_sumo_phase_index("J_A", SignalPhase.EW_YELLOW) == 1
    assert adapter.get_sumo_phase_index("J_A", SignalPhase.NS_GREEN) == 2
    assert adapter.get_sumo_phase_index("J_A", SignalPhase.NS_YELLOW) == 3
    assert adapter.to_signal_phase("J_A", 2) == SignalPhase.NS_GREEN

    mock_traci = MagicMock()
    mock_traci.trafficlight.getPhase.return_value = 0  # Currently EW_GREEN
    adapter.apply_phases(mock_traci, {"J_A": SignalPhase.EW_GREEN})
    mock_traci.trafficlight.setPhase.assert_not_called()

    adapter.apply_phases(mock_traci, {"J_A": SignalPhase.NS_GREEN})
    mock_traci.trafficlight.setPhase.assert_called_once_with("J_A", 2)
