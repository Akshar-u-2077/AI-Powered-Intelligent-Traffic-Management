"""Adaptive traffic signal controller with anti-starvation and coordination support."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

from src.controllers.base import BaseTrafficController
from src.controllers.coordination import InterJunctionCoordinator
from src.schemas import (
    ApproachTelemetry,
    ControllerConfig,
    JunctionTelemetry,
    SignalPhase,
)


@dataclass
class _JunctionControlState:
    """Mutable per-junction state tracked across simulation steps."""

    current_phase: SignalPhase = SignalPhase.NS_GREEN
    steps_in_phase: int = 0
    pending_green: Optional[SignalPhase] = None
    ns_red_wait_steps: int = 0
    ew_red_wait_steps: int = 0


class AdaptiveController(BaseTrafficController):
    """Dynamically allocates green time based on queues, waiting times, and coordination."""

    def __init__(
        self,
        config: ControllerConfig,
        coordinator: Optional[InterJunctionCoordinator] = None,
        gated_junction_id: str = "J_A",
        wait_weight: float = 0.1,
        switch_ratio: float = 1.25,
        switch_margin: float = 2.0,
    ) -> None:
        super().__init__(config)
        if coordinator is not None:
            self.coordinator: Optional[InterJunctionCoordinator] = coordinator
        elif config.enable_coordination:
            self.coordinator = InterJunctionCoordinator(
                congestion_threshold=config.downstream_congestion_threshold
            )
        else:
            self.coordinator = None

        self.gated_junction_id = gated_junction_id
        self.wait_weight = wait_weight
        self.switch_ratio = switch_ratio
        self.switch_margin = switch_margin
        self._junction_states: Dict[str, _JunctionControlState] = {}

    @property
    def name(self) -> str:
        return "adaptive"

    def reset(self) -> None:
        """Reset adaptive timers, accumulated wait trackers, and coordinator state."""
        self._junction_states.clear()
        if self.coordinator is not None:
            self.coordinator.reset()

    @staticmethod
    def _effective_queue(metrics: ApproachTelemetry) -> int:
        """Return queue demand from queue_length and halting_vehicles."""
        return max(metrics.queue_length, metrics.halting_vehicles)

    def _demand_score(self, metrics: ApproachTelemetry) -> float:
        """Compute weighted demand score combining queue length and accumulated wait."""
        return self._effective_queue(metrics) + (self.wait_weight * metrics.waiting_time_sec)

    @staticmethod
    def _has_demand(metrics: ApproachTelemetry) -> bool:
        """Return True if at least one vehicle is queued or waiting on the approach."""
        return (
            metrics.queue_length > 0
            or metrics.halting_vehicles > 0
            or metrics.waiting_time_sec > 0.0
        )

    def _update_red_wait_counters(
        self,
        state: _JunctionControlState,
        telemetry: JunctionTelemetry,
    ) -> None:
        """Track consecutive simulation steps an approach waits on a red signal."""
        if state.current_phase == SignalPhase.NS_GREEN:
            state.ns_red_wait_steps = 0
            if self._has_demand(telemetry.ew_metrics):
                state.ew_red_wait_steps += 1
            else:
                state.ew_red_wait_steps = 0
        elif state.current_phase == SignalPhase.EW_GREEN:
            state.ew_red_wait_steps = 0
            if self._has_demand(telemetry.ns_metrics):
                state.ns_red_wait_steps += 1
            else:
                state.ns_red_wait_steps = 0
        else:
            # During yellow phases both directions are clearing/waiting
            if self._has_demand(telemetry.ns_metrics):
                state.ns_red_wait_steps += 1
            if self._has_demand(telemetry.ew_metrics):
                state.ew_red_wait_steps += 1

    def _should_switch_from_green(
        self,
        junction_id: str,
        state: _JunctionControlState,
        telemetry: JunctionTelemetry,
        gating_active: bool,
    ) -> bool:
        """Determine whether the active green phase should transition to yellow."""
        is_ns = state.current_phase == SignalPhase.NS_GREEN
        active_metrics = telemetry.ns_metrics if is_ns else telemetry.ew_metrics
        opposing_metrics = telemetry.ew_metrics if is_ns else telemetry.ns_metrics
        opposing_red_steps = (
            state.ew_red_wait_steps if is_ns else state.ns_red_wait_steps
        )

        # Enforce mandatory minimum green duration
        if state.steps_in_phase < self.config.adaptive_min_green_sec:
            return False

        # Inter-junction upstream gating on J_A restricts EW_GREEN feeding J_B
        is_gated_junction = gating_active and junction_id == self.gated_junction_id
        if is_gated_junction:
            if state.current_phase == SignalPhase.EW_GREEN:
                return True  # Terminate EW_GREEN immediately after min_green
            # Hold NS_GREEN while downstream connecting road is congested
            return False

        # If opposing road has zero demand, avoid unnecessary phase switching
        if not self._has_demand(opposing_metrics):
            return False

        # Enforce maximum green duration when opposing traffic is waiting
        if state.steps_in_phase >= self.config.adaptive_max_green_sec:
            return True

        # Starvation prevention: guarantee service if opposing wait hits limit
        effective_opposing_wait = max(
            float(opposing_red_steps), opposing_metrics.waiting_time_sec
        )
        if effective_opposing_wait >= float(self.config.starvation_limit_sec):
            return True

        # Early switch if active direction has cleared and opposing approach has demand
        if not self._has_demand(active_metrics):
            return True

        # Switch only if opposing demand exceeds active demand by hysteresis margin
        active_score = self._demand_score(active_metrics)
        opposing_score = self._demand_score(opposing_metrics)
        return opposing_score > (active_score * self.switch_ratio + self.switch_margin)

    def _step_junction(
        self,
        junction_id: str,
        telemetry: JunctionTelemetry,
        gating_active: bool,
    ) -> SignalPhase:
        """Advance state machine for one junction by one simulation step."""
        state = self._junction_states.setdefault(junction_id, _JunctionControlState())

        # Handle ongoing yellow clearance interval
        if state.current_phase in (SignalPhase.NS_YELLOW, SignalPhase.EW_YELLOW):
            if state.steps_in_phase >= self.config.yellow_sec:
                next_green = state.pending_green or (
                    SignalPhase.EW_GREEN
                    if state.current_phase == SignalPhase.NS_YELLOW
                    else SignalPhase.NS_GREEN
                )
                state.current_phase = next_green
                state.pending_green = None
                state.steps_in_phase = 1
                if next_green == SignalPhase.NS_GREEN:
                    state.ns_red_wait_steps = 0
                else:
                    state.ew_red_wait_steps = 0
            else:
                state.steps_in_phase += 1
                self._update_red_wait_counters(state, telemetry)
            return state.current_phase

        # Currently in a green phase
        if self._should_switch_from_green(junction_id, state, telemetry, gating_active):
            if state.current_phase == SignalPhase.NS_GREEN:
                state.current_phase = SignalPhase.NS_YELLOW
                state.pending_green = SignalPhase.EW_GREEN
            else:
                state.current_phase = SignalPhase.EW_YELLOW
                state.pending_green = SignalPhase.NS_GREEN
            state.steps_in_phase = 1
            self._update_red_wait_counters(state, telemetry)
            return state.current_phase

        state.steps_in_phase += 1
        self._update_red_wait_counters(state, telemetry)
        return state.current_phase

    def decide_phases(
        self,
        step: int,
        junction_states: Dict[str, JunctionTelemetry],
        connecting_road_occupancy: float,
    ) -> Dict[str, SignalPhase]:
        """Evaluate queue lengths, waiting times, starvation limits, and downstream gating."""
        if step < 0:
            raise ValueError(f"step must be non-negative, got {step}.")
        if not junction_states:
            raise ValueError("junction_states must contain at least one junction.")
        if not 0.0 <= connecting_road_occupancy <= 1.0:
            raise ValueError(
                f"connecting_road_occupancy must be in [0.0, 1.0], got {connecting_road_occupancy}."
            )

        gating_active = False
        if self.config.enable_coordination and self.coordinator is not None:
            gating_active = self.coordinator.evaluate_gating(
                step=step,
                connecting_road_occupancy=connecting_road_occupancy,
            )

        decisions: Dict[str, SignalPhase] = {}
        for junction_id, telemetry in junction_states.items():
            decisions[junction_id] = self._step_junction(
                junction_id=junction_id,
                telemetry=telemetry,
                gating_active=gating_active,
            )
        return decisions
