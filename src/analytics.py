"""Simulation KPI calculation and multi-strategy comparison engine."""

from __future__ import annotations

from typing import Any, Dict, List, Sequence

from src.schemas import (
    ControlStrategy,
    RunSummaryMetrics,
    StepTelemetry,
    StrategyComparison,
)


def _step_total_queue(record: StepTelemetry) -> int:
    """Return sum of queue lengths across all approaches of J_A and J_B."""
    return (
        record.junction_a.ns_metrics.queue_length
        + record.junction_a.ew_metrics.queue_length
        + record.junction_b.ns_metrics.queue_length
        + record.junction_b.ew_metrics.queue_length
    )


def _step_total_wait(record: StepTelemetry) -> float:
    """Return sum of waiting times across all approaches of J_A and J_B."""
    return (
        record.junction_a.ns_metrics.waiting_time_sec
        + record.junction_a.ew_metrics.waiting_time_sec
        + record.junction_b.ns_metrics.waiting_time_sec
        + record.junction_b.ew_metrics.waiting_time_sec
    )


def _step_approach_vehicles(record: StepTelemetry) -> int:
    """Return sum of vehicle counts across monitored approaches (or total_vehicle_count)."""
    approach_sum = (
        record.junction_a.ns_metrics.vehicle_count
        + record.junction_a.ew_metrics.vehicle_count
        + record.junction_b.ns_metrics.vehicle_count
        + record.junction_b.ew_metrics.vehicle_count
    )
    return max(approach_sum, record.total_vehicle_count)


def _pct_reduction(baseline: float, candidate: float) -> float:
    """Percentage reduction from baseline to candidate (positive means improvement)."""
    if baseline <= 0.0:
        return 0.0
    return round(((baseline - candidate) / baseline) * 100.0, 2)


def _pct_increase(baseline: float, candidate: float) -> float:
    """Percentage increase from baseline to candidate (positive means higher throughput)."""
    if baseline <= 0.0:
        return 0.0
    return round(((candidate - baseline) / baseline) * 100.0, 2)


def compute_run_metrics(
    strategy: ControlStrategy,
    telemetry: Sequence[StepTelemetry],
    total_vehicles_spawned: int,
    avg_travel_time_sec: float,
    coordination_events_count: int = 0,
) -> RunSummaryMetrics:
    """Compute aggregate KPIs purely from recorded per-step simulation telemetry."""
    if not telemetry:
        raise ValueError("telemetry must contain at least one StepTelemetry record.")
    if total_vehicles_spawned < 0:
        raise ValueError("total_vehicles_spawned must be non-negative.")
    if avg_travel_time_sec < 0.0:
        raise ValueError("avg_travel_time_sec must be non-negative.")
    if coordination_events_count < 0:
        raise ValueError("coordination_events_count must be non-negative.")

    queues = [_step_total_queue(r) for r in telemetry]
    avg_queue_length = sum(queues) / len(queues)
    peak_queue_length = max(queues)

    total_wait_sum = 0.0
    total_veh_observations = 0
    per_step_avg_waits: List[float] = []
    speed_values: List[float] = []

    for record in telemetry:
        step_wait = _step_total_wait(record)
        step_vehs = _step_approach_vehicles(record)
        total_wait_sum += step_wait
        total_veh_observations += step_vehs
        if step_vehs > 0:
            per_step_avg_waits.append(step_wait / step_vehs)
        else:
            per_step_avg_waits.append(0.0)

        if record.avg_network_speed_mps > 0.0:
            speed_values.append(record.avg_network_speed_mps)

    avg_waiting_time_sec = (
        total_wait_sum / total_veh_observations if total_veh_observations > 0 else 0.0
    )
    max_waiting_time_sec = max(per_step_avg_waits, default=0.0)
    avg_speed_mps = sum(speed_values) / len(speed_values) if speed_values else 0.0
    total_completed = max(r.throughput_cumulative for r in telemetry)

    return RunSummaryMetrics(
        strategy=strategy,
        total_vehicles_spawned=total_vehicles_spawned,
        total_vehicles_completed=total_completed,
        avg_waiting_time_sec=round(avg_waiting_time_sec, 3),
        max_waiting_time_sec=round(max_waiting_time_sec, 3),
        avg_queue_length=round(avg_queue_length, 3),
        peak_queue_length=peak_queue_length,
        avg_travel_time_sec=round(avg_travel_time_sec, 3),
        avg_speed_mps=round(avg_speed_mps, 3),
        coordination_events_count=coordination_events_count,
    )


def compare_strategies(
    baseline: RunSummaryMetrics,
    candidate: RunSummaryMetrics,
) -> StrategyComparison:
    """Calculate percentage improvements of a candidate strategy over a baseline."""
    return StrategyComparison(
        baseline_strategy=baseline.strategy,
        candidate_strategy=candidate.strategy,
        baseline_metrics=baseline,
        candidate_metrics=candidate,
        waiting_time_reduction_pct=_pct_reduction(
            baseline.avg_waiting_time_sec, candidate.avg_waiting_time_sec
        ),
        queue_length_reduction_pct=_pct_reduction(
            baseline.avg_queue_length, candidate.avg_queue_length
        ),
        throughput_change_pct=_pct_increase(
            float(baseline.total_vehicles_completed),
            float(candidate.total_vehicles_completed),
        ),
        travel_time_reduction_pct=_pct_reduction(
            baseline.avg_travel_time_sec, candidate.avg_travel_time_sec
        ),
    )


def telemetry_to_records(telemetry: Sequence[StepTelemetry]) -> List[Dict[str, Any]]:
    """Flatten StepTelemetry sequence into tabular dictionaries for charting/export."""
    rows: List[Dict[str, Any]] = []
    for r in telemetry:
        ja_q = r.junction_a.ns_metrics.queue_length + r.junction_a.ew_metrics.queue_length
        jb_q = r.junction_b.ns_metrics.queue_length + r.junction_b.ew_metrics.queue_length
        ja_w = r.junction_a.ns_metrics.waiting_time_sec + r.junction_a.ew_metrics.waiting_time_sec
        jb_w = r.junction_b.ns_metrics.waiting_time_sec + r.junction_b.ew_metrics.waiting_time_sec
        rows.append(
            {
                "step": r.step,
                "ja_phase": r.junction_a.active_phase.value,
                "jb_phase": r.junction_b.active_phase.value,
                "ja_queue_ns": r.junction_a.ns_metrics.queue_length,
                "ja_queue_ew": r.junction_a.ew_metrics.queue_length,
                "jb_queue_ns": r.junction_b.ns_metrics.queue_length,
                "jb_queue_ew": r.junction_b.ew_metrics.queue_length,
                "ja_queue_total": ja_q,
                "jb_queue_total": jb_q,
                "total_queue": ja_q + jb_q,
                "total_waiting_time_sec": round(ja_w + jb_w, 3),
                "connecting_road_occupancy": r.connecting_road_occupancy,
                "throughput_cumulative": r.throughput_cumulative,
                "coordination_gating_active": r.coordination_gating_active,
                "avg_network_speed_mps": r.avg_network_speed_mps,
                "total_vehicle_count": r.total_vehicle_count,
            }
        )
    return rows


def telemetry_to_dataframe(telemetry: Sequence[StepTelemetry]) -> Any:
    """Convert StepTelemetry sequence into a Pandas DataFrame."""
    import pandas as pd

    return pd.DataFrame(telemetry_to_records(telemetry))
