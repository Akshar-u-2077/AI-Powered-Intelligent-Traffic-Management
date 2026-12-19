"""Unit tests for Stage 4 TelemetryCollector and pure KPI analytics."""

from unittest.mock import MagicMock

import pytest

from src.analytics import (
    compare_strategies,
    compute_run_metrics,
    telemetry_to_dataframe,
    telemetry_to_records,
)
from src.controllers.sumo_adapter import SumoSignalAdapter
from src.schemas import (
    ApproachTelemetry,
    ControlStrategy,
    JunctionTelemetry,
    RunSummaryMetrics,
    SignalPhase,
    StepTelemetry,
)
from src.telemetry import TelemetryCollector


def _make_step(
    step: int,
    ja_ns_q: int,
    ja_ew_q: int,
    jb_ns_q: int,
    jb_ew_q: int,
    wait_per_veh: float,
    throughput: int,
    occ: float = 0.3,
    speed: float = 9.5,
) -> StepTelemetry:
    def _app(q: int) -> ApproachTelemetry:
        vehs = max(q, 1)
        return ApproachTelemetry(
            queue_length=q,
            halting_vehicles=q,
            waiting_time_sec=q * wait_per_veh,
            vehicle_count=vehs,
            avg_speed_mps=speed if q == 0 else 2.0,
        )

    return StepTelemetry(
        step=step,
        junction_a=JunctionTelemetry(
            junction_id="J_A",
            active_phase=SignalPhase.NS_GREEN,
            phase_elapsed_sec=step % 30,
            ns_metrics=_app(ja_ns_q),
            ew_metrics=_app(ja_ew_q),
        ),
        junction_b=JunctionTelemetry(
            junction_id="J_B",
            active_phase=SignalPhase.EW_GREEN,
            phase_elapsed_sec=step % 30,
            ns_metrics=_app(jb_ns_q),
            ew_metrics=_app(jb_ew_q),
        ),
        connecting_road_occupancy=occ,
        throughput_cumulative=throughput,
        coordination_gating_active=occ >= 0.75,
        avg_network_speed_mps=speed,
        total_vehicle_count=max(ja_ns_q + ja_ew_q + jb_ns_q + jb_ew_q, 4),
    )


def test_telemetry_collector_captures_mocked_traci_step() -> None:
    """TelemetryCollector.collect_step extracts queues, waits, speeds, occupancy, and trips."""
    adapter = SumoSignalAdapter(
        {
            "J_A": {
                SignalPhase.NS_GREEN: 0,
                SignalPhase.NS_YELLOW: 1,
                SignalPhase.EW_GREEN: 2,
                SignalPhase.EW_YELLOW: 3,
            },
            "J_B": {
                SignalPhase.NS_GREEN: 0,
                SignalPhase.NS_YELLOW: 1,
                SignalPhase.EW_GREEN: 2,
                SignalPhase.EW_YELLOW: 3,
            },
        }
    )

    mock_traci = MagicMock()
    mock_traci.simulation.getTime.side_effect = [1.0, 25.0]
    mock_traci.simulation.getDepartedIDList.side_effect = [["v1", "v2"], []]
    mock_traci.simulation.getArrivedIDList.side_effect = [[], ["v1"]]
    mock_traci.trafficlight.getPhase.return_value = 0
    mock_traci.edge.getLastStepHaltingNumber.return_value = 3
    mock_traci.edge.getWaitingTime.return_value = 15.0
    mock_traci.edge.getLastStepVehicleNumber.return_value = 5
    mock_traci.edge.getLastStepMeanSpeed.return_value = 6.0
    mock_traci.edge.getLastStepOccupancy.return_value = 0.42
    mock_traci.vehicle.getIDList.return_value = ["v1", "v2"]
    mock_traci.vehicle.getSpeed.return_value = 7.5

    collector = TelemetryCollector()
    snap1 = collector.collect_step(
        step=0, coordination_gating_active=False, traci_conn=mock_traci, signal_adapter=adapter
    )
    snap2 = collector.collect_step(
        step=1, coordination_gating_active=False, traci_conn=mock_traci, signal_adapter=adapter
    )

    assert snap1.junction_a.ns_metrics.queue_length == 6  # 2 edges * 3 halting
    assert snap1.junction_a.ns_metrics.avg_speed_mps == 6.0
    assert snap1.connecting_road_occupancy == 0.42
    assert snap1.avg_network_speed_mps == 7.5
    assert snap2.throughput_cumulative == 1
    assert collector.total_vehicles_spawned == 2
    assert collector.total_vehicles_completed == 1
    assert collector.avg_travel_time_sec == pytest.approx(24.0)


def test_compute_run_metrics_from_sample_telemetry() -> None:
    """compute_run_metrics calculates exact queue, wait, speed, and throughput KPIs."""
    steps = [
        _make_step(0, 4, 2, 2, 2, wait_per_veh=5.0, throughput=1, speed=8.0),   # q=10
        _make_step(1, 6, 4, 4, 2, wait_per_veh=10.0, throughput=3, speed=6.0),  # q=16
        _make_step(2, 2, 2, 1, 1, wait_per_veh=4.0, throughput=6, speed=10.0),  # q=6
    ]
    metrics = compute_run_metrics(
        strategy=ControlStrategy.ADAPTIVE,
        telemetry=steps,
        total_vehicles_spawned=10,
        avg_travel_time_sec=42.5,
        coordination_events_count=2,
    )

    assert isinstance(metrics, RunSummaryMetrics)
    assert metrics.total_vehicles_spawned == 10
    assert metrics.total_vehicles_completed == 6
    assert metrics.avg_queue_length == pytest.approx((10 + 16 + 6) / 3, rel=1e-3)
    assert metrics.peak_queue_length == 16
    assert metrics.avg_travel_time_sec == pytest.approx(42.5)
    assert metrics.avg_speed_mps == pytest.approx(8.0)
    assert metrics.max_waiting_time_sec >= metrics.avg_waiting_time_sec
    assert metrics.coordination_events_count == 2


def test_compare_strategies_calculates_percentage_improvements() -> None:
    """compare_strategies quantifies waiting time, queue, throughput, and travel improvements."""
    baseline = RunSummaryMetrics(
        strategy=ControlStrategy.FIXED_TIME,
        total_vehicles_spawned=200,
        total_vehicles_completed=150,
        avg_waiting_time_sec=40.0,
        max_waiting_time_sec=90.0,
        avg_queue_length=20.0,
        peak_queue_length=45,
        avg_travel_time_sec=80.0,
        avg_speed_mps=5.5,
        coordination_events_count=0,
    )
    candidate = RunSummaryMetrics(
        strategy=ControlStrategy.ADAPTIVE,
        total_vehicles_spawned=200,
        total_vehicles_completed=180,
        avg_waiting_time_sec=24.0,
        max_waiting_time_sec=50.0,
        avg_queue_length=12.0,
        peak_queue_length=28,
        avg_travel_time_sec=60.0,
        avg_speed_mps=8.2,
        coordination_events_count=4,
    )

    cmp = compare_strategies(baseline, candidate)
    assert cmp.waiting_time_reduction_pct == pytest.approx(40.0)
    assert cmp.queue_length_reduction_pct == pytest.approx(40.0)
    assert cmp.throughput_change_pct == pytest.approx(20.0)
    assert cmp.travel_time_reduction_pct == pytest.approx(25.0)


def test_telemetry_to_records_flattens_steps() -> None:
    """telemetry_to_records produces chart-ready dictionaries."""
    steps = [_make_step(0, 3, 1, 2, 0, wait_per_veh=2.0, throughput=2)]
    rows = telemetry_to_records(steps)
    assert len(rows) == 1
    assert rows[0]["total_queue"] == 6
    assert rows[0]["throughput_cumulative"] == 2


def test_telemetry_to_dataframe_returns_pandas_dataframe() -> None:
    """telemetry_to_dataframe converts telemetry into a Pandas DataFrame."""
    steps = [
        _make_step(0, 3, 1, 2, 0, wait_per_veh=2.0, throughput=2),
        _make_step(1, 2, 0, 1, 1, wait_per_veh=1.0, throughput=4),
    ]
    df = telemetry_to_dataframe(steps)
    assert len(df) == 2
    assert list(df["total_queue"]) == [6, 4]
    assert list(df["throughput_cumulative"]) == [2, 4]


def test_compute_run_metrics_rejects_empty_telemetry() -> None:
    """compute_run_metrics must raise ValueError on empty telemetry."""
    with pytest.raises(ValueError):
        compute_run_metrics(
            strategy=ControlStrategy.FIXED_TIME,
            telemetry=[],
            total_vehicles_spawned=0,
            avg_travel_time_sec=0.0,
        )
