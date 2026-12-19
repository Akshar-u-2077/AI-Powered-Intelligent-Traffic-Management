"""Interactive 2D Traffic Network schematic component for Junction A and Junction B."""

from __future__ import annotations

from typing import Optional

import plotly.graph_objects as go
import streamlit as st

from src.schemas import SignalPhase, SimulationResult, StepTelemetry


def _phase_colors(phase: SignalPhase) -> tuple[str, str, str]:
    """Return (ns_color, ew_color, label) for a SignalPhase."""
    if phase == SignalPhase.NS_GREEN:
        return "#0D9488", "#DC2626", "NS Green"
    if phase == SignalPhase.NS_YELLOW:
        return "#D97706", "#DC2626", "NS Yellow"
    if phase == SignalPhase.EW_GREEN:
        return "#DC2626", "#0D9488", "EW Green"
    return "#DC2626", "#D97706", "EW Yellow"


def _congestion_level(occ: float, threshold: float) -> tuple[str, str]:
    """Return (label, color) for connecting-road occupancy."""
    if occ >= threshold:
        return "CONGESTED (GATING)", "#DC2626"
    if occ >= 0.45:
        return "MODERATE DENSITY", "#D97706"
    return "FREE FLOW", "#0D9488"


def _build_network_figure(
    snapshot: Optional[StepTelemetry],
    congestion_threshold: float,
    dark_mode: bool = False,
) -> go.Figure:
    """Create a 2D schematic of Junction A, 300m arterial, approaches, queues, and signals."""
    fig = go.Figure()
    bg_color = "#0F172A" if dark_mode else "#FFFFFF"
    road_color = "#334155" if dark_mode else "#CBD5E1"
    text_color = "#F8FAFC" if dark_mode else "#0F172A"
    sub_text = "#CBD5E1" if dark_mode else "#334155"

    # Base bidirectional road geometry
    for xs, ys, width in (
        ([-210, 510], [0, 0], 20),
        ([0, 0], [-200, 200], 16),
        ([300, 300], [-200, 200], 16),
    ):
        fig.add_trace(
            go.Scatter(
                x=xs,
                y=ys,
                mode="lines",
                line=dict(color=road_color, width=width),
                hoverinfo="skip",
                showlegend=False,
            )
        )

    occ = snapshot.connecting_road_occupancy if snapshot else 0.0
    cong_label, conn_color = _congestion_level(occ, congestion_threshold)

    # Connecting 300m arterial highlight
    fig.add_trace(
        go.Scatter(
            x=[18, 282],
            y=[0, 0],
            mode="lines",
            line=dict(color=conn_color, width=7),
            name=f"Connecting Road ({occ * 100:.1f}% occ)",
            hoverinfo="name",
        )
    )

    if snapshot is not None:
        ja_ns_col, ja_ew_col, ja_lbl = _phase_colors(snapshot.junction_a.active_phase)
        jb_ns_col, jb_ew_col, jb_lbl = _phase_colors(snapshot.junction_b.active_phase)
        ja_ns_q = snapshot.junction_a.ns_metrics.queue_length
        ja_ew_q = snapshot.junction_a.ew_metrics.queue_length
        jb_ns_q = snapshot.junction_b.ns_metrics.queue_length
        jb_ew_q = snapshot.junction_b.ew_metrics.queue_length
        ja_ns_v = snapshot.junction_a.ns_metrics.vehicle_count
        ja_ew_v = snapshot.junction_a.ew_metrics.vehicle_count
        jb_ns_v = snapshot.junction_b.ns_metrics.vehicle_count
        jb_ew_v = snapshot.junction_b.ew_metrics.vehicle_count
        ja_ns_s = snapshot.junction_a.ns_metrics.avg_speed_mps
        ja_ew_s = snapshot.junction_a.ew_metrics.avg_speed_mps
        jb_ns_s = snapshot.junction_b.ns_metrics.avg_speed_mps
        jb_ew_s = snapshot.junction_b.ew_metrics.avg_speed_mps
    else:
        ja_ns_col = ja_ew_col = jb_ns_col = jb_ew_col = "#64748B"
        ja_lbl = jb_lbl = "Idle"
        ja_ns_q = ja_ew_q = jb_ns_q = jb_ew_q = 0
        ja_ns_v = ja_ew_v = jb_ns_v = jb_ew_v = 0
        ja_ns_s = ja_ew_s = jb_ns_s = jb_ew_s = 0.0

    # Queue-density markers on incoming approaches (sized by actual vehicle counts)
    approach_nodes = [
        (0, 95, ja_ns_q, f"J_A North/South<br>Queue: {ja_ns_q} | Veh: {ja_ns_v} | Speed: {ja_ns_s:.1f} m/s"),
        (-105, 0, ja_ew_q, f"J_A East/West<br>Queue: {ja_ew_q} | Veh: {ja_ew_v} | Speed: {ja_ew_s:.1f} m/s"),
        (300, 95, jb_ns_q, f"J_B North/South<br>Queue: {jb_ns_q} | Veh: {jb_ns_v} | Speed: {jb_ns_s:.1f} m/s"),
        (405, 0, jb_ew_q, f"J_B East/West<br>Queue: {jb_ew_q} | Veh: {jb_ew_v} | Speed: {jb_ew_s:.1f} m/s"),
    ]
    for ax, ay, aq, ahover in approach_nodes:
        marker_col = "#DC2626" if aq >= 10 else ("#D97706" if aq >= 4 else "#2563EB")
        fig.add_trace(
            go.Scatter(
                x=[ax],
                y=[ay],
                mode="markers+text",
                marker=dict(
                    size=min(36, 16 + aq * 1.5),
                    color=marker_col,
                    opacity=0.85,
                    line=dict(color="#FFFFFF", width=1.5),
                ),
                text=[str(aq)],
                textposition="middle center",
                textfont=dict(color="#FFFFFF", size=10),
                hovertext=ahover,
                hoverinfo="text",
                showlegend=False,
            )
        )

    # Junction A & Junction B centers
    fig.add_trace(
        go.Scatter(
            x=[0, 300],
            y=[0, 0],
            mode="markers+text",
            marker=dict(size=30, color=bg_color, line=dict(color=text_color, width=3)),
            text=["J_A", "J_B"],
            textposition="middle center",
            textfont=dict(color=text_color, size=11),
            showlegend=False,
            hoverinfo="skip",
        )
    )

    # Signal phase indicators around J_A and J_B
    signal_markers = [
        (0, 38, ja_ns_col, f"J_A NS Signal: {ja_lbl}"),
        (-38, 0, ja_ew_col, f"J_A EW Signal: {ja_lbl}"),
        (300, 38, jb_ns_col, f"J_B NS Signal: {jb_lbl}"),
        (338, 0, jb_ew_col, f"J_B EW Signal: {jb_lbl}"),
    ]
    for sx, sy, scol, stext in signal_markers:
        fig.add_trace(
            go.Scatter(
                x=[sx],
                y=[sy],
                mode="markers",
                marker=dict(size=14, color=scol, line=dict(color="#FFFFFF", width=2)),
                hovertext=stext,
                hoverinfo="text",
                showlegend=False,
            )
        )

    annotations = [
        dict(
            x=150,
            y=34,
            text=f"300 m Connecting Arterial — {occ * 100:.1f}% ({cong_label})",
            showarrow=False,
            font=dict(color=text_color, size=12),
        ),
        dict(x=0, y=158, text=f"J_A NS: Q={ja_ns_q} | V={ja_ns_v}", showarrow=False, font=dict(color=sub_text, size=11)),
        dict(x=-120, y=-34, text=f"J_A EW: Q={ja_ew_q} | V={ja_ew_v}", showarrow=False, font=dict(color=sub_text, size=11)),
        dict(x=300, y=158, text=f"J_B NS: Q={jb_ns_q} | V={jb_ns_v}", showarrow=False, font=dict(color=sub_text, size=11)),
        dict(x=420, y=-34, text=f"J_B EW: Q={jb_ew_q} | V={jb_ew_v}", showarrow=False, font=dict(color=sub_text, size=11)),
    ]

    fig.update_layout(
        height=350,
        margin=dict(l=16, r=16, t=16, b=16),
        plot_bgcolor=bg_color,
        paper_bgcolor=bg_color,
        xaxis=dict(range=[-230, 530], visible=False),
        yaxis=dict(range=[-210, 210], visible=False, scaleanchor="x", scaleratio=0.6),
        annotations=annotations,
    )
    return fig


def render_network_view(
    active_result: Optional[SimulationResult],
    congestion_threshold: float,
    dark_mode: bool = False,
) -> None:
    """Render interactive 2D schematic of Junction A, 300m connecting road, and Junction B."""
    st.subheader("Interactive Traffic Network (Junction A ↔ Junction B)")

    snapshot: Optional[StepTelemetry] = None
    if active_result is not None and active_result.telemetry:
        records = active_result.telemetry
        max_idx = len(records) - 1
        peak_idx = max(
            range(len(records)),
            key=lambda i: (
                records[i].junction_a.ns_metrics.queue_length
                + records[i].junction_a.ew_metrics.queue_length
                + records[i].junction_b.ns_metrics.queue_length
                + records[i].junction_b.ew_metrics.queue_length
            ),
        )

        if "net_playback_step" not in st.session_state or st.session_state["net_playback_step"] > max_idx:
            st.session_state["net_playback_step"] = max_idx

        c_jump1, c_jump2, c_jump3 = st.columns(3)
        with c_jump1:
            if st.button("Jump to Start (0s)", width="stretch"):
                st.session_state["net_playback_step"] = 0
        with c_jump2:
            if st.button(f"Jump to Peak Queue ({records[peak_idx].step}s)", width="stretch"):
                st.session_state["net_playback_step"] = peak_idx
        with c_jump3:
            if st.button(f"Jump to End ({records[max_idx].step}s)", width="stretch"):
                st.session_state["net_playback_step"] = max_idx

        step_idx = (
            st.slider("Playback Step (s)", 0, max_idx, key="net_playback_step")
            if max_idx > 0
            else 0
        )
        snapshot = records[step_idx]

        gating_text = "GATING ACTIVE" if snapshot.coordination_gating_active else "NORMAL FLOW"
        gating_color = "#D97706" if snapshot.coordination_gating_active else "#0D9488"
        st.markdown(
            f"**Step:** `{snapshot.step}s` &nbsp;|&nbsp; "
            f"**J_A:** `{snapshot.junction_a.active_phase.value}` &nbsp;|&nbsp; "
            f"**J_B:** `{snapshot.junction_b.active_phase.value}` &nbsp;|&nbsp; "
            f"**Active Vehicles:** `{snapshot.total_vehicle_count}` &nbsp;|&nbsp; "
            f"**Speed:** `{snapshot.avg_network_speed_mps:.1f} m/s` &nbsp;|&nbsp; "
            f"<span style='color:{gating_color}; font-weight:600;'>{gating_text}</span>",
            unsafe_allow_html=True,
        )
    else:
        st.caption(
            "2D schematic of Junction A, the 300 m bidirectional arterial, and Junction B. "
            "Run a simulation or load a saved run to inspect step-by-step signal phases, queues, and occupancy."
        )

    fig = _build_network_figure(snapshot, congestion_threshold, dark_mode=dark_mode)
    st.plotly_chart(fig, width="stretch")
