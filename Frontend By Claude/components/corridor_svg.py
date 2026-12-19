"""Inline SVG corridor schematic and time-space diagram generator."""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from src.schemas import SignalPhase, SimulationResult, StepTelemetry

ARTERIAL_DISTANCE_M = 300.0
ARTERIAL_DESIGN_SPEED_MPS = 13.89  # Matches SUMO network.edg.xml speed="13.89"


def _phase_signal_colors(phase: SignalPhase) -> Tuple[str, str, str]:
    """Return (ns_hex, ew_hex, label) using design-token colors."""
    if phase == SignalPhase.NS_GREEN:
        return "#0F766E", "#B91C1C", "NS Green"
    if phase == SignalPhase.NS_YELLOW:
        return "#B45309", "#B91C1C", "NS Yellow"
    if phase == SignalPhase.EW_GREEN:
        return "#B91C1C", "#0F766E", "EW Green"
    return "#B91C1C", "#B45309", "EW Yellow"


def _queue_badge_color(queue_len: int) -> str:
    """Red > 10, Amber 7..10, Grey < 7."""
    if queue_len > 10:
        return "#B91C1C"
    if queue_len >= 7:
        return "#B45309"
    return "#5B6B7F"


def _cell_fill_color(occupancy: float, cell_index: int, threshold: float) -> str:
    """Color 50m arterial cells from actual connecting-road occupancy."""
    if occupancy <= 0.01:
        return "#E8EEF7"
    # Weight downstream cells slightly higher if occupancy approaches threshold
    local_ratio = min(1.0, occupancy * (0.85 + 0.06 * cell_index))
    if local_ratio >= threshold:
        return "#B91C1C"
    if local_ratio >= 0.45:
        return "#B45309"
    return "#0F766E"


def _extract_ew_green_windows(
    telemetry: Sequence[StepTelemetry],
    junction_attr: str,
    t_start: int,
    t_end: int,
) -> List[Tuple[int, int]]:
    """Extract contiguous [start, end] EW-green intervals within [t_start, t_end]."""
    windows: List[Tuple[int, int]] = []
    active_start: Optional[int] = None

    for rec in telemetry:
        if rec.step < t_start or rec.step > t_end:
            continue
        phase = getattr(rec, junction_attr).active_phase
        is_ew_green = phase == SignalPhase.EW_GREEN
        if is_ew_green and active_start is None:
            active_start = rec.step
        elif not is_ew_green and active_start is not None:
            windows.append((active_start, rec.step))
            active_start = None

    if active_start is not None:
        last_step = min(t_end, telemetry[-1].step + 1)
        windows.append((active_start, last_step))

    return windows


def build_corridor_svg(
    result: Optional[SimulationResult],
    step_index: int = 0,
    congestion_threshold: float = 0.75,
) -> str:
    """Generate an accessible inline SVG (viewBox 0 0 760 478) from real telemetry."""
    telemetry = result.telemetry if result is not None else []
    snapshot: Optional[StepTelemetry] = (
        telemetry[min(max(0, step_index), len(telemetry) - 1)] if telemetry else None
    )

    if snapshot is not None:
        ja_ns_col, ja_ew_col, ja_lbl = _phase_signal_colors(snapshot.junction_a.active_phase)
        jb_ns_col, jb_ew_col, jb_lbl = _phase_signal_colors(snapshot.junction_b.active_phase)
        ja_ns_q = snapshot.junction_a.ns_metrics.queue_length
        ja_ew_q = snapshot.junction_a.ew_metrics.queue_length
        jb_ns_q = snapshot.junction_b.ns_metrics.queue_length
        jb_ew_q = snapshot.junction_b.ew_metrics.queue_length
        occ = snapshot.connecting_road_occupancy
        gating = snapshot.coordination_gating_active
        cur_step = snapshot.step
    else:
        ja_ns_col = ja_ew_col = jb_ns_col = jb_ew_col = "#5B6B7F"
        ja_lbl = jb_lbl = "Idle"
        ja_ns_q = ja_ew_q = jb_ns_q = jb_ew_q = 0
        occ = 0.0
        gating = False
        cur_step = 0

    # Computed theoretical arterial travel offset (seconds) from distance & speed
    computed_offset_sec = round(ARTERIAL_DISTANCE_M / ARTERIAL_DESIGN_SPEED_MPS, 1)

    # Top-half 6 arterial cells (each 50m) between x=185 and x=575
    cell_x0 = 185.0
    cell_w = (575.0 - 185.0) / 6.0
    cells_svg = []
    for idx in range(6):
        cx = cell_x0 + idx * cell_w
        fill = _cell_fill_color(occ, idx, congestion_threshold)
        cells_svg.append(
            f'<rect x="{cx:.1f}" y="97" width="{cell_w - 3:.1f}" height="26" '
            f'rx="3" fill="{fill}" fill-opacity="0.82" stroke="#FFFFFF" stroke-width="1"/>'
        )
        cells_svg.append(
            f'<text x="{cx + (cell_w - 3)/2:.1f}" y="114" text-anchor="middle" '
            f'font-size="9" font-weight="600" fill="#14213D">{(idx + 1) * 50}m</text>'
        )

    coord_text = "GATING ACTIVE" if gating else "NORMAL FLOW"
    coord_color = "#B45309" if gating else "#0F766E"

    # Bottom-half Time-Space diagram (0..180s window)
    win_start = max(0, (cur_step // 180) * 180)
    win_end = win_start + 180
    ts_x0, ts_x1 = 90.0, 710.0
    ts_y_0m, ts_y_300m = 435.0, 285.0  # 0m at bottom (J_A), 300m at top (J_B)

    def _tx(t: float) -> float:
        return ts_x0 + ((t - win_start) / 180.0) * (ts_x1 - ts_x0)

    ja_greens = _extract_ew_green_windows(telemetry, "junction_a", win_start, win_end)
    jb_greens = _extract_ew_green_windows(telemetry, "junction_b", win_start, win_end)

    green_bars_svg = []
    for g0, g1 in ja_greens:
        gx = _tx(g0)
        gw = max(2.0, _tx(g1) - gx)
        green_bars_svg.append(
            f'<rect x="{gx:.1f}" y="{ts_y_0m - 6:.1f}" width="{gw:.1f}" height="12" rx="2" fill="#0F766E" fill-opacity="0.85"/>'
        )
    for g0, g1 in jb_greens:
        gx = _tx(g0)
        gw = max(2.0, _tx(g1) - gx)
        green_bars_svg.append(
            f'<rect x="{gx:.1f}" y="{ts_y_300m - 6:.1f}" width="{gw:.1f}" height="12" rx="2" fill="#0F766E" fill-opacity="0.85"/>'
        )

    # Progression offset reference line from first J_A green in window
    offset_line_svg = ""
    if ja_greens:
        t_dep = ja_greens[0][0]
        t_arr = t_dep + computed_offset_sec
        if t_arr <= win_end:
            offset_line_svg = (
                f'<line x1="{_tx(t_dep):.1f}" y1="{ts_y_0m:.1f}" '
                f'x2="{_tx(t_arr):.1f}" y2="{ts_y_300m:.1f}" '
                f'stroke="#2F4F80" stroke-width="2" stroke-dasharray="5,4"/>'
                f'<text x="{(_tx(t_dep)+_tx(t_arr))/2 + 6:.1f}" y="{(ts_y_0m+ts_y_300m)/2:.1f}" '
                f'font-size="10" font-weight="600" fill="#2F4F80">'
                f'Offset {computed_offset_sec}s (300m / {ARTERIAL_DESIGN_SPEED_MPS} m/s)</text>'
            )

    cur_x = _tx(cur_step) if win_start <= cur_step <= win_end else ts_x0
    time_ticks_svg = []
    for tick_offset in range(0, 181, 30):
        t_val = win_start + tick_offset
        tx_pos = _tx(t_val)
        time_ticks_svg.append(
            f'<line x1="{tx_pos:.1f}" y1="{ts_y_300m}" x2="{tx_pos:.1f}" y2="{ts_y_0m}" '
            f'stroke="#E3E8EE" stroke-width="1"/>'
            f'<text x="{tx_pos:.1f}" y="{ts_y_0m + 16:.1f}" text-anchor="middle" '
            f'font-size="10" fill="#5B6B7F">{t_val}s</text>'
        )

    desc_text = (
        f"Corridor schematic at step {cur_step}s: Junction A ({ja_lbl}, NS queue {ja_ns_q}, "
        f"EW queue {ja_ew_q}) connected via 300m arterial ({occ*100:.1f}% occupancy, {coord_text}) "
        f"to Junction B ({jb_lbl}, NS queue {jb_ns_q}, EW queue {jb_ew_q})."
    )

    return f"""
<svg viewBox="0 0 760 478" width="100%" height="auto" role="img"
     aria-labelledby="corridor-title corridor-desc"
     xmlns="http://www.w3.org/2000/svg"
     style="background:#FFFFFF; border:1px solid #E3E8EE; border-radius:12px; font-family:Inter, sans-serif;">
  <title id="corridor-title">Two-Intersection Traffic Corridor &amp; Time-Space Diagram</title>
  <desc id="corridor-desc">{desc_text}</desc>

  <!-- TOP HALF: CORRIDOR OPERATIONS MONITOR -->
  <text x="20" y="24" font-size="12" font-weight="700" fill="#14213D">CORRIDOR OPERATIONS MONITOR (T = {cur_step}s)</text>
  <rect x="495" y="10" width="245" height="22" rx="6" fill="#F4F6F8" stroke="#E3E8EE"/>
  <text x="617" y="25" text-anchor="middle" font-size="10.5" font-weight="600" fill="{coord_color}">
    Occ: {occ*100:.1f}% | {coord_text}
  </text>

  <!-- Roads -->
  <rect x="40" y="95" width="680" height="30" rx="4" fill="#E3E8EE"/>
  <rect x="135" y="34" width="30" height="154" rx="4" fill="#E3E8EE"/>
  <rect x="595" y="34" width="30" height="154" rx="4" fill="#E3E8EE"/>

  <!-- 6 x 50m Arterial Cells -->
  {''.join(cells_svg)}

  <!-- Junction A & Junction B Boxes -->
  <rect x="131" y="91" width="38" height="38" rx="6" fill="#FFFFFF" stroke="#14213D" stroke-width="2"/>
  <text x="150" y="114" text-anchor="middle" font-size="12" font-weight="700" fill="#14213D">J_A</text>
  <text x="150" y="206" text-anchor="middle" font-size="11" font-weight="600" fill="#14213D">Junction A ({ja_lbl})</text>

  <rect x="591" y="91" width="38" height="38" rx="6" fill="#FFFFFF" stroke="#14213D" stroke-width="2"/>
  <text x="610" y="114" text-anchor="middle" font-size="12" font-weight="700" fill="#14213D">J_B</text>
  <text x="610" y="206" text-anchor="middle" font-size="11" font-weight="600" fill="#14213D">Junction B ({jb_lbl})</text>

  <!-- Stop-line Signal Indicators -->
  <circle cx="150" cy="83" r="6" fill="{ja_ns_col}" stroke="#FFFFFF" stroke-width="1.5"/>
  <circle cx="123" cy="110" r="6" fill="{ja_ew_col}" stroke="#FFFFFF" stroke-width="1.5"/>
  <circle cx="610" cy="83" r="6" fill="{jb_ns_col}" stroke="#FFFFFF" stroke-width="1.5"/>
  <circle cx="637" cy="110" r="6" fill="{jb_ew_col}" stroke="#FFFFFF" stroke-width="1.5"/>

  <!-- Queue Badges -->
  <rect x="122" y="42" width="56" height="20" rx="10" fill="{_queue_badge_color(ja_ns_q)}"/>
  <text x="150" y="56" text-anchor="middle" font-size="10" font-weight="600" fill="#FFFFFF">NS Q:{ja_ns_q}</text>

  <rect x="46" y="100" width="56" height="20" rx="10" fill="{_queue_badge_color(ja_ew_q)}"/>
  <text x="74" y="114" text-anchor="middle" font-size="10" font-weight="600" fill="#FFFFFF">EW Q:{ja_ew_q}</text>

  <rect x="582" y="42" width="56" height="20" rx="10" fill="{_queue_badge_color(jb_ns_q)}"/>
  <text x="610" y="56" text-anchor="middle" font-size="10" font-weight="600" fill="#FFFFFF">NS Q:{jb_ns_q}</text>

  <rect x="658" y="100" width="56" height="20" rx="10" fill="{_queue_badge_color(jb_ew_q)}"/>
  <text x="686" y="114" text-anchor="middle" font-size="10" font-weight="600" fill="#FFFFFF">EW Q:{jb_ew_q}</text>

  <!-- DIVIDER -->
  <line x1="20" y1="236" x2="740" y2="236" stroke="#E3E8EE" stroke-width="1.5"/>

  <!-- BOTTOM HALF: TIME-SPACE DIAGRAM -->
  <text x="20" y="258" font-size="12" font-weight="700" fill="#14213D">
    TIME-SPACE DIAGRAM (EW GREEN WINDOWS &amp; PROGRESSION OFFSET)
  </text>

  <!-- Grid & Axes -->
  {''.join(time_ticks_svg)}
  <line x1="{ts_x0}" y1="{ts_y_300m}" x2="{ts_x0}" y2="{ts_y_0m}" stroke="#5B6B7F" stroke-width="1.5"/>
  <line x1="{ts_x0}" y1="{ts_y_0m}" x2="{ts_x1}" y2="{ts_y_0m}" stroke="#5B6B7F" stroke-width="1.5"/>
  <line x1="{ts_x0}" y1="{ts_y_300m}" x2="{ts_x1}" y2="{ts_y_300m}" stroke="#E3E8EE" stroke-width="1.5"/>

  <text x="80" y="{ts_y_0m + 4}" text-anchor="end" font-size="10" font-weight="600" fill="#14213D">0m (J_A)</text>
  <text x="80" y="{ts_y_300m + 4}" text-anchor="end" font-size="10" font-weight="600" fill="#14213D">300m (J_B)</text>

  <!-- Actual Signal Green Windows -->
  {''.join(green_bars_svg)}

  <!-- Computed Coordination Offset Line -->
  {offset_line_svg}

  <!-- Current Step Cursor -->
  <line x1="{cur_x:.1f}" y1="{ts_y_300m - 10:.1f}" x2="{cur_x:.1f}" y2="{ts_y_0m + 6:.1f}"
        stroke="#B91C1C" stroke-width="1.5" stroke-dasharray="3,3"/>
</svg>
"""
