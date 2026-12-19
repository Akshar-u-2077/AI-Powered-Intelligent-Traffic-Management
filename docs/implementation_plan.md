# Implementation Plan — AI Smart Traffic Simulation & Optimization

## Phase 1: Project Initialization (Current Stage)
- Establish modular directory structure (`sumo_files/`, `src/`, `ui/`, `tests/`, `data/`, `docs/`).
- Implement `src/config.py` and `src/schemas.py` with full Pydantic validation.
- Define clean interfaces and placeholder implementations across `demand_generator.py`, `controllers/`, `simulation_runner.py`, `telemetry.py`, `analytics.py`, and `ai_explainer.py`.
- Create minimal modular Streamlit shell (`ui/app.py` and `ui/components/`).
- Set up `pytest` scaffolding and verify package imports and basic unit tests.

## Phase 2: SUMO Two-Intersection Network & Demand Generator (P0)
- Build `network.nod.xml`, `network.edg.xml`, `network.con.xml` for Junction A, Junction B, and the connecting arterial road.
- Compile `network.net.xml` with `netconvert` and configure `simulation.sumocfg`.
- Implement `demand_generator.py` to produce deterministic `.rou.xml` files for configurable arrival rates and vehicle classes.
- Validate network & routes with `sumo` CLI and unit tests.

## Phase 3: Signal Controllers & Coordination (P0)
- Implement `FixedTimeController` (30s NS / 3s Yellow / 30s EW / 3s Yellow).
- Implement `AdaptiveController` (queue length, waiting vehicle counts, accumulated wait time, min/max green, anti-starvation).
- Implement `InterJunctionCoordinator` (connecting-road occupancy monitoring & upstream gating).
- Write thorough unit tests for phase transitions, starvation limits, and gating thresholds.

## Phase 4: Simulation Runner, Telemetry & Analytics (P0)
- Implement `run_simulation(config, strategy, route_file)` in `simulation_runner.py` using TraCI with guaranteed cleanup.
- Implement `TelemetryCollector` in `telemetry.py` and KPI/comparison calculations in `analytics.py`.
- Run end-to-end integration tests verifying identical-demand Fixed-Time vs. Adaptive runs.

## Phase 5: OpenAI Integration & Streamlit Dashboard Integration (P0)
- Implement `ai_explainer.py` (`gpt-4o-mini` integration, grounded prompt templates, Q&A, rule-based fallback).
- Wire Streamlit components (`sidebar.py`, `network_view.py`, `charts.py`, `comparison.py`, `ai_panel.py`) to backend outputs using custom frontend design references.

## Phase 6: P1/P2 Extensions & Academic Submission Prep
- Add scenario presets (*Balanced*, *Asymmetric*, *Corridor Surge*, *Peak Rush Hour*).
- Optional: Q-Learning controller (`q_learning.py`) if P0 is fully verified.
- Add CSV/JSON/Markdown export utilities, capture screenshots/tables for the BIT `BCS515B` project report, and finalize `README.md`.
