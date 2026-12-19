"""Main SUMO/TraCI simulation orchestrator."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

from src.analytics import compare_strategies, compute_run_metrics
from src.config import (
    AppSettings,
    NETWORK_NET_FILE,
    RESULTS_DATA_DIR,
    ROUTES_DIR,
    get_settings,
)
from src.controllers.adaptive import AdaptiveController
from src.controllers.base import BaseTrafficController
from src.controllers.coordination import InterJunctionCoordinator
from src.controllers.fixed_time import FixedTimeController
from src.controllers.sumo_adapter import SumoSignalAdapter
from src.demand_generator import generate_route_file, validate_route_file
from src.schemas import (
    ControlStrategy,
    CoordinationEvent,
    SimulationConfig,
    SimulationResult,
    StepTelemetry,
    StrategyComparison,
)
from src.telemetry import TelemetryCollector


class SimulationError(RuntimeError):
    """Base error raised during SUMO simulation orchestration."""


class SumoNotAvailableError(SimulationError):
    """Raised when Eclipse SUMO binaries or TraCI package are unavailable."""


ProgressCallback = Callable[[int, int, StepTelemetry], None]
StopCheckCallback = Callable[[], bool]


def build_controller(
    strategy: ControlStrategy,
    config: SimulationConfig,
) -> BaseTrafficController:
    """Instantiate the requested traffic signal controller strategy."""
    if strategy == ControlStrategy.FIXED_TIME:
        return FixedTimeController(config.controller)
    if strategy == ControlStrategy.ADAPTIVE:
        coordinator = (
            InterJunctionCoordinator(
                congestion_threshold=config.controller.downstream_congestion_threshold
            )
            if config.controller.enable_coordination
            else None
        )
        return AdaptiveController(config.controller, coordinator=coordinator)
    if strategy == ControlStrategy.Q_LEARNING:
        raise NotImplementedError(
            "Q-Learning controller is an optional P1 extension not implemented."
        )
    raise ValueError(f"Unsupported control strategy: {strategy}")


def prepare_route_file(
    config: SimulationConfig,
    output_dir: Path = ROUTES_DIR,
) -> Path:
    """Generate a deterministic route file reusable across strategies for fair comparison."""
    filename = (
        f"{config.scenario.preset.value}"
        f"_dur{config.duration_sec}"
        f"_seed{config.random_seed}.rou.xml"
    )
    route_path = Path(output_dir) / filename
    return generate_route_file(
        scenario=config.scenario,
        duration_sec=config.duration_sec,
        random_seed=config.random_seed,
        output_path=route_path,
    )


def save_simulation_result(
    result: SimulationResult,
    results_dir: Path = RESULTS_DATA_DIR,
) -> Path:
    """Persist a completed SimulationResult as JSON under data/results/."""
    results_dir = Path(results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    coord_tag = (
        "coord"
        if result.strategy == ControlStrategy.ADAPTIVE
        and result.config.controller.enable_coordination
        else "base"
    )
    out_file = (
        results_dir
        / f"{result.strategy.value}_{coord_tag}_seed{result.config.random_seed}_{timestamp}.json"
    )
    out_file.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return out_file


def _resolve_traci_and_binary(
    config: SimulationConfig,
    settings: AppSettings,
    traci_module: Optional[Any],
) -> Tuple[Any, str]:
    """Locate the SUMO binary and TraCI module required to run a simulation."""
    binary = settings.sumo_binary if config.headless else settings.sumo_gui_binary
    if binary is None:
        if traci_module is None:
            mode = "sumo" if config.headless else "sumo-gui"
            raise SumoNotAvailableError(
                f"Eclipse SUMO executable ('{mode}') was not found. "
                "Install SUMO 1.18+ and set SUMO_HOME / PATH before running simulations."
            )
        binary = "sumo" if config.headless else "sumo-gui"

    if traci_module is not None:
        return traci_module, binary

    try:
        import traci  # type: ignore[import-not-found]
    except ImportError as exc:
        raise SumoNotAvailableError(
            "Python 'traci' package is not installed. Run `pip install -r requirements.txt`."
        ) from exc

    return traci, binary


def run_simulation(
    config: SimulationConfig,
    strategy: ControlStrategy,
    route_file: Union[str, Path],
    *,
    net_file: Path = NETWORK_NET_FILE,
    settings: Optional[AppSettings] = None,
    traci_module: Optional[Any] = None,
    save_results: bool = True,
    results_dir: Path = RESULTS_DATA_DIR,
    progress_callback: Optional[ProgressCallback] = None,
    stop_check: Optional[StopCheckCallback] = None,
) -> SimulationResult:
    """Execute a complete SUMO simulation run via TraCI and return structured results.

    Guarantees safe TraCI connection cleanup even if an error occurs mid-run.
    """
    route_path = Path(route_file)
    try:
        validate_route_file(route_path, duration_sec=config.duration_sec)
    except Exception as exc:
        raise SimulationError(f"Invalid route file '{route_path}': {exc}") from exc

    net_path = Path(net_file)
    try:
        signal_adapter = SumoSignalAdapter.from_net_xml(net_path)
    except Exception as exc:
        raise SimulationError(
            f"Compiled SUMO network '{net_path}' is missing or invalid: {exc}"
        ) from exc

    runtime_settings = settings or get_settings()
    traci_conn, sumo_binary = _resolve_traci_and_binary(
        config=config,
        settings=runtime_settings,
        traci_module=traci_module,
    )

    controller = build_controller(strategy, config)
    controller.reset()
    collector = TelemetryCollector()

    sumo_cmd = [
        sumo_binary,
        "-n",
        str(net_path),
        "-r",
        str(route_path),
        "--begin",
        "0",
        "--end",
        str(config.duration_sec),
        "--step-length",
        str(config.step_length_sec),
        "--seed",
        str(config.random_seed),
        "--time-to-teleport",
        "-1",
        "--no-step-log",
        "true",
    ]

    total_steps = max(1, int(round(config.duration_sec / config.step_length_sec)))
    started = False

    try:
        traci_conn.start(sumo_cmd)
        started = True

        for step in range(total_steps):
            if stop_check is not None and stop_check():
                break

            traci_conn.simulationStep()

            coordinator = getattr(controller, "coordinator", None)
            gating_active = bool(getattr(coordinator, "is_gating_active", False))

            snapshot = collector.collect_step(
                step=step,
                coordination_gating_active=gating_active,
                traci_conn=traci_conn,
                signal_adapter=signal_adapter,
            )

            desired_phases = controller.decide_phases(
                step=step,
                junction_states={
                    "J_A": snapshot.junction_a,
                    "J_B": snapshot.junction_b,
                },
                connecting_road_occupancy=snapshot.connecting_road_occupancy,
            )
            signal_adapter.apply_phases(traci_conn, desired_phases)

            if progress_callback is not None:
                progress_callback(step + 1, total_steps, snapshot)
    except SimulationError:
        raise
    except Exception as exc:
        raise SimulationError(f"SUMO simulation failed during execution: {exc}") from exc
    finally:
        if started:
            try:
                traci_conn.close()
            except Exception:
                pass

    if not collector.records:
        raise SimulationError("Simulation ended without collecting any telemetry steps.")

    coordinator = getattr(controller, "coordinator", None)
    coord_events: List[CoordinationEvent] = (
        list(coordinator.events) if coordinator is not None else []
    )
    collector.record_coordination_events(coord_events)

    metrics = compute_run_metrics(
        strategy=strategy,
        telemetry=collector.records,
        total_vehicles_spawned=collector.total_vehicles_spawned,
        avg_travel_time_sec=collector.avg_travel_time_sec,
        coordination_events_count=len(coord_events),
    )

    result = SimulationResult(
        config=config,
        strategy=strategy,
        route_file=route_path,
        telemetry=collector.records,
        metrics=metrics,
        coordination_events=coord_events,
    )

    if save_results:
        save_simulation_result(result, results_dir=results_dir)

    return result


def run_strategy_comparison(
    config: SimulationConfig,
    route_file: Optional[Union[str, Path]] = None,
    *,
    net_file: Path = NETWORK_NET_FILE,
    settings: Optional[AppSettings] = None,
    traci_module: Optional[Any] = None,
    save_results: bool = True,
    results_dir: Path = RESULTS_DATA_DIR,
) -> Dict[str, Any]:
    """Run Fixed-Time and Adaptive strategies on the exact same route file and compare."""
    shared_route = Path(route_file) if route_file is not None else prepare_route_file(config)

    fixed_result = run_simulation(
        config=config,
        strategy=ControlStrategy.FIXED_TIME,
        route_file=shared_route,
        net_file=net_file,
        settings=settings,
        traci_module=traci_module,
        save_results=save_results,
        results_dir=results_dir,
    )
    adaptive_result = run_simulation(
        config=config,
        strategy=ControlStrategy.ADAPTIVE,
        route_file=shared_route,
        net_file=net_file,
        settings=settings,
        traci_module=traci_module,
        save_results=save_results,
        results_dir=results_dir,
    )
    comparison: StrategyComparison = compare_strategies(
        baseline=fixed_result.metrics,
        candidate=adaptive_result.metrics,
    )
    return {
        "route_file": shared_route,
        "fixed_time": fixed_result,
        "adaptive": adaptive_result,
        "comparison": comparison,
    }
