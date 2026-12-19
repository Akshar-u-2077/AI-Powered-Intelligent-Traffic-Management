"""Abstract interface for interchangeable traffic signal controllers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict

from src.schemas import ControllerConfig, JunctionTelemetry, SignalPhase


class BaseTrafficController(ABC):
    """Common interface implemented by all traffic signal control strategies."""

    def __init__(self, config: ControllerConfig) -> None:
        """Initialize the controller with validated timing parameters."""
        self.config = config

    @property
    @abstractmethod
    def name(self) -> str:
        """Return human-readable strategy identifier."""

    @abstractmethod
    def reset(self) -> None:
        """Reset internal timers and state before starting a simulation run."""

    @abstractmethod
    def decide_phases(
        self,
        step: int,
        junction_states: Dict[str, JunctionTelemetry],
        connecting_road_occupancy: float,
    ) -> Dict[str, SignalPhase]:
        """Compute the desired signal phase for each junction at the current step.

        Args:
            step: Current simulation second.
            junction_states: Current telemetry snapshot keyed by junction ID.
            connecting_road_occupancy: Fractional occupancy (0.0–1.0) on the A<->B road.

        Returns:
            Mapping of junction ID to target SignalPhase.
        """
