"""Integration and mocked tests for the SUMO/TraCI simulation runner."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.config import AppSettings, NETWORK_NET_FILE, get_settings
from src.controllers import AdaptiveController, FixedTimeController
from src.demand_generator import build_scenario_config, generate_route_file
from src.schemas import ControlStrategy, ScenarioPreset, SimulationConfig
from src.simulation_runner import (
    SimulationError,
    SumoNotAvailableError,
    build_controller,
    prepare_route_file,
    run_simulation,
    run_strategy_comparison,
)


def _write_compiled_sample_net(net_path: Path) -> Path:
    """Create a minimal valid SUMO net.xml with J_A and J_B signal definitions."""
    net_path.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<net version="1.16">
    <edge id="N_A_to_J_A"><lane id="N_A_to_J_A_0" shape="0.0,200.0 0.0,0.0"/></edge>
    <edge id="W_A_to_J_A"><lane id="W_A_to_J_A_0" shape="-200.0,0.0 0.0,0.0"/></edge>
    <edge id="N_B_to_J_B"><lane id="N_B_to_J_B_0" shape="300.0,200.0 300.0,0.0"/></edge>
    <edge id="J_A_to_J_B"><lane id="J_A_to_J_B_0" shape="0.0,0.0 300.0,0.0"/></edge>
    <tlLogic id="J_A" type="static" programID="0" offset="0">
        <phase duration="30" state="Gr"/>
        <phase duration="3"  state="yr"/>
        <phase duration="30" state="rG"/>
        <phase duration="3"  state="ry"/>
    </tlLogic>
    <tlLogic id="J_B" type="static" programID="0" offset="0">
        <phase duration="30" state="Gr"/>
        <phase duration="3"  state="yr"/>
        <phase duration="30"  state="rG"/>
        <phase duration="3"  state="ry"/>
    </tlLogic>
    <connection from="N_A_to_J_A" to="J_A_to_S_A" tl="J_A" linkIndex="0"/>
    <connection from="W_A_to_J_A" to="J_A_to_J_B" tl="J_A" linkIndex="1"/>
    <connection from="N_B_to_J_B" to="J_B_to_S_B" tl="J_B" linkIndex="0"/>
    <connection from="J_A_to_J_B" to="J_B_to_E_B" tl="J_B" linkIndex="1"/>
</net>
""",
        encoding="utf-8",
    )
    return net_path


def _make_mock_traci(duration_steps: int) -> MagicMock:
    """Create a realistic mock TraCI connection for deterministic runner tests."""
    mock_traci = MagicMock()
    times = [float(i + 1) for i in range(duration_steps)]
    mock_traci.simulation.getTime.side_effect = times * 3
    mock_traci.simulation.getDepartedIDList.return_value = ["v1"]
    mock_traci.simulation.getArrivedIDList.return_value = ["v1"]
    mock_traci.trafficlight.getPhase.return_value = 0
    mock_traci.edge.getLastStepHaltingNumber.return_value = 2
    mock_traci.edge.getWaitingTime.return_value = 8.0
    mock_traci.edge.getLastStepVehicleNumber.return_value = 4
    mock_traci.edge.getLastStepMeanSpeed.return_value = 8.5
    mock_traci.edge.getLastStepOccupancy.return_value = 0.25
    mock_traci.vehicle.getIDList.return_value = ["v1"]
    mock_traci.vehicle.getSpeed.return_value = 8.5
    return mock_traci


def test_build_controller_returns_expected_strategies() -> None:
    """build_controller must return FixedTimeController and AdaptiveController."""
    cfg = SimulationConfig()
    fixed = build_controller(ControlStrategy.FIXED_TIME, cfg)
    adaptive = build_controller(ControlStrategy.ADAPTIVE, cfg)

    assert isinstance(fixed, FixedTimeController)
    assert isinstance(adaptive, AdaptiveController)
    assert adaptive.coordinator is not None

    cfg.controller.enable_coordination = False
    adaptive_uncoord = build_controller(ControlStrategy.ADAPTIVE, cfg)
    assert adaptive_uncoord.coordinator is None

    with pytest.raises(NotImplementedError):
        build_controller(ControlStrategy.Q_LEARNING, cfg)


def test_prepare_route_file_is_reusable_and_deterministic(tmp_path: Path) -> None:
    """prepare_route_file produces identical route files for identical config/seed."""
    cfg = SimulationConfig(
        duration_sec=120,
        random_seed=77,
        scenario=build_scenario_config(ScenarioPreset.BALANCED),
    )
    route_a = prepare_route_file(cfg, output_dir=tmp_path / "a")
    route_b = prepare_route_file(cfg, output_dir=tmp_path / "b")
    assert route_a.read_text(encoding="utf-8") == route_b.read_text(encoding="utf-8")


def test_run_simulation_rejects_missing_route_and_missing_sumo(tmp_path: Path) -> None:
    """Runner fails cleanly on missing route files and missing SUMO binaries."""
    cfg = SimulationConfig(duration_sec=60)

    with pytest.raises(SimulationError, match="Invalid route file"):
        run_simulation(
            cfg,
            ControlStrategy.FIXED_TIME,
            tmp_path / "does_not_exist.rou.xml",
            net_file=_write_compiled_sample_net(tmp_path / "net.xml"),
        )

    route_file = generate_route_file(cfg.scenario, 60, 42, tmp_path / "valid.rou.xml")
    net_file = _write_compiled_sample_net(tmp_path / "net.xml")
    no_sumo_settings = AppSettings(
        openai_api_key=None,
        openai_model="gpt-4o-mini",
        sumo_home=None,
        sumo_binary=None,
        sumo_gui_binary=None,
        netconvert_binary=None,
        default_duration_sec=60,
        default_random_seed=42,
        default_congestion_threshold=0.75,
    )

    with pytest.raises(SumoNotAvailableError):
        run_simulation(
            cfg,
            ControlStrategy.FIXED_TIME,
            route_file,
            net_file=net_file,
            settings=no_sumo_settings,
        )


def test_run_simulation_mocked_executes_and_closes_safely_on_error(tmp_path: Path) -> None:
    """Verify full mocked TraCI loop, results JSON persistence, and cleanup on mid-run error."""
    cfg = SimulationConfig(duration_sec=60, random_seed=42)
    route_file = generate_route_file(cfg.scenario, 60, 42, tmp_path / "valid.rou.xml")
    net_file = _write_compiled_sample_net(tmp_path / "net.xml")
    results_dir = tmp_path / "results"

    mock_traci = _make_mock_traci(60)
    result = run_simulation(
        cfg,
        ControlStrategy.ADAPTIVE,
        route_file,
        net_file=net_file,
        traci_module=mock_traci,
        save_results=True,
        results_dir=results_dir,
    )

    assert len(result.telemetry) == 60
    assert result.metrics.strategy == ControlStrategy.ADAPTIVE
    mock_traci.start.assert_called_once()
    mock_traci.close.assert_called_once()
    saved_files = list(results_dir.glob("*.json"))
    assert len(saved_files) == 1

    # Verify traci.close() is still called if simulationStep fails mid-run
    failing_traci = _make_mock_traci(60)
    failing_traci.simulationStep.side_effect = RuntimeError("TraCI socket dropped")
    with pytest.raises(SimulationError, match="TraCI socket dropped"):
        run_simulation(
            cfg,
            ControlStrategy.FIXED_TIME,
            route_file,
            net_file=net_file,
            traci_module=failing_traci,
            save_results=False,
        )
    failing_traci.close.assert_called_once()


def test_run_strategy_comparison_reuses_same_route_file(tmp_path: Path) -> None:
    """run_strategy_comparison runs Fixed-Time and Adaptive on identical route file."""
    cfg = SimulationConfig(duration_sec=60, random_seed=42)
    route_file = generate_route_file(cfg.scenario, 60, 42, tmp_path / "shared.rou.xml")
    net_file = _write_compiled_sample_net(tmp_path / "net.xml")

    mock_traci = _make_mock_traci(120)
    bundle = run_strategy_comparison(
        cfg,
        route_file=route_file,
        net_file=net_file,
        traci_module=mock_traci,
        save_results=False,
    )

    assert bundle["route_file"] == route_file
    assert bundle["fixed_time"].route_file == route_file
    assert bundle["adaptive"].route_file == route_file
    assert bundle["comparison"].baseline_strategy == ControlStrategy.FIXED_TIME
    assert bundle["comparison"].candidate_strategy == ControlStrategy.ADAPTIVE


@pytest.mark.skipif(
    not get_settings().is_sumo_available or not NETWORK_NET_FILE.is_file(),
    reason="Real SUMO binary or compiled network.net.xml not available.",
)
def test_real_sumo_strategy_comparison_e2e(tmp_path: Path) -> None:
    """Actual SUMO + TraCI E2E comparison of Fixed-Time vs. Adaptive on shared demand."""
    cfg = SimulationConfig(
        duration_sec=120,
        random_seed=42,
        headless=True,
        scenario=build_scenario_config(ScenarioPreset.BALANCED),
    )
    route_file = generate_route_file(cfg.scenario, 120, 42, tmp_path / "real_shared.rou.xml")
    bundle = run_strategy_comparison(
        cfg,
        route_file=route_file,
        net_file=NETWORK_NET_FILE,
        save_results=False,
    )

    fixed_res = bundle["fixed_time"]
    adapt_res = bundle["adaptive"]
    assert len(fixed_res.telemetry) == 120
    assert len(adapt_res.telemetry) == 120
    assert fixed_res.metrics.total_vehicles_spawned > 0
    assert fixed_res.metrics.total_vehicles_completed > 0
    assert adapt_res.metrics.total_vehicles_completed > 0
