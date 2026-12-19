# AI-Powered Intelligent Traffic Management

**Institution:** Bangalore Institute of Technology (BIT), Dept. of CSE  
**Course:** BCS515B — Designing an AI Application Using OpenAI Tools (2026–2027)  

An explainable decision-support prototype for one four-way intersection. Provide one traffic observation for each of North, South, East, and West; the app validates the data, identifies demand and congestion indicators, recommends bounded green-time allocations, and compares them with an equal-time baseline. The optional OpenAI analyst explains those inputs and calculations. The default workflow is CSV/manual-data analysis: it does not run SUMO, simulate vehicles, or control real traffic signals.

---

## Main application

- CSV upload and manual-entry table, plus four labeled **synthetic** sample datasets under `data/samples/`.
- Validation for exactly one row per direction, non-negative counts and wait times, and optional queue/interval/timestamp fields. Missing optional fields are not fabricated.
- Demand scores from documented, configurable weights (vehicle count 50%, waiting time 30%, queue length 20% by default); available fields are normalized and missing optional fields excluded.
- Deterministic green-time allocation with configurable cycle budget and per-approach minimum/maximum bounds. The equal-time baseline uses the same bounds and budget.
- Compact tables and written reasons rather than simulation playback or complex charts. Export validated input and recommendations as CSV/JSON.
- Grounded OpenAI explanation and question answering when configured, with a labeled local fallback when not available.

The recommendation is based on a static observation; it is not evidence of reduced real-world delay or a certified traffic-engineering timing plan. The former SUMO/TraCI simulation tools remain available separately for optional experimentation.

---

## Prerequisites & Environment Setup

1. **Python 3.11+**
2. **Eclipse SUMO 1.18+ (optional, for the retained simulation tools only)**
   - Windows: Download and install from [Eclipse SUMO Downloads](https://eclipse.dev/sumo/).
   - Set `SUMO_HOME` (e.g., `C:\Program Files (x86)\Eclipse\Sumo`) and add `%SUMO_HOME%\bin` to `PATH`.
   - Verify in PowerShell:
     ```powershell
     echo $env:SUMO_HOME
     sumo --version
     sumo-gui --version
     netconvert --version
     ```

3. **Install Python Dependencies:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

4. **Configure Environment Variables (API Key Safety):**
   ```powershell
   Copy-Item .env.example .env
   ```
   Edit `.env` and add your `OPENAI_API_KEY`. Never commit `.env` (already excluded in `.gitignore`). If `OPENAI_API_KEY` is omitted, the AI Traffic Analyst automatically uses its deterministic rule-based fallback.

---

## Running the data-analysis application

Launch the primary app from the project root:
   ```powershell
   streamlit run app.py
   ```

Select a synthetic sample, upload a CSV, or choose manual entry. CSV columns are `direction`, `vehicle_count`, and `avg_waiting_time_sec`; `queue_length`, `observation_interval_sec`, and `timestamp` are optional. The four direction values must be North, South, East, and West exactly once each.

Set `OPENAI_API_KEY` in `.env` to enable generated explanations and data-grounded Q&A. Without it, analysis and recommendations remain available and the analyst uses a clearly labeled local response.

### Optional SUMO simulation

The retained two-junction SUMO/TraCI application is separate from the primary workflow. Compile the network and launch its existing dashboard only if you want to inspect the simulation:
   ```powershell
   netconvert `
     --node-files=sumo_files/network.nod.xml `
     --edge-files=sumo_files/network.edg.xml `
     --connection-files=sumo_files/network.con.xml `
     --output-file=sumo_files/network.net.xml `
     --no-turnarounds=true
   streamlit run ui/app.py
   ```

## Tests

Run the automated suite from the project root:
  ```powershell
  python -m pytest -q
  ```

## Suggested demonstration

1. Launch `streamlit run app.py` and select **Asymmetric traffic — synthetic**.
2. Inspect the observations and the East approach's demand score.
3. Open **Signal plan** to compare its proposed green allocation with the equal-time baseline.
4. Open **AI analyst** and ask why one approach receives more green time.
5. Switch to balanced synthetic observations and inspect how the allocation changes.

Clearly identify uploaded or sample data as static observations; do not present allocation differences as measured traffic improvements.

---

## Documentation

- [Product Requirements Document](PRD.md)
- [System Architecture](docs/architecture.md)
- [Implementation Plan](docs/implementation_plan.md)
