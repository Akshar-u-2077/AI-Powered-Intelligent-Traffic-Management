# Product Requirements Document (PRD): AI Smart Traffic Simulation & Optimization

**Version:** 2.0 (Aligned with BIT CSE `BCS515B` OpenAI Project Guidelines)  
**Source Blueprint:** [AI - Complete Project Plan.docx](file:///d:/Operation-Internship/AI%20Project/AI%20-%20Complete%20Project%20Plan.docx)  
**Course Guidelines:** `BCS515B` — Artificial Intelligence (*Designing an AI Application Using OpenAI Tools*, 2026–27 ODD, Batch 2024)  
**Institution:** Bangalore Institute of Technology (BIT), Dept. of Computer Science & Engineering  
**Team Size:** 3–4 Members | **Total Marks:** 15 (Design & Implementation: 5, Project Report: 5, Presentation & Demo: 5)  
**Status:** Ready for Implementation  

---

## 1. Domain & Problem Definition (Guidelines 1 & 2)

### 1.1 Selected Real-World Domain
**Primary Domain:** **Sustainability & Smart Urban Mobility** (aligned with the *Sustainability* domain in the course guidelines).  
Urban intersections operating on rigid, fixed-time traffic lights cause unnecessary vehicle idling, wasted fuel, elevated tailpipe emissions, and cascading corridor gridlock. Applying AI-driven adaptive signal control and LLM-powered operational explainability directly supports sustainable urban transport by minimizing idle time and improving intersection throughput.

### 1.2 Problem Statement
Traditional traffic signals cycle using static, pre-programmed durations (e.g., 30 seconds North-South, 30 seconds East-West) regardless of actual traffic demand. When traffic volume is asymmetric or surges along a connected corridor, queues grow rapidly on high-demand approaches while green time is wasted on empty roads—and downstream congestion at one intersection spills back into adjacent intersections.

### 1.3 Need & Relevance
- **Why this application is needed:** City operators, students, and traffic engineers need an accessible, visual testbed to *simulate* multi-intersection congestion, *test* intelligent signal control vs. fixed-time baselines, and *understand* why specific timing strategies succeed or fail without risking live road infrastructure.
- **Role of OpenAI Tools:** Raw traffic simulation logs (thousands of per-second queue and delay readings) are difficult for non-specialists to interpret. Integrating OpenAI models turns quantitative telemetry into clear natural-language diagnostics, comparative explanations, and actionable timing recommendations.

### 1.4 Objectives
1. Simulate **two connected four-way intersections (Junction A and Junction B)** linked by a main arterial road in SUMO.
2. Generate realistic traffic demand with configurable arrival rates and vehicle types (cars and optional buses).
3. Implement and compare **Fixed-Time Control** (baseline) against **Adaptive Traffic Control** (queue + wait-time aware with inter-junction coordination) and optional **Q-Learning Reinforcement Learning**.
4. Monitor real-time vehicle queues, waiting times, throughput, travel times, and congestion buildup across both junctions.
5. Present results interactively via a **Streamlit + Plotly** dashboard with comparison tables, graphs, and screenshots.
6. Integrate the **OpenAI API** (prompt engineering, telemetry summarization, question answering, and recommendation generation) to explain simulation outcomes in natural language.

### 1.5 Target Users
- **Urban Mobility / Traffic Students & Researchers:** Learning and demonstrating adaptive signal optimization and multi-junction coordination.
- **Traffic & Sustainability Analysts:** Evaluating how adaptive timings reduce idle delay and congestion compared to legacy fixed-time schedules.
- **Faculty Evaluators & Reviewers:** Inspecting live comparative demonstrations, structured result tables, visualizations, and AI-assisted explanations.

### 1.6 Inputs, Expected Outputs, and Constraints

| Category | Specification |
| :--- | :--- |
| **Inputs** | • Scenario preset or custom arrival rates (vehicles/hour per approach for Junction A & B)<br>• Simulation duration (`300s–1800s`), vehicle mix (cars, optional buses), random seed<br>• Control strategy (`Fixed-Time`, `Adaptive`, or optional `Q-Learning`) + coordination toggle<br>• Signal parameters (`fixed green`, `yellow`, `min/max green`, `starvation limit`, `congestion threshold`)<br>• Natural-language user queries in the AI Copilot panel |
| **Expected Outputs** | • Interactive 2-intersection network visualization showing queues, signal phases, and gating status<br>• Step-level telemetry & aggregate KPI comparison tables (Fixed-Time vs. Adaptive vs. Q-Learning)<br>• Interactive Plotly graphs (queue length over time, waiting time trends, throughput bars, phase timelines)<br>• OpenAI-generated executive summary, comparative root-cause explanation, optimization recommendations, and Q&A answers<br>• Reproducible sample input/output logs and exportable figures/tables for the project report |
| **Constraints** | • **Development Horizon:** Core MVP designed to be buildable within tight academic timelines (1-day core build blueprint; no heavy PPO/GPU training required)<br>• **Hardware / Runtime:** Runs locally on standard CPU laptops using headless `sumo` (< 10s for a 600s run)<br>• **Reproducibility:** Same random seed and demand routes must be used across strategies for fair benchmarking<br>• **API & Safety:** OpenAI API key stored in `.env`; graceful fallback if API is unavailable; zero hallucinated numbers (all AI claims grounded strictly in measured telemetry) |

---

## 2. Scope & Phasing

| Capability | Priority | Scope Decision |
| :--- | :--- | :--- |
| Two connected 4-way intersections (Junction A & Junction B) | **P0** | Core MVP |
| Main bidirectional connecting road + entry/exit roads | **P0** | Core MVP |
| Random & configurable vehicle arrival generation (Cars; optional Buses) | **P0** (Cars) / **P1** (Buses) | Core + Extended |
| Fixed-Time traffic signal controller (baseline) | **P0** | Core MVP |
| Adaptive traffic signal controller (queue + accumulated wait time) | **P0** | Core MVP |
| Basic inter-junction coordination (congestion gating A $\leftrightarrow$ B) | **P0** | Core MVP |
| Telemetry collection & congestion analytics | **P0** | Core MVP |
| Streamlit + Plotly interactive dashboard & algorithm comparison | **P0** | Core MVP |
| OpenAI API insights (summarization, Q&A, recommendations) | **P0** | Core MVP |
| Tabular / Discrete Q-Learning RL controller + training script | **P1** | Optional / Phase 2 |
| Scenario presets (*Balanced*, *Asymmetric*, *Corridor Surge*, *Rush Hour*) | **P1** | Full-Fledged |
| Exportable tables/reports (CSV/JSON telemetry, Markdown summary) | **P2** | Full-Fledged |

---

## 3. OpenAI Tools & Supporting Tech Stack (Guideline 3)

### 3.1 Technology Selection & Purpose

| Layer | Tool / Model / Library | Version / Role | Purpose in Application |
| :--- | :--- | :--- | :--- |
| **OpenAI LLM API** | **OpenAI Python SDK** (`openai`) using `gpt-4o-mini` (default) / `gpt-4o` | `openai >= 1.12` | Powers natural-language telemetry summarization, comparative root-cause explanations, engineering recommendations, and interactive Q&A over simulation runs. |
| **Traffic Simulator** | **Eclipse SUMO** (`sumo`, `sumo-gui`, `netconvert`) | `1.18+` | Microscopic traffic simulation engine modeling roads, lanes, vehicle physics, arrivals, and signalized intersections (Junction A & Junction B). |
| **Simulation Control Bridge** | **TraCI** (`traci` / optional `libsumo`) | Bundled with SUMO | Enables step-by-step Python communication with SUMO to read real-time lane queues/waiting times and dynamically switch signal phases. |
| **Application Framework** | **Streamlit** | `1.32+` | Provides the interactive web UI for scenario configuration, running simulations, viewing network state, comparing strategies, and chatting with the OpenAI Copilot. |
| **Data Visualization** | **Plotly** | `5.18+` | Renders interactive time-series charts, strategy comparison bar charts, signal phase timelines, and 2D intersection schematics for live demos and report figures. |
| **Analytics & RL Math** | **Pandas** & **NumPy** | `2.0+` / `1.24+` | Aggregates step-level telemetry into KPI tables, computes percentage improvements ($\Delta\%$), and supports optional Q-table arrays. |
| **Config & Validation** | **Pydantic** & **python-dotenv** | `2.x` / `1.0+` | Enforces validated schemas for simulation inputs/telemetry and securely loads `OPENAI_API_KEY` from `.env`. |
| **Testing** | **pytest** | `8.0+` | Verifies demand generation, fixed/adaptive controller logic, coordination gating, and end-to-end simulation execution. |

---

## 4. System Architecture & End-to-End Workflow (Guideline 4)

### 4.1 Architecture Diagram

```mermaid
flowchart TD
    U["User Inputs (Streamlit UI)<br/>Arrival Rates, Strategy, Seed, AI Questions"] --> DG["Traffic Demand Generator<br/>(Generates SUMO .rou.xml routes)"]
    DG --> SUMO["SUMO Traffic Simulation<br/>(Junction A & Junction B + Connecting Road)"]
    SUMO <-->|"TraCI Step-by-Step Control & Telemetry"| CTRL["Python Traffic Controller<br/>(Fixed-Time | Adaptive | Q-Learning)"]
    CTRL --> AN["Performance Analytics Engine<br/>(Waiting Time, Queue Length, Throughput, Travel Time)"]
    AN --> UI["Streamlit + Plotly Dashboard<br/>(Tables, Graphs, 2D Schematic, Run History)"]
    AN -->|"Structured JSON Telemetry Summary"| OAI["OpenAI API Service (gpt-4o-mini)<br/>(Prompt Engineering, Summarization, Q&A)"]
    U -->|"Follow-up Questions"| OAI
    OAI -->|"Grounded Explanations & Recommendations"| UI
```

### 4.2 How User Inputs Are Processed into Expected Outputs
1. **Input Capture (`Streamlit`):** User chooses a scenario preset or custom arrival rates, simulation duration, random seed, and control strategy (`Fixed-Time`, `Adaptive`, or `Compare All`).
2. **Demand Creation (`demand_generator.py`):** Python translates arrival parameters into a deterministic SUMO route file (`.rou.xml`) with vehicles entering external approaches and traversing Junction A $\leftrightarrow$ Junction B.
3. **Closed-Loop Simulation (`simulation_runner.py` + `TraCI`):** Every simulated second ($\Delta t = 1\text{ s}$), TraCI queries halting vehicle counts, lane occupancy, and accumulated waiting time at both junctions. The active Python controller computes the next signal phase (respecting yellow transitions, anti-starvation, and Junction A $\leftrightarrow$ B gating) and writes the phase command back to SUMO.
4. **Analytics Aggregation (`analytics.py`):** Step-level logs are compiled into Pandas DataFrames and `RunSummaryMetrics`, calculating Fixed-Time vs. Adaptive deltas ($\Delta\%$) and generating Plotly figures + comparison tables.
5. **AI Integration (`ai_explainer.py` + `OpenAI API`):** Structured JSON metrics (peak queues, avg waiting times, throughput, coordination gating counts, and key congestion timestamps) are injected into a carefully engineered prompt template and sent to the OpenAI API. The model returns grounded explanations and recommendations—and answers follow-up user questions using the same verified telemetry context.

---

## 5. AI Capabilities, Techniques & Justification (Guideline 5)

This project combines **two complementary AI layers**: (1) **OpenAI LLM capabilities** for interpretation and decision support, and (2) **AI traffic signal control** for real-time optimization.

### 5.1 OpenAI Capabilities & Techniques Used

| Capability / Technique | Implementation in This Project | Justification |
| :--- | :--- | :--- |
| **Prompt Engineering (Role + Grounded Context Injection)** | System prompt defines the model as a *Traffic Systems & Sustainability Analyst*. Prompts inject strict JSON telemetry snapshots and instruct the model to cite *only* observed run numbers and explicitly state if a metric was not measured. | Prevents numerical hallucinations and ensures academic/engineering accuracy during live demos and Q&A. |
| **Text / Telemetry Summarization** | Condenses hundreds of simulation steps and dual-junction time-series metrics into a concise executive summary comparing baseline Fixed-Time vs. Adaptive performance. | Saves evaluators and operators from manually parsing raw CSV logs or multi-chart dashboards. |
| **Question Answering (Context-Aware Q&A)** | Interactive chat/prompt box in Streamlit sends the user's question alongside the active run's structured comparison JSON and notable event timestamps (e.g., when gating triggered at Junction B). | Enables exploratory analysis during presentation Q&A (e.g., *"Why did Junction A hold Eastbound cars?"* or *"Which direction benefited most?"*). |
| **Analytical Content Generation (Recommendations)** | Generates bulleted signal-tuning and sustainability recommendations (e.g., adjusting `max_green`, lowering `downstream_congestion_threshold`, or tuning phase splits) tied directly to observed bottlenecks. | Bridges simulation metrics and practical traffic engineering action items. |

### 5.2 Traffic Signal Control Techniques & Justification

| Strategy | Technique | Justification |
| :--- | :--- | :--- |
| **Strategy 1: Fixed-Time (Baseline)** | Predefined static cycle (`30s` NS green, `30s` EW green, `3s` yellow). | Essential control group to quantify congestion buildup under demand-blind scheduling. |
| **Strategy 2: Adaptive Control + Coordination (Primary)** | Real-time queue & accumulated-wait scoring with `min_green`/`max_green` bounds, anti-starvation cap, and downstream congestion gating (A $\leftrightarrow$ B). | Directly reacts to asymmetric demand and prevents downstream spillback reliably without requiring hours of RL hyperparameter tuning. |
| **Strategy 3: Q-Learning RL (Optional / P1)** | Tabular Q-learning with discretized `(queue_NS, queue_EW, phase)` states and wait/queue-reduction reward. | Demonstrates true learned sequential decision-making as an extension, while avoiding complex, unstable PPO training within a tight project schedule. |

### 5.3 Results Presentation Format (Required for Report & Demo)
All experiments must be presentable in the dashboard and exportable for the project report in three formats:
1. **Comparison Tables:** Side-by-side KPI table (`Avg Waiting Time`, `Max Waiting Time`, `Avg Queue Length`, `Peak Queue`, `Throughput`, `Avg Travel Time`, `% Improvement`).
2. **Graphs (Plotly):** Queue length time-series, waiting time comparison, per-direction bar chart, and signal phase timeline.
3. **Screenshots & Sample I/O:** High-resolution dashboard screenshots, sample user inputs, raw telemetry excerpts, and verbatim OpenAI API responses.

---

## 6. Traffic Network & Functional Specifications

### 6.1 SUMO Network Design (Junction A & Junction B)
- **Intersections:** Two 4-way signalized junctions: **Junction A** (West) and **Junction B** (East).
- **Connecting Road:** Bidirectional multi-lane arterial road (`250m–400m`) connecting Junction A's East leg to Junction B's West leg.
- **Entry & Exit Roads:** External North, South, West approaches at Junction A; North, South, East approaches at Junction B.
- **Signal Phases (per junction):** `0: NS Green`, `1: NS Yellow (3s)`, `2: EW Green`, `3: EW Yellow (3s)`.

### 6.2 Functional Requirements

#### Epic A: Network & Demand Generator (`FR-1`)
- **`FR-1.1` Parametric Network:** Versioned `.nod.xml`, `.edg.xml`, `.con.xml`, `.net.xml`, and `.sumocfg` built with `netconvert`.
- **`FR-1.2` Route & Arrival Generator:** Generate `.rou.xml` from configurable arrival rates (vehicles/hour), simulation horizon, car/bus mix, and random seed.
- **`FR-1.3` Scenario Presets:** *Balanced Flow*, *Asymmetric (Heavy NS / Light EW)*, *Corridor Surge (A $\rightarrow$ B)*, and *Peak Rush Hour*.

#### Epic B: Traffic Signal Controllers (`FR-2`)
- **`FR-2.1` Unified Interface:** Common `BaseTrafficController.step(state)` contract for hot-swapping strategies under identical traffic demand.
- **`FR-2.2` Fixed-Time Controller:** Static NS/EW green durations + `3s` yellow transitions.
- **`FR-2.3` Adaptive Controller:** Evaluates halting vehicles per approach, extends/switches green dynamically within `[min_green, max_green]`, and enforces **anti-starvation** when red-phase waiting time exceeds a threshold (e.g., `50s`).
- **`FR-2.4` Inter-Junction Coordination:** Monitors Junction B's incoming connecting-road occupancy; when congestion exceeds threshold (e.g., `75%`), Junction A meters/restricts Eastbound releases toward Junction B until downstream clears.
- **`FR-2.5` Q-Learning Controller (Optional / P1):** Discretized state-action Q-table with reward $R_t = -(\alpha \cdot \Delta \text{WaitTime}_t + \beta \cdot \text{QueueLength}_t)$, offline trainer, and inference mode.

#### Epic C: Simulation Engine & Analytics (`FR-3` & `FR-4`)
- **`FR-3.1` Headless & GUI Modes:** Fast headless `sumo` execution for dashboard benchmarking, plus optional `sumo-gui` toggle for live visual inspection.
- **`FR-3.2` Safe TraCI Lifecycle:** Guaranteed `traci.close()` cleanup on completion or error.
- **`FR-4.1` Telemetry & KPIs:** Record per-second queues, waiting times, phases, gating events, throughput, and travel times; compute Fixed-Time vs. Adaptive $\Delta\%$ comparison tables.

#### Epic D: Streamlit + Plotly Dashboard (`FR-5`)
- **`FR-5.1` Control Panel:** Scenario presets, arrival sliders, strategy selector, coordination toggle, and one-click **"Compare All Strategies"** benchmark button.
- **`FR-5.2` 2-Intersection Live/Playback View:** Interactive schematic of Junction A, Junction B, connecting road, queue counts, signal states, and active gating badge.
- **`FR-5.3` Charts & Tables:** KPI metric cards with $\Delta\%$ deltas, comparison data table, and interactive Plotly charts (queues, wait times, throughput, signal timelines).

#### Epic E: OpenAI Copilot & Explainability (`FR-6`)
- **`FR-6.1` Automated Run Explanation:** One-click **"Explain Results with AI"** generating a grounded summary of congestion causes and adaptive improvements.
- **`FR-6.2` Interactive Q&A:** Prompt box allowing evaluators/users to ask custom questions about the simulation results.
- **`FR-6.3` Engineering Recommendations & Fallback:** Produces actionable parameter tuning advice; falls back cleanly to a deterministic rule-based summary if `OPENAI_API_KEY` is missing or unreachable.

---

## 7. Non-Functional Requirements & Project Structure

### 7.1 Non-Functional Requirements
- **Performance:** 600-second headless SUMO run completes in **< 10 seconds** for smooth live demonstrations.
- **Reproducibility:** Identical random seeds and `.rou.xml` files ensure fair algorithm comparisons.
- **Security:** API keys managed via `.env` / environment variables; `.env` excluded via `.gitignore`.
- **Reliability:** Clean TraCI teardown and exception-safe OpenAI API calls.

### 7.2 Recommended Directory Structure

```text
AI Project/
├── PRD.md
├── README.md                     # Setup, SUMO_HOME, OPENAI_API_KEY, & run instructions
├── requirements.txt
├── .env.example
├── sumo_files/
│   ├── network.nod.xml
│   ├── network.edg.xml
│   ├── network.con.xml
│   ├── network.net.xml
│   ├── simulation.sumocfg
│   └── routes/
├── src/
│   ├── config.py
│   ├── demand_generator.py
│   ├── simulation_runner.py
│   ├── controllers/
│   │   ├── base.py
│   │   ├── fixed_time.py
│   │   ├── adaptive.py
│   │   └── q_learning.py         # Optional P1
│   ├── analytics.py
│   └── ai_explainer.py           # OpenAI API integration + fallback
├── ui/
│   ├── app.py                    # Streamlit entrypoint
│   └── components/
│       ├── network_view.py
│       ├── charts.py
│       └── ai_panel.py
├── tests/
│   ├── test_demand_generator.py
│   ├── test_controllers.py
│   ├── test_coordination.py
│   └── test_simulation_e2e.py
└── docs/                         # Screenshots, sample I/O, report assets
```

---

## 8. Prototype Demo, Testing & Submission Deliverables (Guidelines 6 & 7)

### 8.1 Live Demonstration Sequence (Presentation — 5 Marks)
1. **Launch App:** Start `streamlit run ui/app.py` and show the two-intersection corridor (Junction A $\leftrightarrow$ Junction B).
2. **Generate Demand:** Select an asymmetric/corridor-surge scenario and generate vehicles.
3. **Run Fixed-Time Baseline:** Show queues building up and waiting times climbing.
4. **Run Adaptive + Coordination:** Run on the *exact same* demand; highlight dynamic green switching and Junction A $\rightarrow$ B congestion gating.
5. **Compare Results:** Present the side-by-side KPI comparison table and Plotly graphs.
6. **Demonstrate OpenAI AI Copilot:** Generate an automated explanation and ask a live Q&A question about the observed results.

### 8.2 Submission Deliverables Checklist (15-Mark Alignment)

| Rubric Component | Marks | Required Artifacts from This Project |
| :--- | :---: | :--- |
| **Application Design & Implementation** | **5** | Working Python + SUMO/TraCI + Streamlit/Plotly + OpenAI API prototype (`src/`, `ui/`, `sumo_files/`), clean `.env.example`, `requirements.txt`, and passing `pytest` suite. |
| **Project Report** | **5** | Complete report covering domain & problem definition, architecture diagram, OpenAI tool details & prompt design, AI technique justification, test results, tables, Plotly graphs, screenshots, sample inputs/outputs, and setup/run instructions (`README.md`). |
| **Presentation & Demonstration** | **5** | Live 6-step prototype walkthrough, recorded/captured backup screenshots, clear explanation of both traffic logic and OpenAI prompt pipeline, and **explicit acknowledgement of AI tools used** with full team understanding of the codebase. |

### 8.3 Suggested Team Work Split (3–4 Members)
- **Member 1 — SUMO Network & Simulation Engine:** `.net.xml` topology, `demand_generator.py`, `simulation_runner.py`, TraCI tests.
- **Member 2 — AI Signal Controllers & Analytics:** `fixed_time.py`, `adaptive.py` (with coordination), optional `q_learning.py`, `analytics.py`.
- **Member 3 — OpenAI Integration & Streamlit/Plotly UI:** `ai_explainer.py`, prompt templates, `ui/app.py`, charts, 2D schematic, AI Copilot panel.
- **Member 4 (if 4-member team) — QA, Benchmarking & Report Lead:** End-to-end tests, scenario experiments, screenshot/table collection, `README.md`, and Project Report compilation.
