"""Demonstration-friendly Streamlit UI for AI-Powered Intelligent Traffic Management."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import get_settings
from src.scenarios import (
    SCENARIO_CUSTOM,
    SCENARIO_NAMES,
    SCENARIO_SURGE,
    build_scenario_observations,
    compare_scenarios,
    observations_to_dataframe,
)
from src.signal_optimizer import allocate_green_times, fixed_time_baseline
from src.traffic_analyst import AnalystResponse, check_ollama_status, explain_traffic
from src.traffic_data import (
    ApproachObservation,
    DEFAULT_DEMAND_WEIGHTS,
    DIRECTIONS,
    TrafficDataValidationError,
    analyze_traffic,
    validate_traffic_data,
)

SAMPLE_DIR = PROJECT_ROOT / "data" / "samples"
SAMPLE_FILES = {
    "Balanced traffic — synthetic": SAMPLE_DIR / "balanced_traffic.csv",
    "Asymmetric traffic — synthetic": SAMPLE_DIR / "asymmetric_traffic.csv",
    "Peak-hour congestion — synthetic": SAMPLE_DIR / "peak_hour_congestion.csv",
    "Low traffic — synthetic": SAMPLE_DIR / "low_traffic.csv",
}
MANUAL_STARTER = pd.DataFrame(
    [
        {"direction": "North", "vehicle_count": 45, "avg_waiting_time_sec": 60, "queue_length": 12},
        {"direction": "South", "vehicle_count": 25, "avg_waiting_time_sec": 30, "queue_length": 6},
        {"direction": "East", "vehicle_count": 80, "avg_waiting_time_sec": 95, "queue_length": 22},
        {"direction": "West", "vehicle_count": 20, "avg_waiting_time_sec": 20, "queue_length": 4},
    ]
)

NAV_PAGES = (
    "Overview",
    "Traffic Lab",
    "What-If",
    "Signal Plan",
    "Traffic Data",
)


def _inject_design_system() -> None:
    """Apply the light-blue glass-card design system and hide the left sidebar."""
    st.markdown(
        """
        <style>
        .stApp {
            background-color: #F4F8FC;
            color: #263746;
        }
        section[data-testid="stSidebar"],
        div[data-testid="stSidebarCollapsedControl"],
        button[data-testid="stBaseButton-headerNoPadding"] {
            display: none !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"] {
            background-color: rgba(255, 255, 255, 0.94);
            border: 1px solid #E1EAF2 !important;
            border-radius: 12px !important;
            box-shadow: 0 2px 10px rgba(38, 55, 70, 0.05);
            transition: transform 0.18s ease, box-shadow 0.18s ease;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:hover {
            transform: translateY(-2px);
            box-shadow: 0 6px 18px rgba(82, 127, 169, 0.12);
        }
        div[data-testid="stMetric"] {
            background-color: #FFFFFF;
            border: 1px solid #E1EAF2;
            border-radius: 10px;
            padding: 12px 14px;
            box-shadow: 0 1px 6px rgba(38, 55, 70, 0.04);
            transition: transform 0.16s ease, border-color 0.16s ease;
        }
        div[data-testid="stMetric"]:hover {
            transform: translateY(-1px);
            border-color: #79A9D8;
        }
        .stButton > button {
            border-radius: 8px;
            border: 1px solid #E1EAF2;
            transition: transform 0.15s ease, background-color 0.15s ease, box-shadow 0.15s ease;
        }
        .stButton > button:hover {
            transform: translateY(-1px);
            box-shadow: 0 3px 10px rgba(82, 127, 169, 0.14);
        }
        .stButton > button[kind="primary"] {
            background-color: #79A9D8;
            border-color: #527FA9;
            color: #FFFFFF;
        }
        .stButton > button[kind="primary"]:hover {
            background-color: #527FA9;
        }
        .stButton > button[kind="secondary"] {
            background-color: #FFFFFF;
            color: #263746;
        }
        .stButton > button[kind="secondary"]:hover {
            background-color: #DCEBFA;
            border-color: #79A9D8;
        }
        h1, h2, h3, h4, p, span, label {
            color: #263746;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


@st.cache_data(ttl=10, show_spinner=False)
def _cached_ollama_status() -> tuple[bool, str]:
    """Cache Ollama availability briefly so interactive demos stay snappy."""
    return check_ollama_status()


def _congestion_level(score: float, threshold: float) -> str:
    """Convert numeric demand score into a human-readable congestion level."""
    if score >= threshold:
        return "High"
    if score >= 0.35:
        return "Moderate"
    return "Low"


def _congestion_badge(score: float, threshold: float) -> str:
    """Return a visual badge for the human-readable congestion level."""
    level = _congestion_level(score, threshold)
    icons = {"High": "🔴", "Moderate": "🟡", "Low": "🟢"}
    return f"{icons[level]} {level}"


def _priority_row(analysis: list[dict[str, object]]) -> dict[str, object]:
    """Return the highest-demand approach with deterministic tie-breaking."""
    return max(
        analysis,
        key=lambda row: (float(row["demand_score"]), str(row["direction"])),
    )


def _source_signature(
    source_label: str,
    is_synthetic: bool,
    raw_data: pd.DataFrame | None,
) -> str:
    """Build a content signature so edits to the same source are detected."""
    payload = {
        "source_label": source_label,
        "is_synthetic": is_synthetic,
        "csv": raw_data.to_csv(index=False) if raw_data is not None else None,
    }
    return json.dumps(payload, sort_keys=True)


def _read_input() -> tuple[pd.DataFrame | None, str, bool]:
    """Render compact top data-source controls and return the raw table and provenance."""
    with st.expander("Data Source & Signal Settings", expanded=False):
        col_src, col_detail = st.columns([1, 2])
        with col_src:
            source = st.radio(
                "Input method",
                ("Sample dataset", "Upload CSV", "Enter manually"),
                key="traffic_input_method_radio_main",
                horizontal=False,
            )
        with col_detail:
            if source == "Sample dataset":
                sample_labels = list(SAMPLE_FILES)
                default_sample = sample_labels.index("Asymmetric traffic — synthetic")
                label = st.selectbox("Choose a sample", sample_labels, index=default_sample)
                return pd.read_csv(SAMPLE_FILES[label]), label, True
            if source == "Upload CSV":
                uploaded = st.file_uploader("Upload one CSV observation", type=("csv",))
                if uploaded is None:
                    return None, "No file selected", False
                try:
                    return pd.read_csv(uploaded), uploaded.name, False
                except (pd.errors.ParserError, UnicodeDecodeError, ValueError) as exc:
                    st.error(f"Could not read this CSV: {exc}")
                    return None, uploaded.name, False

            st.caption("Enter one row per direction.")
            frame = st.data_editor(
                MANUAL_STARTER,
                key="manual_traffic_table",
                num_rows="fixed",
                hide_index=True,
                width="stretch",
                column_config={
                    "direction": st.column_config.SelectboxColumn(
                        "direction", options=list(DIRECTIONS), required=True
                    ),
                    "vehicle_count": st.column_config.NumberColumn(
                        "vehicle_count", min_value=0, step=1, required=True
                    ),
                    "avg_waiting_time_sec": st.column_config.NumberColumn(
                        "avg_waiting_time_sec", min_value=0.0, step=1.0, required=True
                    ),
                    "queue_length": st.column_config.NumberColumn(
                        "queue_length", min_value=0, step=1, required=True
                    ),
                },
            )
            return frame, "Manual entry", False


def _render_navigation() -> str:
    """Render clean button-based navigation and return the active page name."""
    active = st.session_state.get("active_page", "Overview")
    if active not in NAV_PAGES:
        active = "Overview"

    cols = st.columns(len(NAV_PAGES))
    for idx, page_name in enumerate(NAV_PAGES):
        btn_type = "primary" if page_name == active else "secondary"
        with cols[idx]:
            if st.button(
                page_name,
                key=f"nav_btn_{page_name}",
                type=btn_type,
                width="stretch",
            ):
                st.session_state["active_page"] = page_name
                st.rerun()
    return active


def _render_overview_tab(
    observations: list[ApproachObservation],
    analysis: list[dict[str, object]],
    recommended: dict[str, int],
    baseline: dict[str, int],
    source_label: str,
    is_synthetic: bool,
    congestion_threshold: float,
) -> None:
    """Render a clean, card-based Overview without wide tables or dense text."""
    priority = _priority_row(analysis)
    p_dir = str(priority["direction"])
    total_vehicles = sum(item.vehicle_count for item in observations)
    congested = [str(row["direction"]) for row in analysis if row["is_congested"]]
    congested_label = f"{', '.join(congested)} ({len(congested)}/4)" if congested else "None (0/4)"
    source_badge = "Demo Data" if is_synthetic else "User Data"

    m1, m2, m3, m4 = st.columns(4)
    with m1:
        st.metric("Priority Approach", p_dir, delta=f"{recommended[p_dir]}s green")
    with m2:
        st.metric("Total Vehicles", total_vehicles)
    with m3:
        st.metric("Heavy Traffic", congested_label)
    with m4:
        st.metric("Data Source", source_badge)

    st.write("")
    st.markdown("#### Approach Breakdown")
    by_dir = {str(row["direction"]): row for row in analysis}
    cards = st.columns(len(DIRECTIONS))
    for idx, direction in enumerate(DIRECTIONS):
        row = by_dir[direction]
        score = float(row["demand_score"])
        delta = recommended[direction] - baseline[direction]
        with cards[idx]:
            with st.container(border=True):
                st.markdown(f"**{direction}**  \n{_congestion_badge(score, congestion_threshold)}")
                st.metric(
                    "Recommended Green",
                    f"{recommended[direction]}s",
                    delta=f"{delta:+d}s vs {baseline[direction]}s baseline",
                )
                queue_txt = (
                    f" • {row['queue_length']} queued"
                    if row["queue_length"] is not None
                    else ""
                )
                st.caption(
                    f"{row['vehicle_count']} vehicles • {row['avg_waiting_time_sec']:g}s wait{queue_txt}"
                )

    st.write("")
    c_dl, c_info = st.columns([1, 2])
    with c_dl:
        st.download_button(
            "Download Analysis (JSON)",
            data=_build_export(
                source_label,
                is_synthetic,
                observations,
                analysis,
                recommended,
                baseline,
                ai_explanation=st.session_state.get("traffic_explanation"),
            ),
            file_name="traffic_signal_recommendation.json",
            mime="application/json",
            width="stretch",
        )
    with c_info:
        with st.expander("Details & Limitations"):
            st.caption(
                f"Source: `{source_label}` ({'synthetic demo data' if is_synthetic else 'user-provided data'}). "
                "Recommendations are calculated from static observations and do not simulate "
                "vehicles or control real traffic signals."
            )


def _render_ai_analyst_sidebar(
    observations: list[ApproachObservation],
    analysis: list[dict[str, object]],
    recommended: dict[str, int],
    baseline: dict[str, int],
) -> None:
    """Render the persistent right-hand AI Traffic Analyzer for the current data."""
    ollama_ok, _ = _cached_ollama_status()
    scenario_context = st.session_state.get("last_what_if_comparison")

    with st.container(border=True):
        st.markdown("#### AI Traffic Analyzer")
        st.caption(
            f"**Model:** Qwen 2.5 1.5B (Ollama) • "
            f"{'🟢 Connected' if ollama_ok else '🟡 Offline Fallback'}"
        )
        if scenario_context:
            st.caption(
                f"What-If loaded: **{scenario_context['scenario_name']}** "
                f"({scenario_context['current_priority']} → {scenario_context['scenario_priority']})"
            )

        if st.button("Analyze Traffic", type="primary", key="ai_explain_btn", width="stretch"):
            st.session_state["traffic_explanation"] = explain_traffic(
                observations,
                analysis,
                recommended,
                baseline,
                scenario_context=scenario_context,
                settings=get_settings(),
            )

        f1, f2, f3 = st.columns(3)
        focus_prompts = [
            ("Bottlenecks", "Which approaches need attention and why?"),
            ("Timings", "Show the congestion ranking and signal timings."),
            ("What-If", "Compare current traffic with the What-If scenario."),
        ]
        for idx, (short_label, prompt_text) in enumerate(focus_prompts):
            with (f1, f2, f3)[idx]:
                if st.button(short_label, key=f"quick_q_{idx}", width="stretch"):
                    st.session_state["traffic_explanation"] = explain_traffic(
                        observations,
                        analysis,
                        recommended,
                        baseline,
                        question=prompt_text,
                        scenario_context=scenario_context,
                        settings=get_settings(),
                    )

        explanation = st.session_state.get("traffic_explanation")
        if isinstance(explanation, AnalystResponse):
            with st.container(border=True):
                st.markdown(explanation.text)
                st.caption(f"Source: {explanation.source}")
        else:
            st.info("Click **Analyze Traffic** or choose a focus above for concise insights.")


def _render_lab_tab(
    observations: list[ApproachObservation],
    analysis: list[dict[str, object]],
    recommended: dict[str, int],
    baseline: dict[str, int],
    original_df: pd.DataFrame | None,
    source_label: str,
    total_green: int,
    minimum_green: int,
    maximum_green: int,
    weights: dict[str, float],
    congestion_threshold: float,
) -> None:
    """Render the Interactive Traffic Control Lab in a compact 2x2 grid."""
    st.caption("Adjust traffic conditions below and click **Run Traffic Analysis** to update timings.")

    original_by_dir: dict[str, ApproachObservation] = {}
    if original_df is not None:
        try:
            for obs in validate_traffic_data(original_df):
                original_by_dir[obs.direction] = obs
        except TrafficDataValidationError:
            original_by_dir = {}

    ver = int(st.session_state.get("lab_editor_version", 0))
    edited_rows: list[dict[str, object]] = []

    for row_start in (0, 2):
        grid_cols = st.columns(2)
        for offset in (0, 1):
            item = observations[row_start + offset]
            orig_item = original_by_dir.get(item.direction, item)
            vc_max = max(300, int(item.vehicle_count) * 2, int(orig_item.vehicle_count) * 2)
            wt_max = max(
                600.0,
                float(item.avg_waiting_time_sec) * 2.0,
                float(orig_item.avg_waiting_time_sec) * 2.0,
            )
            ql_max = max(
                200,
                int(item.queue_length or 0) * 2,
                int(orig_item.queue_length or 0) * 2,
            )
            with grid_cols[offset]:
                with st.container(border=True):
                    st.markdown(f"**{item.direction} Approach**")
                    vc = st.slider(
                        f"Vehicle count ({item.direction})",
                        min_value=0,
                        max_value=vc_max,
                        value=int(item.vehicle_count),
                        step=1,
                        key=f"lab_vc_{item.direction}_{ver}",
                    )
                    c_wt, c_ql = st.columns(2)
                    with c_wt:
                        wt = st.number_input(
                            f"Avg wait s ({item.direction})",
                            min_value=0.0,
                            max_value=wt_max,
                            value=float(item.avg_waiting_time_sec),
                            step=1.0,
                            key=f"lab_wt_{item.direction}_{ver}",
                        )
                    with c_ql:
                        ql = st.number_input(
                            f"Queue ({item.direction})",
                            min_value=0,
                            max_value=ql_max,
                            value=int(item.queue_length) if item.queue_length is not None else None,
                            step=1,
                            placeholder="Optional",
                            key=f"lab_ql_{item.direction}_{ver}",
                        )

            row: dict[str, object] = {
                "direction": item.direction,
                "vehicle_count": vc,
                "avg_waiting_time_sec": wt,
                "queue_length": ql,
            }
            if item.observation_interval_sec is not None:
                row["observation_interval_sec"] = item.observation_interval_sec
            if item.timestamp is not None:
                row["timestamp"] = item.timestamp
            edited_rows.append(row)

    pending_df = pd.DataFrame(edited_rows)
    if pending_df["queue_length"].isna().all():
        pending_df = pending_df.drop(columns=["queue_length"])

    active_df = st.session_state.get("active_traffic_df")
    has_unapplied_changes = False
    if isinstance(active_df, pd.DataFrame):
        try:
            has_unapplied_changes = validate_traffic_data(active_df) != validate_traffic_data(pending_df)
        except TrafficDataValidationError:
            has_unapplied_changes = True

    if has_unapplied_changes:
        st.warning("Unapplied changes — click **Run Traffic Analysis** to update timings.")

    col_run, col_reset = st.columns([3, 1])
    with col_run:
        run_clicked = st.button("Run Traffic Analysis", type="primary", width="stretch")
    with col_reset:
        reset_clicked = st.button(
            "Reset to Original Dataset",
            disabled=original_df is None,
            width="stretch",
        )

    if run_clicked:
        try:
            validate_traffic_data(pending_df)
            st.session_state["active_traffic_df"] = pending_df.copy()
            st.session_state["lab_editor_version"] = ver + 1
            st.rerun()
        except TrafficDataValidationError as err:
            st.error(f"Validation error: {err}")

    if reset_clicked and original_df is not None:
        st.session_state["active_traffic_df"] = original_df.copy()
        st.session_state["lab_editor_version"] = ver + 1
        st.rerun()

    st.divider()
    sorted_analysis = sorted(analysis, key=lambda r: int(r["demand_rank"]))
    res_cols = st.columns(len(DIRECTIONS))
    for idx, row in enumerate(sorted_analysis):
        d = str(row["direction"])
        level = _congestion_badge(float(row["demand_score"]), congestion_threshold)
        with res_cols[idx]:
            with st.container(border=True):
                st.caption(f"Rank #{row['demand_rank']} • {level}")
                st.metric(
                    label=f"{d} Green",
                    value=f"{recommended[d]}s",
                    delta=f"{recommended[d] - baseline[d]:+d}s vs baseline",
                )

    is_modified = False
    if isinstance(active_df, pd.DataFrame) and isinstance(original_df, pd.DataFrame):
        try:
            is_modified = validate_traffic_data(active_df) != validate_traffic_data(original_df)
        except TrafficDataValidationError:
            is_modified = False

    if is_modified and original_df is not None:
        try:
            orig_obs = validate_traffic_data(original_df)
            orig_analysis = analyze_traffic(
                orig_obs,
                demand_weights=weights,
                congestion_threshold=congestion_threshold,
            )
            orig_scores = {str(r["direction"]): float(r["demand_score"]) for r in orig_analysis}
            orig_rec = allocate_green_times(
                orig_scores,
                total_green_sec=total_green,
                min_green_sec=minimum_green,
                max_green_sec=maximum_green,
            )
            orig_by_dir = {str(r["direction"]): r for r in orig_analysis}
            st.markdown("#### Change vs. Original Dataset")
            delta_rows = []
            for row in sorted_analysis:
                d = str(row["direction"])
                prev = orig_by_dir[d]
                delta_rows.append(
                    {
                        "Approach": d,
                        "Vehicles": f"{prev['vehicle_count']} → {row['vehicle_count']}",
                        "Congestion Level": (
                            f"{_congestion_level(float(prev['demand_score']), congestion_threshold)} → "
                            f"{_congestion_level(float(row['demand_score']), congestion_threshold)}"
                        ),
                        "Green Time": f"{orig_rec[d]}s → {recommended[d]}s",
                        "Shift": f"{recommended[d] - orig_rec[d]:+d}s",
                    }
                )
            st.dataframe(pd.DataFrame(delta_rows), hide_index=True, width="stretch")
        except (TrafficDataValidationError, ValueError):
            pass


def _render_what_if_tab(
    observations: list[ApproachObservation],
    original_df: pd.DataFrame | None,
    source_label: str,
    total_green: int,
    minimum_green: int,
    maximum_green: int,
    weights: dict[str, float],
    congestion_threshold: float,
) -> None:
    """Render the What-If Scenario Analysis workspace without raw demand scores."""
    cur_total_obs = sum(item.vehicle_count for item in observations)
    if cur_total_obs == 0 and original_df is not None:
        st.warning(
            "The active dataset currently has 0 vehicles (for example, after repeated reductions). "
            "Reset to the original dataset to see meaningful scenario comparisons."
        )
        if st.button("Restore Original Dataset", type="primary", key="what_if_restore_zero"):
            st.session_state["active_traffic_df"] = original_df.copy()
            st.session_state["lab_editor_version"] = (
                int(st.session_state.get("lab_editor_version", 0)) + 1
            )
            st.rerun()

    scenario_name = st.selectbox(
        "Choose a scenario",
        SCENARIO_NAMES,
        index=0,
        key="what_if_scenario_select",
    )

    surge_direction = "East"
    custom_multipliers: dict[str, float] | None = None
    if scenario_name == SCENARIO_SURGE:
        surge_direction = st.selectbox(
            "Direction experiencing +50% surge",
            DIRECTIONS,
            index=DIRECTIONS.index("East"),
            key="what_if_surge_direction",
        )
    elif scenario_name == SCENARIO_CUSTOM:
        custom_multipliers = {}
        cols = st.columns(len(DIRECTIONS))
        for idx, direction in enumerate(DIRECTIONS):
            with cols[idx]:
                custom_multipliers[direction] = st.slider(
                    f"{direction} (x)",
                    min_value=0.0,
                    max_value=3.0,
                    value=1.0,
                    step=0.1,
                    key=f"what_if_mult_{direction}",
                )

    try:
        scenario_obs, description, uses_synthetic = build_scenario_observations(
            observations,
            scenario_name,
            surge_direction=surge_direction,
            custom_multipliers=custom_multipliers,
        )
        comparison = compare_scenarios(
            observations,
            scenario_obs,
            demand_weights=weights,
            congestion_threshold=congestion_threshold,
            total_green_sec=total_green,
            min_green_sec=minimum_green,
            max_green_sec=maximum_green,
        )
    except (TrafficDataValidationError, ValueError) as exc:
        st.error(f"Could not evaluate scenario: {exc}")
        return

    st.session_state["last_what_if_comparison"] = {
        "scenario_name": scenario_name,
        "scenario_description": description,
        "uses_synthetic_preset": uses_synthetic,
        "current_priority": comparison["current_priority"],
        "scenario_priority": comparison["scenario_priority"],
        "current_total_vehicles": comparison["current_total_vehicles"],
        "scenario_total_vehicles": comparison["scenario_total_vehicles"],
        "current_congested": comparison["current_congested"],
        "scenario_congested": comparison["scenario_congested"],
        "comparison_rows": comparison["comparison_rows"],
    }

    st.caption(description)
    cur_total = int(comparison["current_total_vehicles"])
    scen_total = int(comparison["scenario_total_vehicles"])
    cur_congested = comparison["current_congested"]
    scen_congested = comparison["scenario_congested"]
    rows = comparison["comparison_rows"]
    biggest_shift = max(rows, key=lambda r: (abs(int(r["Green Shift (s)"])), str(r["Approach"])))

    m1, m2, m3, m4 = st.columns(4)
    with m1:
        st.metric(
            "Priority Approach",
            str(comparison["scenario_priority"]),
            delta=f"was {comparison['current_priority']}",
            delta_color="off",
        )
    with m2:
        st.metric("Total Vehicles", scen_total, delta=scen_total - cur_total)
    with m3:
        st.metric(
            "Heavy Traffic",
            len(scen_congested),
            delta=len(scen_congested) - len(cur_congested),
            delta_color="inverse",
        )
    with m4:
        st.metric(
            f"Top Shift ({biggest_shift['Approach']})",
            f"{biggest_shift['Scenario Green (s)']}s",
            delta=f"{biggest_shift['Green Shift (s)']:+d}s vs current",
        )

    cur_by_dir = {item.direction: item for item in observations}
    scen_by_dir = {item.direction: item for item in scenario_obs}
    display_rows = [
        {
            "Approach": r["Approach"],
            "Vehicles": f"{r['Current Vehicles']} → {r['Scenario Vehicles']}",
            "Avg Wait": f"{cur_by_dir[str(r['Approach'])].avg_waiting_time_sec:g}s → {scen_by_dir[str(r['Approach'])].avg_waiting_time_sec:g}s",
            "Congestion": (
                f"{_congestion_badge(float(r['Current Score']), congestion_threshold)} → "
                f"{_congestion_badge(float(r['Scenario Score']), congestion_threshold)}"
            ),
            "Rank": f"#{r['Current Rank']} → #{r['Scenario Rank']}",
            "Green Time": f"{r['Current Green (s)']}s → {r['Scenario Green (s)']}s",
            "Shift": f"{int(r['Green Shift (s)']):+d}s",
        }
        for r in rows
    ]
    st.dataframe(pd.DataFrame(display_rows), hide_index=True, width="stretch")

    col_apply, col_reset, col_export = st.columns([2, 1, 2])
    with col_apply:
        if st.button("Apply Scenario to Active Dataset", type="primary", width="stretch"):
            st.session_state["active_traffic_df"] = observations_to_dataframe(scenario_obs)
            st.session_state["lab_editor_version"] = (
                int(st.session_state.get("lab_editor_version", 0)) + 1
            )
            st.rerun()
    with col_reset:
        if st.button(
            "Reset Original",
            disabled=original_df is None,
            key="what_if_reset_btn",
            width="stretch",
        ) and original_df is not None:
            st.session_state["active_traffic_df"] = original_df.copy()
            st.session_state["lab_editor_version"] = (
                int(st.session_state.get("lab_editor_version", 0)) + 1
            )
            st.rerun()
    with col_export:
        export_payload = json.dumps(
            {
                "base_source": source_label,
                "scenario_name": scenario_name,
                "scenario_description": description,
                "uses_synthetic_preset": uses_synthetic,
                "current_priority": comparison["current_priority"],
                "scenario_priority": comparison["scenario_priority"],
                "comparison": rows,
            },
            indent=2,
            ensure_ascii=False,
        )
        st.download_button(
            "Download Scenario (JSON)",
            data=export_payload,
            file_name="what_if_scenario_comparison.json",
            mime="application/json",
            width="stretch",
        )


def _render_signal_plan_tab(
    observations: list[ApproachObservation],
    analysis: list[dict[str, object]],
    recommended: dict[str, int],
    baseline: dict[str, int],
    source_label: str,
    is_synthetic: bool,
    total_green: int,
    minimum_green: int,
    maximum_green: int,
    congestion_threshold: float,
) -> None:
    """Render visual green-time cards and plain-English priority summary."""
    st.caption(f"{total_green}s total cycle budget • {minimum_green}–{maximum_green}s per approach")

    by_dir = {str(row["direction"]): row for row in analysis}
    cols = st.columns(len(DIRECTIONS))
    for idx, direction in enumerate(DIRECTIONS):
        row = by_dir[direction]
        level = _congestion_badge(float(row["demand_score"]), congestion_threshold)
        delta = recommended[direction] - baseline[direction]
        with cols[idx]:
            with st.container(border=True):
                st.markdown(f"**{direction}**  \n{level}")
                st.metric(
                    "Recommended Green",
                    f"{recommended[direction]}s",
                    delta=f"{delta:+d}s vs {baseline[direction]}s baseline",
                )

    priority = _priority_row(analysis)
    p_dir = str(priority["direction"])
    st.info(
        f"**{p_dir}** receives the most green time (**{recommended[p_dir]}s** vs "
        f"**{baseline[p_dir]}s** equal-time baseline) because it carries the highest "
        f"traffic load ({priority['vehicle_count']} vehicles, {priority['avg_waiting_time_sec']:g}s avg wait)."
    )

    st.download_button(
        "Download Signal Plan (JSON)",
        data=_build_export(
            source_label,
            is_synthetic,
            observations,
            analysis,
            recommended,
            baseline,
            ai_explanation=st.session_state.get("traffic_explanation"),
        ),
        file_name="traffic_signal_recommendation.json",
        mime="application/json",
    )


def _render_traffic_data_tab(
    observations: list[ApproachObservation],
    analysis: list[dict[str, object]],
    congestion_threshold: float,
) -> None:
    """Render clean validated inputs with human-readable congestion levels."""
    rows = []
    for row in analysis:
        item = {
            "Approach": row["direction"],
            "Vehicles": row["vehicle_count"],
            "Avg Wait (s)": row["avg_waiting_time_sec"],
            "Share (%)": row["vehicle_share_pct"],
            "Congestion Level": _congestion_badge(
                float(row["demand_score"]), congestion_threshold
            ),
        }
        if row.get("queue_length") is not None:
            item["Queue"] = row["queue_length"]
        if row.get("observation_interval_sec") is not None:
            item["Interval (s)"] = row["observation_interval_sec"]
        if row.get("timestamp") is not None:
            item["Timestamp"] = row["timestamp"]
        rows.append(item)

    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.download_button(
        "Download Validated Data (CSV)",
        data=pd.DataFrame([asdict(item) for item in observations]).to_csv(index=False),
        file_name="validated_traffic_observations.csv",
        mime="text/csv",
    )


def _build_export(
    source_label: str,
    is_synthetic: bool,
    observations: list[ApproachObservation],
    analysis: list[dict[str, object]],
    recommended: dict[str, int],
    baseline: dict[str, int],
    *,
    ai_explanation: AnalystResponse | None = None,
) -> str:
    payload = {
        "input_source": source_label,
        "synthetic_demo_data": is_synthetic,
        "observations": [asdict(item) for item in observations],
        "analysis": analysis,
        "equal_time_baseline_green_seconds": baseline,
        "recommended_green_seconds": recommended,
        "interpretation": (
            "A static-data green-time recommendation; not a measured traffic improvement "
            "or a certified real-world signal plan."
        ),
    }
    if ai_explanation is not None:
        payload["ai_explanation"] = {
            "text": ai_explanation.text,
            "source": ai_explanation.source,
            "notice": ai_explanation.notice,
        }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def main() -> None:
    st.set_page_config(
        page_title="AI-Powered Intelligent Traffic Management",
        page_icon="🚦",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    _inject_design_system()
    st.title("AI-Powered Intelligent Traffic Management")
    st.caption("Smart signal recommendations for a four-way intersection")

    raw_data, source_label, is_synthetic = _read_input()
    sig = _source_signature(source_label, is_synthetic, raw_data)
    if st.session_state.get("last_source_signature") != sig:
        st.session_state["last_source_signature"] = sig
        st.session_state["original_traffic_df"] = (
            raw_data.copy() if raw_data is not None else None
        )
        st.session_state["active_traffic_df"] = (
            raw_data.copy() if raw_data is not None else None
        )
        st.session_state["lab_editor_version"] = (
            int(st.session_state.get("lab_editor_version", 0)) + 1
        )

    current_df = st.session_state.get("active_traffic_df")
    with st.expander("Signal & Weight Settings", expanded=False):
        s1, s2, s3 = st.columns(3)
        with s1:
            total_green = st.slider("Effective green-time budget (s)", 40, 160, 100, 4)
            congestion_threshold = st.slider("High-congestion threshold", 0.0, 1.0, 0.65, 0.05)
        with s2:
            minimum_green = st.slider("Minimum per approach (s)", 5, 30, 10)
            maximum_green = st.slider("Maximum per approach (s)", 20, 60, 40)
        with s3:
            vehicle_weight = st.slider(
                "Vehicle-count weight", 0.0, 1.0, DEFAULT_DEMAND_WEIGHTS["vehicle_count"], 0.05
            )
            wait_weight = st.slider(
                "Waiting-time weight", 0.0, 1.0, DEFAULT_DEMAND_WEIGHTS["avg_waiting_time_sec"], 0.05
            )
            queue_weight = st.slider(
                "Queue-length weight", 0.0, 1.0, DEFAULT_DEMAND_WEIGHTS["queue_length"], 0.05
            )

    page = _render_navigation()

    if current_df is None:
        st.info("Choose a sample dataset, upload a CSV, or enter four approach observations.")
        return
    try:
        observations = validate_traffic_data(current_df)
    except TrafficDataValidationError as exc:
        st.error(f"Traffic data needs attention: {exc}")
        return

    weights = {
        "vehicle_count": vehicle_weight,
        "avg_waiting_time_sec": wait_weight,
        "queue_length": queue_weight,
    }
    try:
        analysis = analyze_traffic(
            observations,
            demand_weights=weights,
            congestion_threshold=congestion_threshold,
        )
    except ValueError as exc:
        st.error(f"Analysis settings need attention: {exc}")
        return

    feasible = (
        len(DIRECTIONS) * minimum_green <= total_green
        and total_green <= len(DIRECTIONS) * maximum_green
    )
    if not feasible:
        st.error(
            "The green-time constraints cannot fit the selected cycle budget. "
            "Adjust the budget or minimum/maximum values in the sidebar."
        )
        return

    scores = {str(row["direction"]): float(row["demand_score"]) for row in analysis}
    recommended = allocate_green_times(
        scores,
        total_green_sec=total_green,
        min_green_sec=minimum_green,
        max_green_sec=maximum_green,
    )
    baseline = fixed_time_baseline(
        total_green_sec=total_green,
        min_green_sec=minimum_green,
        max_green_sec=maximum_green,
    )

    signature = json.dumps(
        {
            "observations": [asdict(item) for item in observations],
            "scores": scores,
            "recommended": recommended,
            "baseline": baseline,
            "threshold": congestion_threshold,
        },
        sort_keys=True,
    )
    if st.session_state.get("traffic_analysis_signature") != signature:
        st.session_state["traffic_analysis_signature"] = signature
        st.session_state.pop("traffic_explanation", None)
        st.session_state.pop("traffic_answer", None)
        st.session_state.pop("traffic_chat_history", None)

    main_col, right_col = st.columns([2.1, 1], gap="large")
    with main_col:
        if page == "Overview":
            _render_overview_tab(
                observations,
                analysis,
                recommended,
                baseline,
                source_label,
                is_synthetic,
                congestion_threshold,
            )
        elif page == "Traffic Lab":
            _render_lab_tab(
                observations,
                analysis,
                recommended,
                baseline,
                st.session_state.get("original_traffic_df"),
                source_label,
                total_green,
                minimum_green,
                maximum_green,
                weights,
                congestion_threshold,
            )
        elif page == "What-If":
            _render_what_if_tab(
                observations,
                st.session_state.get("original_traffic_df"),
                source_label,
                total_green,
                minimum_green,
                maximum_green,
                weights,
                congestion_threshold,
            )
        elif page == "Signal Plan":
            _render_signal_plan_tab(
                observations,
                analysis,
                recommended,
                baseline,
                source_label,
                is_synthetic,
                total_green,
                minimum_green,
                maximum_green,
                congestion_threshold,
            )
        else:
            _render_traffic_data_tab(observations, analysis, congestion_threshold)

    with right_col:
        _render_ai_analyst_sidebar(observations, analysis, recommended, baseline)


if __name__ == "__main__":
    main()
