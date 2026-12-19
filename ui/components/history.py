"""Simulation History component for browsing, opening, and comparing saved JSON runs."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Tuple

import streamlit as st

from src.analytics import compare_strategies
from src.config import RESULTS_DATA_DIR
from src.schemas import ControlStrategy, SimulationResult


def _strategy_label(res: SimulationResult) -> str:
    if res.strategy == ControlStrategy.FIXED_TIME:
        return "Fixed-Time"
    if res.config.controller.enable_coordination:
        return "Coordinated Adaptive"
    return "Adaptive"


def load_saved_runs(results_dir: Path = RESULTS_DATA_DIR) -> List[Tuple[Path, SimulationResult]]:
    """Load persisted SimulationResult JSON files sorted newest-first."""
    if not results_dir.is_dir():
        return []

    loaded: List[Tuple[Path, SimulationResult]] = []
    files = sorted(
        results_dir.glob("*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for path in files:
        try:
            res = SimulationResult.model_validate_json(path.read_text(encoding="utf-8"))
            loaded.append((path, res))
        except Exception:
            continue
    return loaded


def render_simulation_history(results_dir: Path = RESULTS_DATA_DIR) -> None:
    """Display saved runs table with Open and Compare actions."""
    st.subheader("Simulation History")

    runs = load_saved_runs(results_dir)
    if not runs:
        st.info("No saved simulation runs found in `data/results/` yet.")
        return

    table_rows = []
    file_map: Dict[str, Tuple[Path, SimulationResult]] = {}
    for path, res in runs:
        label = _strategy_label(res)
        file_map[path.name] = (path, res)
        table_rows.append(
            {
                "File": path.name,
                "Scenario": res.config.scenario.preset.value,
                "Strategy": label,
                "Duration (s)": res.config.duration_sec,
                "Seed": res.config.random_seed,
                "Completed / Spawned": f"{res.metrics.total_vehicles_completed}/{res.metrics.total_vehicles_spawned}",
                "Avg Wait (s)": round(res.metrics.avg_waiting_time_sec, 2),
                "Avg Queue": round(res.metrics.avg_queue_length, 2),
            }
        )

    st.dataframe(table_rows, width="stretch", hide_index=True)

    names = list(file_map.keys())
    col_open1, col_open2 = st.columns([3, 1])
    with col_open1:
        selected_file = st.selectbox(
            "Select a saved run to inspect",
            options=names,
            key="history_open_select",
        )
    with col_open2:
        st.write("")
        st.write("")
        if st.button("Load Selected Run", width="stretch"):
            path, res = file_map[selected_file]
            st.session_state["active_result"] = res
            st.session_state["strategy_results"] = {_strategy_label(res): res}
            st.session_state["comparison"] = None
            st.session_state["ai_analysis"] = None
            st.session_state["ai_qa_answer"] = None
            st.session_state["sim_status"] = "completed"
            st.session_state["sim_message"] = f"Loaded saved run: {path.name}"
            st.rerun()

    if len(names) >= 2:
        st.markdown("**Compare Two Saved Runs**")
        c1, c2, c3 = st.columns([2, 2, 1])
        with c1:
            base_name = st.selectbox("Baseline Run", options=names, index=min(1, len(names) - 1), key="hist_base")
        with c2:
            cand_name = st.selectbox("Candidate Run", options=names, index=0, key="hist_cand")
        with c3:
            st.write("")
            st.write("")
            if st.button("Compare Saved", width="stretch"):
                _, base_res = file_map[base_name]
                _, cand_res = file_map[cand_name]
                st.session_state["strategy_results"] = {
                    f"{_strategy_label(base_res)} ({base_name[:12]})": base_res,
                    f"{_strategy_label(cand_res)} ({cand_name[:12]})": cand_res,
                }
                st.session_state["active_result"] = cand_res
                st.session_state["comparison"] = compare_strategies(
                    base_res.metrics, cand_res.metrics
                )
                st.session_state["sim_status"] = "completed"
                st.session_state["sim_message"] = f"Compared saved runs: {base_name} vs. {cand_name}"
                st.rerun()
