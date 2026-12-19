# System Architecture — AI Smart Traffic Simulation & Optimization

## 1. Architectural Overview

The system follows a strictly layered, modular Python architecture that separates **traffic simulation**, **signal control logic**, **telemetry & analytics**, **OpenAI-powered explanation**, and **Streamlit presentation**.

```mermaid
flowchart TD
    UI["Streamlit UI (ui/app.py & ui/components/)"] -->|"SimulationConfig"| RUN["Simulation Runner (src/simulation_runner.py)"]
    UI -->|"Demand Params"| GEN["Demand Generator (src/demand_generator.py)"]
    GEN -->|"SUMO .rou.xml"| SUMO["Eclipse SUMO (sumo_files/)"]
    RUN <-->|"TraCI Step Loop"| SUMO
    RUN <-->|"State -> Phase Decision"| CTRL["Controllers (src/controllers/)"]
    CTRL --> COORD["Inter-Junction Coordination (coordination.py)"]
    RUN -->|"Step Snapshot"| TEL["Telemetry Collector (src/telemetry.py)"]
    TEL -->|"StepTelemetry List"| ANA["Analytics Engine (src/analytics.py)"]
    ANA -->|"Comparison & Metrics"| UI
    ANA -->|"Structured Telemetry Summary"| AI["OpenAI Explainer (src/ai_explainer.py)"]
    UI -->|"User Questions"| AI
    AI -->|"Grounded Explanation / Q&A"| UI
```

---

## 2. SUMO Network Topology (Stage 2)

### 2.1 Junction & Boundary Node Layout
The simulated corridor models two four-way signalized intersections separated by a **300 m** East-West connecting arterial road, with **200 m** external entry/exit arms on every other leg:

| Node ID | Coordinates `(x, y)` | Node Type | Role |
| :--- | :--- | :--- | :--- |
| `J_A` | `(0, 0)` | `traffic_light` | Junction A (West intersection) |
| `J_B` | `(300, 0)` | `traffic_light` | Junction B (East intersection) |
| `N_A`, `S_A`, `W_A` | `(0, 200)`, `(0, -200)`, `(-200, 0)` | `priority` | Junction A North, South, West boundary nodes |
| `N_B`, `S_B`, `E_B` | `(300, 200)`, `(300, -200)`, `(500, 0)` | `priority` | Junction B North, South, East boundary nodes |

### 2.2 Edge Naming Convention & Lane Configuration
All roads have **2 lanes per direction** (`numLanes="2"`, speed limit `13.89 m/s` ≈ `50 km/h`) using `<fromNode>_to_<toNode>` naming:
- **Connecting Arterial Road (300 m):**
  - Eastbound (`J_A` → `J_B`): `J_A_to_J_B`
  - Westbound (`J_B` → `J_A`): `J_B_to_J_A`
- **Junction A Entry / Exit Edges:**
  - Entry: `N_A_to_J_A`, `S_A_to_J_A`, `W_A_to_J_A`
  - Exit: `J_A_to_N_A`, `J_A_to_S_A`, `J_A_to_W_A`
- **Junction B Entry / Exit Edges:**
  - Entry: `N_B_to_J_B`, `S_B_to_J_B`, `E_B_to_J_B`
  - Exit: `J_B_to_N_B`, `J_B_to_S_B`, `J_B_to_E_B`

Lane connections in `sumo_files/network.con.xml` map lane `0` (rightmost) to right-turn + straight movements and lane `1` (leftmost) to straight + left-turn movements, with turnarounds disabled (`--no-turnarounds=true`).

### 2.3 Traffic Light IDs & Signal Phase Configuration
- **Traffic Light IDs:** `J_A` and `J_B` (type `static`, defined in `sumo_files/network.nod.xml`).
- **Four-Phase Cycle:**
  - **Phase 0:** North-South Green (`30s`)
  - **Phase 1:** North-South Yellow (`3s`)
  - **Phase 2:** East-West Green (`30s`)
  - **Phase 3:** East-West Yellow (`3s`)
- **Link Ordering Rule:** Controlled link indices (`linkIndex`) are generated dynamically by `netconvert` when compiling `sumo_files/network.net.xml`. **Do not assume link string positions.** After running `netconvert`, inspect the `<tlLogic id="J_A">` and `<tlLogic id="J_B">` blocks in `sumo_files/network.net.xml` (or query `traci.trafficlight.getControlledLinks(...)`) before implementing signal-phase overrides in Stage 3.

---

## 3. Traffic Demand Generator & Reproducibility (Stage 2)

### 3.1 Route Generation Process (`src/demand_generator.py`)
1. Reads valid edge IDs and `(from, to)` transitions directly from `sumo_files/network.edg.xml` and `sumo_files/network.con.xml`.
2. Maps each configured entry approach (`J_A_north`, `J_A_south`, `J_A_west`, `J_B_north`, `J_B_south`, `J_B_east`) to weighted local-turn and corridor routes (`APPROACH_ROUTE_CATALOG`).
3. Samples Poisson inter-arrival intervals (`expovariate(rate_vph / 3600)`) over `[0, duration_sec)` and assigns `car` (default) or `bus` (`bus_ratio`).
4. Sorts all vehicles strictly by departure time and writes `<vType>`, `<route>`, and uniquely-ID'd `<vehicle>` records (`veh_00000_car`, ...) to `.rou.xml`.

### 3.2 Scenario Configuration (`src/config.py`)
Arrival presets (`SCENARIO_PRESET_RATES`) are centralized in `src/config.py`:
- `balanced`: Uniform 350 vph across all 6 entry approaches.
- `asymmetric`: Heavy North-South flow (550–650 vph) vs. light East-West flow (200 vph).
- `corridor_surge`: Heavy Eastbound demand on `J_A_west` (900 vph) feeding `J_A_to_J_B`.
- `peak_rush_hour`: High saturation demand (600–750 vph) across all approaches.

### 3.3 Random Seed Strategy
Each approach derives a deterministic 64-bit integer seed via `SHA-256(f"{random_seed}:{approach}")` rather than Python's process-salted `hash()`. This guarantees:
- **Exact reproducibility** across Python processes and operating systems for the same `(scenario, duration_sec, random_seed)`.
- **Fair strategy benchmarking**, since Fixed-Time and Adaptive controllers consume the exact same generated `.rou.xml` file.

---

## 4. Module Responsibilities

| Module | Responsibility |
| :--- | :--- |
| `src/config.py` | Loads `.env` variables, detects `SUMO_HOME` / `sumo` binary, stores network mappings, scenario presets, and default timing/congestion thresholds. |
| `src/schemas.py` | Defines Pydantic v2 data models (`SimulationConfig`, `ScenarioConfig`, `ControllerConfig`, `StepTelemetry`, `RunSummaryMetrics`, `StrategyComparison`, `AIExplanationResponse`, `SimulationResult`). |
| `src/demand_generator.py` | Generates and statically validates deterministic `.rou.xml` vehicle route files from configurable per-approach arrival rates and random seeds. |
| `src/controllers/base.py` | Abstract `BaseTrafficController` interface ensuring controllers are hot-swappable without modifying the simulation runner. |
| `src/controllers/fixed_time.py` | Baseline controller using static North-South (`30s`), East-West (`30s`), and Yellow (`3s`) timings. |
| `src/controllers/adaptive.py` | Queue- and waiting-time-aware adaptive signal controller with `min_green`/`max_green` bounds and anti-starvation fairness. |
| `src/controllers/coordination.py` | Monitors connecting-road occupancy between Junction A and Junction B and gates upstream releases when downstream occupancy exceeds the threshold. |
| `src/controllers/sumo_adapter.py` | Inspects compiled SUMO `network.net.xml` link geometries and `<tlLogic>` definitions to translate `SignalPhase` enums to SUMO phase indices without assuming link ordering. |
| `src/simulation_runner.py` | Provides `build_controller`, `prepare_route_file`, `save_simulation_result`, `run_simulation`, and `run_strategy_comparison` orchestrating headless SUMO startup, TraCI step loop, controller invocation, telemetry collection, and guaranteed `traci.close()` teardown. |
| `src/telemetry.py` | `TelemetryCollector` queries TraCI (or records step snapshots) for per-second queues, waiting times, speeds, signal phases, throughput, connecting-road occupancy, and trip travel times. |
| `src/analytics.py` | Pure KPI computation (`compute_run_metrics`, `compare_strategies`, `telemetry_to_records`, `telemetry_to_dataframe`) calculating wait, queue, speed, throughput, travel time, and percentage improvements. |
| `src/ai_explainer.py` | `AITrafficExplainer` integrates OpenAI (`gpt-4o-mini`) via JSON-grounded prompts to summarize runs, compare strategies, diagnose congestion, recommend improvements, and answer user questions—with deterministic rule-based fallback. |
| `ui/app.py` & `ui/components/` | Semi-light SaaS Streamlit + Plotly dashboard (`sidebar.py`, `overview.py`, `network_view.py`, `charts.py`, `comparison.py`, `ai_panel.py`) wired directly to backend simulation, analytics, and AI services. |

---

## 5. Signal Controller & Coordination Design (Stage 3)

### 5.1 Fixed-Time Controller (`FixedTimeController`)
- Strictly cycles `NS_GREEN (30s)` → `NS_YELLOW (3s)` → `EW_GREEN (30s)` → `EW_YELLOW (3s)` (total 66s cycle, configurable via `ControllerConfig`).
- Deterministic per `step % cycle_length_sec` and ignores queue lengths.

### 5.2 Adaptive Controller (`AdaptiveController`)
- **State Machine:** Tracks per-junction `current_phase`, `steps_in_phase`, `pending_green`, and per-direction red-waiting step counters (`ns_red_wait_steps`, `ew_red_wait_steps`).
- **Minimum & Maximum Green:** Enforces `adaptive_min_green_sec` (`10s`) before any switch and triggers forced transition at `adaptive_max_green_sec` (`60s`) whenever the opposing direction has waiting vehicles.
- **Yellow Transitions:** Every green-to-green change transitions cleanly through `yellow_sec` (`3s`) of `NS_YELLOW` or `EW_YELLOW`.
- **Demand Scoring & Hysteresis:** Combines queue length and accumulated waiting time (`queue + 0.1 * waiting_time_sec`) and switches only when the active approach empties or opposing demand exceeds `active_score * 1.25 + 2.0`, preventing oscillation on balanced queues.
- **Starvation Prevention:** Forces service to a waiting red approach once `max(red_wait_steps, waiting_time_sec) >= starvation_limit_sec` (`50s`).

### 5.3 Inter-Junction Coordination (`InterJunctionCoordinator`)
- Evaluates `connecting_road_occupancy >= congestion_threshold` (default `0.75`, configurable).
- Logs transition events (`GATE_UPSTREAM_EW` / `RELEASE_UPSTREAM_GATE`) as `CoordinationEvent` records.
- While active, restricts upstream `J_A` from holding or entering `EW_GREEN` (after `min_green`) while allowing downstream `J_B` to clear the connecting road normally, and resumes normal adaptive switching at `J_A` once occupancy falls below the threshold.

### 5.4 SUMO Signal Adapter (`SumoSignalAdapter`)
- Keeps controller logic completely decoupled from SUMO/TraCI.
- Inspects edge coordinates and `<connection tl="..." linkIndex="..."/>` + `<tlLogic>` definitions inside a compiled `network.net.xml` file to dynamically map `SignalPhase` values to SUMO phase indices.
