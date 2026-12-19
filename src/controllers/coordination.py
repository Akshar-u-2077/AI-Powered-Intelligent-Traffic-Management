"""Inter-junction coordination between Junction A and Junction B."""

from __future__ import annotations

from typing import List

from src.schemas import CoordinationEvent


class InterJunctionCoordinator:
    """Monitors connecting-road congestion and gates upstream vehicle releases."""

    def __init__(self, congestion_threshold: float = 0.75) -> None:
        """Initialize coordinator with configurable downstream occupancy threshold."""
        if not 0.0 < congestion_threshold <= 1.0:
            raise ValueError("congestion_threshold must be in (0.0, 1.0].")
        self.congestion_threshold = congestion_threshold
        self.is_gating_active: bool = False
        self.events: List[CoordinationEvent] = []

    def reset(self) -> None:
        """Clear recorded coordination events and reset gating state."""
        self.is_gating_active = False
        self.events.clear()

    def should_gate_upstream(self, connecting_road_occupancy: float) -> bool:
        """Return True when downstream connecting-road occupancy meets/exceeds threshold."""
        if not 0.0 <= connecting_road_occupancy <= 1.0:
            raise ValueError(
                f"connecting_road_occupancy must be in [0.0, 1.0], got {connecting_road_occupancy}."
            )
        return connecting_road_occupancy >= self.congestion_threshold

    def evaluate_gating(
        self,
        step: int,
        connecting_road_occupancy: float,
        source_junction: str = "J_A",
        target_junction: str = "J_B",
    ) -> bool:
        """Evaluate congestion gating and log transition CoordinationEvents."""
        if step < 0:
            raise ValueError(f"step must be non-negative, got {step}.")

        gate_now = self.should_gate_upstream(connecting_road_occupancy)

        if gate_now and not self.is_gating_active:
            self.is_gating_active = True
            self.events.append(
                CoordinationEvent(
                    step=step,
                    source_junction=source_junction,
                    target_junction=target_junction,
                    connecting_road_occupancy=connecting_road_occupancy,
                    action="GATE_UPSTREAM_EW",
                    reason=(
                        f"Connecting-road occupancy {connecting_road_occupancy:.2f} "
                        f"reached threshold {self.congestion_threshold:.2f}."
                    ),
                )
            )
        elif not gate_now and self.is_gating_active:
            self.is_gating_active = False
            self.events.append(
                CoordinationEvent(
                    step=step,
                    source_junction=source_junction,
                    target_junction=target_junction,
                    connecting_road_occupancy=connecting_road_occupancy,
                    action="RELEASE_UPSTREAM_GATE",
                    reason=(
                        f"Connecting-road occupancy {connecting_road_occupancy:.2f} "
                        f"fell below threshold {self.congestion_threshold:.2f}."
                    ),
                )
            )

        return self.is_gating_active
