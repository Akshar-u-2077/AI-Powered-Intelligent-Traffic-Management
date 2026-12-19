# AI-Powered Intelligent Traffic Management — Project Status & Context

**Course:** BCS515B — Designing an AI Application Using OpenAI Tools (BIT CSE)  
**Primary App:** `app.py`  
**Launch Command:** `.\.venv\Scripts\streamlit.exe run app.py`  
**Test Command:** `.\.venv\Scripts\python.exe -m pytest -q`

---

## 1. Current UI & Layout Architecture (`app.py`)
- **Design System:** Light-blue glass-card theme (`#F4F8FC` background, `#FFFFFF` bordered cards with soft shadows/hover elevation, `#79A9D8` primary blue, `#527FA9` accent, `#263746` text, `#E1EAF2` borders).
- **No Left Sidebar:** Streamlit's left sidebar is hidden; **Data Source & Signal Settings** live in compact top expanders.
- **Top Button Navigation:**
  1. **Overview** — 4 KPI metrics (`Priority Approach`, `Total Vehicles`, `Heavy Traffic`, `Data Source`), 4 approach cards with human-readable **Congestion Level** badges (`🔴 High`, `🟡 Moderate`, `🟢 Low` instead of raw decimal demand scores), JSON export, and collapsed `Details & Limitations`.
  2. **Traffic Lab** — 2×2 grid of approach cards with vehicle-count sliders, wait-time and optional queue-length inputs, unapplied-changes warning, **Run Traffic Analysis**, **Reset to Original Dataset**, and `Change vs. Original Dataset` comparison table.
  3. **What-If** — Backed by `src/scenarios.py` with 5 scenarios:
     - `Balanced Traffic`
     - `Peak-Hour Traffic`
     - `Sudden Traffic Surge (+50% on a selected direction)`
     - `Reduced Traffic (-50% across all directions)`
     - `Custom Scenario`
     Includes 1-click **Apply Scenario to Active Dataset**, **Reset Original**, and JSON export.
  4. **Signal Plan** — 4 visual timing cards comparing Recommended Green vs. Equal-Time Baseline + plain-English priority summary.
  5. **Traffic Data** — Compact validated observations table with **Congestion Level** and CSV download.
- **Persistent Right Sidebar (`AI Traffic Analyzer`):**
  - Clean, non-chat analyzer panel for the active dataset (no chat bubbles or chat history).
  - **Analyze Traffic** button + 3 one-click focus buttons (**Bottlenecks**, **Timings**, **What-If**).
  - Displays short, grounded bullet-point insights.

---

## 2. AI Provider & Grounding (`src/traffic_analyst.py`)
- **Primary Provider:** Local **Ollama** (`qwen2.5:1.5b` at `http://localhost:11434`) via standard-library `urllib.request` (`POST /api/chat`, `num_predict: 140`, `temperature: 0.1`, `timeout_sec: 10.0` for fast, concise bullet-point answers).
- **Secondary Provider (Optional):** OpenAI (`OPENAI_API_KEY` in `.env`, not required).
- **Fallback:** Always-available deterministic rule-based analyzer when Ollama is offline.
- **Grounding:** All scores, rankings, and green-time allocations are computed in Python (`src/traffic_data.py`, `src/signal_optimizer.py`) and passed as compact `DATA_JSON`. Missing optional fields (`queue_length`) are never fabricated.

---

## 3. Core Modules & Retained Simulation Files
- `src/traffic_data.py` — Input validation (`validate_traffic_data`) and demand scoring/ranking (`analyze_traffic`).
- `src/signal_optimizer.py` — Deterministic bounded green-time allocator (`allocate_green_times`, `fixed_time_baseline`).
- `src/scenarios.py` — What-If scenario generation and comparison.
- `src/traffic_analyst.py` — Local Ollama (`qwen2.5:1.5b`), optional OpenAI, and rule-based fallback.
- `data/samples/` — 4 synthetic CSV datasets (`asymmetric_traffic.csv`, `balanced_traffic.csv`, `peak_hour_congestion.csv`, `low_traffic.csv`).
- Retained SUMO/TraCI modules (`src/controllers/`, `src/simulation_runner.py`, `src/demand_generator.py`, `src/telemetry.py`, `src/analytics.py`, `ui/app.py`, `Frontend By Claude/app.py`) remain separate.
