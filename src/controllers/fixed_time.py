"""Baseline Fixed-Time traffic signal controller."""

from __future__ import annotations

from typing import Dict

from src.controllers.base import BaseTrafficController
from src.schemas import ControllerConfig, JunctionTelemetry, SignalPhase


class FixedTimeController(BaseTrafficController):
    """Cycles strictly between NS Green, Yellow, EW Green, and Yellow."""

    def __init__(self, config: ControllerConfig) -> None:
        super().__init__(config)
        self._elapsed_in_cycle: int = 0

    @property
    def name(self) -> str:
        return "fixed_time"

    @property
    def cycle_length_sec(self) -> int:
        """Total duration of one complete NS + EW fixed-time cycle in seconds."""
        return (
            self.config.fixed_ns_green_sec
            + self.config.yellow_sec
            + self.config.fixed_ew_green_sec
            + self.config.yellow_sec
        )

    def reset(self) -> None:
        """Reset fixed-time cycle state."""
        self._elapsed_in_cycle = 0

    def phase_for_step(self, step: int) -> SignalPhase:
        """Compute the fixed-time phase for a given non-negative simulation step."""
        if step < 0:
            raise ValueError(f"step must be non-negative, got {step}.")

        pos = step % self.cycle_length_sec
        self._elapsed_in_cycle = pos

        ns_green_end = self.config.fixed_ns_green_sec
        ns_yellow_end = ns_green_end + self.config.yellow_sec
        ew_green_end = ns_yellow_end + self.config.fixed_ew_green_sec

        if pos < ns_green_end:
            return SignalPhase.NS_GREEN
        if pos < ns_yellow_end:
            return SignalPhase.NS_YELLOW
        if pos < ew_green_end:
            return SignalPhase.EW_GREEN
        return SignalPhase.EW_YELLOW

    def decide_phases(
        self,
        step: int,
        junction_states: Dict[str, JunctionTelemetry],
        connecting_road_occupancy: float,
    ) -> Dict[str, SignalPhase]:
        """Return predefined fixed-cycle phases regardless of traffic queues."""
        if not junction_states:
            raise ValueError("junction_states must contain at least one junction.")
        if not 0.0 <= connecting_road_occupancy <= 1.0:
            raise ValueError(
                f"connecting_road_occupancy must be in [0.0, 1.0], got {connecting_road_occupancy}."
            )

        phase = self.phase_for_step(step)
        return {junction_id: phase for junction_id in junction_states}
