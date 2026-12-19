"""Extensible traffic data input interface decoupling data sources from signal control."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable, Optional

from src.config import AppSettings
from src.schemas import ControlStrategy, SimulationConfig, SimulationResult, StepTelemetry
from src.simulation_runner import prepare_route_file, run_simulation


@dataclass(frozen=True)
class TrafficSourceInfo:
    """Metadata describing the active traffic data provider."""

    source_id: str
    display_name: str
    is_live_hardware: bool
    description: str


class TrafficDataProvider(ABC):
    """Abstract interface for traffic data feeds (SUMO testbed or future sensors/cameras)."""

    @property
    @abstractmethod
    def info(self) -> TrafficSourceInfo:
        """Return metadata for the traffic data provider."""

    @abstractmethod
    def execute_control_run(
        self,
        config: SimulationConfig,
        strategy: ControlStrategy,
        settings: AppSettings,
        progress_callback: Optional[Callable[[int, int, StepTelemetry], None]] = None,
        stop_check: Optional[Callable[[], bool]] = None,
    ) -> SimulationResult:
        """Acquire traffic data and evaluate the requested signal control strategy."""


class SumoTrafficDataProvider(TrafficDataProvider):
    """Current traffic data provider backed by Eclipse SUMO + TraCI."""

    @property
    def info(self) -> TrafficSourceInfo:
        return TrafficSourceInfo(
            source_id="sumo_traci",
            display_name="SUMO Traffic Data Feed (Test Environment)",
            is_live_hardware=False,
            description=(
                "Generates reproducible corridor demand and streams per-second approach "
                "telemetry via TraCI to the signal optimization engine."
            ),
        )

    def execute_control_run(
        self,
        config: SimulationConfig,
        strategy: ControlStrategy,
        settings: AppSettings,
        progress_callback: Optional[Callable[[int, int, StepTelemetry], None]] = None,
        stop_check: Optional[Callable[[], bool]] = None,
    ) -> SimulationResult:
        route_file = prepare_route_file(config)
        return run_simulation(
            config=config,
            strategy=strategy,
            route_file=route_file,
            settings=settings,
            progress_callback=progress_callback,
            stop_check=stop_check,
        )


class CameraSensorFeedProvider(TrafficDataProvider):
    """Extension hook for future real-world camera or inductive-loop sensor feeds."""

    @property
    def info(self) -> TrafficSourceInfo:
        return TrafficSourceInfo(
            source_id="camera_sensor_future",
            display_name="External Camera / Sensor Feed (Not Connected)",
            is_live_hardware=True,
            description="Reserved adapter interface for future roadside camera or loop-detector streams.",
        )

    def execute_control_run(
        self,
        config: SimulationConfig,
        strategy: ControlStrategy,
        settings: AppSettings,
        progress_callback: Optional[Callable[[int, int, StepTelemetry], None]] = None,
        stop_check: Optional[Callable[[], bool]] = None,
    ) -> SimulationResult:
        raise NotImplementedError(
            "External camera/sensor hardware feeds are not connected in this release. "
            "Use SumoTrafficDataProvider."
        )
