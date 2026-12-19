"""Validated Pydantic data models for simulation, telemetry, analytics, and AI outputs."""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional

from pydantic import BaseModel, Field, model_validator


class ControlStrategy(str, Enum):
    """Supported traffic signal control strategies."""

    FIXED_TIME = "fixed_time"
    ADAPTIVE = "adaptive"
    Q_LEARNING = "q_learning"


class SignalPhase(str, Enum):
    """Standard four-way signal phase states."""

    NS_GREEN = "ns_green"
    NS_YELLOW = "ns_yellow"
    EW_GREEN = "ew_green"
    EW_YELLOW = "ew_yellow"


class ScenarioPreset(str, Enum):
    """Predefined traffic demand scenario names."""

    BALANCED = "balanced"
    ASYMMETRIC = "asymmetric"
    CORRIDOR_SURGE = "corridor_surge"
    PEAK_RUSH_HOUR = "peak_rush_hour"
    CUSTOM = "custom"


class ScenarioConfig(BaseModel):
    """Traffic arrival rates (vehicles/hour) and fleet composition."""

    preset: ScenarioPreset = ScenarioPreset.ASYMMETRIC
    arrival_rates_vph: Dict[str, float] = Field(
        default_factory=lambda: {
            "J_A_north": 500.0,
            "J_A_south": 500.0,
            "J_A_west": 400.0,
            "J_B_north": 350.0,
            "J_B_south": 350.0,
            "J_B_east": 300.0,
        },
        description="Vehicle arrival rates in vehicles per hour keyed by entry approach.",
    )
    bus_ratio: float = Field(
        default=0.0,
        ge=0.0,
        le=0.5,
        description="Fraction of generated vehicles that are buses (0.0 to 0.5).",
    )

    @model_validator(mode="after")
    def validate_rates(self) -> "ScenarioConfig":
        """Ensure all arrival rates are non-negative."""
        for approach, rate in self.arrival_rates_vph.items():
            if rate < 0:
                raise ValueError(
                    f"Arrival rate for '{approach}' must be non-negative, got {rate}."
                )
        return self


class ControllerConfig(BaseModel):
    """Timing, adaptive, and inter-junction coordination parameters."""

    fixed_ns_green_sec: int = Field(default=30, ge=5, le=180)
    fixed_ew_green_sec: int = Field(default=30, ge=5, le=180)
    yellow_sec: int = Field(default=3, ge=2, le=10)
    adaptive_min_green_sec: int = Field(default=10, ge=5, le=60)
    adaptive_max_green_sec: int = Field(default=60, ge=15, le=180)
    starvation_limit_sec: int = Field(default=50, ge=15, le=300)
    enable_coordination: bool = True
    downstream_congestion_threshold: float = Field(default=0.75, ge=0.1, le=1.0)

    @model_validator(mode="after")
    def validate_green_bounds(self) -> "ControllerConfig":
        """Ensure adaptive max green is greater than or equal to min green."""
        if self.adaptive_max_green_sec < self.adaptive_min_green_sec:
            raise ValueError(
                "adaptive_max_green_sec must be >= adaptive_min_green_sec."
            )
        return self


class SimulationConfig(BaseModel):
    """Complete configuration required to execute a simulation run."""

    duration_sec: int = Field(default=600, ge=60, le=7200)
    step_length_sec: float = Field(default=1.0, gt=0.0, le=5.0)
    random_seed: int = Field(default=42, ge=0)
    headless: bool = True
    scenario: ScenarioConfig = Field(default_factory=ScenarioConfig)
    controller: ControllerConfig = Field(default_factory=ControllerConfig)


class ApproachTelemetry(BaseModel):
    """Per-direction metrics for a single junction at a single simulation step."""

    queue_length: int = Field(ge=0)
    halting_vehicles: int = Field(ge=0)
    waiting_time_sec: float = Field(ge=0.0)
    vehicle_count: int = Field(ge=0)
    avg_speed_mps: float = Field(default=0.0, ge=0.0)


class JunctionTelemetry(BaseModel):
    """Per-junction state snapshot at a given simulation step."""

    junction_id: str
    active_phase: SignalPhase
    phase_elapsed_sec: int = Field(ge=0)
    ns_metrics: ApproachTelemetry
    ew_metrics: ApproachTelemetry


class CoordinationEvent(BaseModel):
    """Record of an upstream gating or coordination action between junctions."""

    step: int = Field(ge=0)
    source_junction: str
    target_junction: str
    connecting_road_occupancy: float = Field(ge=0.0, le=1.0)
    action: str
    reason: str


class StepTelemetry(BaseModel):
    """Network-wide telemetry captured at one simulation step."""

    step: int = Field(ge=0)
    junction_a: JunctionTelemetry
    junction_b: JunctionTelemetry
    connecting_road_occupancy: float = Field(ge=0.0, le=1.0)
    throughput_cumulative: int = Field(ge=0)
    coordination_gating_active: bool = False
    avg_network_speed_mps: float = Field(default=0.0, ge=0.0)
    total_vehicle_count: int = Field(default=0, ge=0)


class RunSummaryMetrics(BaseModel):
    """Aggregate KPIs computed from a completed simulation run."""

    strategy: ControlStrategy
    total_vehicles_spawned: int = Field(ge=0)
    total_vehicles_completed: int = Field(ge=0)
    avg_waiting_time_sec: float = Field(ge=0.0)
    max_waiting_time_sec: float = Field(ge=0.0)
    avg_queue_length: float = Field(ge=0.0)
    peak_queue_length: int = Field(ge=0)
    avg_travel_time_sec: float = Field(ge=0.0)
    avg_speed_mps: float = Field(default=0.0, ge=0.0)
    coordination_events_count: int = Field(ge=0)


class StrategyComparison(BaseModel):
    """Quantitative comparison between a baseline and an optimized strategy."""

    baseline_strategy: ControlStrategy
    candidate_strategy: ControlStrategy
    baseline_metrics: RunSummaryMetrics
    candidate_metrics: RunSummaryMetrics
    waiting_time_reduction_pct: float
    queue_length_reduction_pct: float
    throughput_change_pct: float
    travel_time_reduction_pct: float


class AIExplanationResponse(BaseModel):
    """Structured natural-language explanation returned by the AI explainer."""

    summary: str
    congestion_root_causes: List[str] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)
    model_used: str
    is_fallback: bool = False


class SimulationResult(BaseModel):
    """Structured container returned by simulation_runner.run_simulation."""

    config: SimulationConfig
    strategy: ControlStrategy
    route_file: Path
    telemetry: List[StepTelemetry] = Field(default_factory=list)
    metrics: RunSummaryMetrics
    coordination_events: List[CoordinationEvent] = Field(default_factory=list)
