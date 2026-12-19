"""Grounded local Ollama (primary), optional OpenAI, and rule-based fallback analyst."""

from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from typing import Mapping, Sequence

from src.config import AppSettings, get_settings
from src.traffic_data import ApproachObservation

LOGGER = logging.getLogger(__name__)

DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"
DEFAULT_OLLAMA_MODEL = "qwen2.5:1.5b"


@dataclass(frozen=True)
class AnalystResponse:
    """Explanation text and provenance shown in the application."""

    text: str
    source: str
    notice: str | None = None


def resolve_ollama_config(
    base_url: str | None = None,
    model: str | None = None,
) -> tuple[str, str]:
    """Return normalized Ollama endpoint URL and model name without modifying env."""
    url = (base_url or os.getenv("OLLAMA_BASE_URL") or DEFAULT_OLLAMA_BASE_URL).strip().rstrip("/")
    chosen_model = (model or os.getenv("OLLAMA_MODEL") or DEFAULT_OLLAMA_MODEL).strip()
    return url, chosen_model


def check_ollama_status(
    *,
    base_url: str | None = None,
    model: str | None = None,
    timeout_sec: float = 1.5,
) -> tuple[bool, str]:
    """Check whether the local Ollama HTTP API is reachable and has the model installed."""
    url, chosen_model = resolve_ollama_config(base_url, model)
    req = urllib.request.Request(f"{url}/api/tags", method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return False, f"Ollama unavailable at {url} ({exc.__class__.__name__}). Using rule-based fallback."

    models = payload.get("models") if isinstance(payload, dict) else None
    installed_names: list[str] = []
    if isinstance(models, list):
        for entry in models:
            if isinstance(entry, dict) and entry.get("name"):
                installed_names.append(str(entry["name"]))
    if any(
        name == chosen_model or name.startswith(f"{chosen_model}:")
        for name in installed_names
    ):
        return True, f"Connected to Ollama — {chosen_model} ready ({url})"
    return (
        False,
        f"Ollama is running at {url}, but model '{chosen_model}' is not installed. "
        "Using rule-based fallback.",
    )


def build_grounded_context(
    observations: Sequence[ApproachObservation],
    analysis: Sequence[Mapping[str, object]],
    recommended: Mapping[str, int],
    baseline: Mapping[str, int],
    *,
    scenario_context: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Build the structured, Python-calculated context sent to the LLM."""
    ranked = sorted(
        analysis,
        key=lambda row: (int(row["demand_rank"]), str(row["direction"])),
    )
    context: dict[str, object] = {
        "observations": [asdict(item) for item in observations],
        "demand_scores": {str(row["direction"]): float(row["demand_score"]) for row in ranked},
        "congestion_rankings": [
            {
                "rank": int(row["demand_rank"]),
                "direction": str(row["direction"]),
                "demand_score": float(row["demand_score"]),
                "vehicle_share_pct": float(row["vehicle_share_pct"]),
                "is_congested": bool(row["is_congested"]),
                "congestion_reason": str(row["congestion_reason"]),
            }
            for row in ranked
        ],
        "optimized_green_seconds": dict(recommended),
        "fixed_time_baseline_green_seconds": dict(baseline),
        "important_limit": (
            "The input is a static observation. Allocations are Python-calculated "
            "recommendations, not measured reductions in waiting time."
        ),
    }
    if scenario_context:
        context["scenario_comparison"] = dict(scenario_context)
    return context


def _build_chat_messages(
    context: Mapping[str, object],
    clean_question: str,
    recent_history: Sequence[Mapping[str, str]],
) -> list[dict[str, str]]:
    """Construct grounded, compact messages for fast, concise analysis."""
    system_content = (
        "You are a concise traffic analyzer. "
        "All numbers are already calculated in DATA_JSON. "
        "Explain ONLY values in DATA_JSON; never invent numbers or claim real-world delay reductions. "
        "Reply in 3-4 short bullet points (max 15 words per bullet), plain English, no intro or outro.\n\n"
        f"DATA_JSON:{json.dumps(context, ensure_ascii=False, separators=(',', ':'))}"
    )
    user_content = (
        clean_question
        if clean_question
        else "Give 3-4 short bullet points: priority approach, busiest count, longest wait, and green-time shift."
    )
    messages: list[dict[str, str]] = [{"role": "system", "content": system_content}]
    messages.extend({"role": m["role"], "content": m["content"]} for m in recent_history)
    messages.append({"role": "user", "content": user_content})
    return messages


def _call_ollama_chat(
    messages: Sequence[Mapping[str, str]],
    *,
    base_url: str,
    model: str,
    timeout_sec: float = 10.0,
) -> str:
    """Call Ollama's local HTTP /api/chat endpoint with bounded output tokens for speed."""
    body = json.dumps(
        {
            "model": model,
            "messages": list(messages),
            "stream": False,
            "options": {"temperature": 0.1, "num_predict": 140},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/api/chat",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    message = payload.get("message") if isinstance(payload, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str) and content.strip():
        return content.strip()
    raise ValueError("Ollama returned an empty response.")


def explain_traffic(
    observations: Sequence[ApproachObservation],
    analysis: Sequence[Mapping[str, object]],
    recommended: Mapping[str, int],
    baseline: Mapping[str, int],
    *,
    question: str | None = None,
    history: Sequence[Mapping[str, str]] | None = None,
    scenario_context: Mapping[str, object] | None = None,
    settings: AppSettings | None = None,
    ollama_base_url: str | None = None,
    ollama_model: str | None = None,
    ollama_timeout_sec: float = 10.0,
) -> AnalystResponse:
    """Explain validated observations and calculated plans.

    Provider order: local Ollama (primary, default ``qwen2.5:1.5b``) ->
    optional OpenAI (only if configured) -> labeled local rule-based fallback.
    """
    context = build_grounded_context(
        observations,
        analysis,
        recommended,
        baseline,
        scenario_context=scenario_context,
    )
    clean_question = question.strip() if question else ""
    recent_history = [
        {"role": str(msg["role"]), "content": str(msg["content"])}
        for msg in (history or ())
        if msg.get("role") in ("user", "assistant") and str(msg.get("content", "")).strip()
    ][-10:]
    messages = _build_chat_messages(context, clean_question, recent_history)

    # 1. Primary provider: Local Ollama
    url, chosen_model = resolve_ollama_config(ollama_base_url, ollama_model)
    try:
        answer = _call_ollama_chat(
            messages,
            base_url=url,
            model=chosen_model,
            timeout_sec=ollama_timeout_sec,
        )
        return AnalystResponse(
            text=answer,
            source=f"Local Ollama ({chosen_model})",
            notice="Locally generated by Qwen via Ollama using Python-calculated results.",
        )
    except Exception as exc:
        LOGGER.info("Local Ollama request unavailable (%s); trying fallback.", exc.__class__.__name__)

    # 2. Optional secondary provider: OpenAI (never required)
    runtime_settings = settings or get_settings()
    if runtime_settings.is_openai_configured:
        try:
            from openai import OpenAI

            client = OpenAI(api_key=runtime_settings.openai_api_key)
            completion = client.chat.completions.create(
                model=runtime_settings.openai_model,
                temperature=0.2,
                messages=messages,
            )
            answer = completion.choices[0].message.content
            if answer and answer.strip():
                return AnalystResponse(
                    text=answer.strip(),
                    source=f"OpenAI ({runtime_settings.openai_model})",
                    notice="Local Ollama was unavailable; generated via OpenAI.",
                )
            raise ValueError("OpenAI returned an empty explanation.")
        except Exception:
            LOGGER.exception("OpenAI traffic explanation request failed; using local fallback.")

    # 3. Always-available deterministic fallback
    return AnalystResponse(
        text=_local_answer(
            observations,
            analysis,
            recommended,
            baseline,
            clean_question,
            history=recent_history,
            scenario_context=scenario_context,
        ),
        source="Local rule-based fallback",
        notice=(
            f"Local Ollama ({chosen_model}) is unavailable at {url}; "
            "using the deterministic rule-based fallback."
        ),
    )


def _find_mentioned_directions(text: str, directions: Sequence[str]) -> list[str]:
    lowered = text.casefold()
    found: list[str] = []
    for direction in directions:
        if re.search(rf"\b{direction.casefold()}\b", lowered):
            found.append(direction)
    return found


def _last_history_direction(
    history: Sequence[Mapping[str, str]], directions: Sequence[str]
) -> str | None:
    for msg in reversed(history):
        found = _find_mentioned_directions(str(msg.get("content", "")), directions)
        if found:
            return found[0]
    return None


def _format_scenario_comparison(scenario_context: Mapping[str, object]) -> str:
    name = str(scenario_context.get("scenario_name", "What-If scenario"))
    cur_p = scenario_context.get("current_priority")
    scen_p = scenario_context.get("scenario_priority")
    cur_tot = scenario_context.get("current_total_vehicles")
    scen_tot = scenario_context.get("scenario_total_vehicles")
    rows = scenario_context.get("comparison_rows") or []
    parts = [
        f"Comparing current data with **{name}**: total vehicles change from "
        f"{cur_tot} to {scen_tot}, and priority approach changes from {cur_p} to {scen_p}."
    ]
    if isinstance(rows, Sequence) and rows:
        shifts = [
            f"{r['Approach']} ({r['Current Vehicles']}→{r['Scenario Vehicles']} vehicles, "
            f"green {r['Current Green (s)']}s→{r['Scenario Green (s)']}s, "
            f"rank #{r['Current Rank']}→#{r['Scenario Rank']})"
            for r in rows
            if isinstance(r, Mapping)
        ]
        if shifts:
            parts.append("Per-approach shifts: " + "; ".join(shifts) + ".")
    parts.append("These are calculated static-data comparisons, not measured real-world improvements.")
    return " ".join(parts)


def _local_answer(
    observations: Sequence[ApproachObservation],
    analysis: Sequence[Mapping[str, object]],
    recommended: Mapping[str, int],
    baseline: Mapping[str, int],
    question: str,
    *,
    history: Sequence[Mapping[str, str]] = (),
    scenario_context: Mapping[str, object] | None = None,
) -> str:
    directions = [item.direction for item in observations]
    busiest = max(observations, key=lambda item: (item.vehicle_count, item.direction))
    most_waited = max(
        observations,
        key=lambda item: (item.avg_waiting_time_sec, item.direction),
    )
    ranked = sorted(
        analysis,
        key=lambda row: (-float(row["demand_score"]), str(row["direction"])),
    )
    priority = str(ranked[0]["direction"])

    if question:
        lowered = question.casefold()
        mentioned_list = _find_mentioned_directions(lowered, directions)
        mentioned_direction = mentioned_list[0] if mentioned_list else None
        if not mentioned_direction and history and re.search(
            r"\b(it|its|that|there|same approach|that approach|this direction)\b", lowered
        ):
            mentioned_direction = _last_history_direction(history, directions)

        # Scenario comparison questions
        if any(word in lowered for word in ("scenario", "what-if", "what if", "compare", "original")):
            if scenario_context:
                return _format_scenario_comparison(scenario_context)
            return (
                "No What-If scenario comparison is currently loaded. Open the **What-If Scenarios** "
                "tab and select a scenario to compare it against the active dataset."
            )

        # Recommendations / approaches needing attention
        if any(word in lowered for word in ("recommend", "attention", "priorit", "should", "focus")):
            congested_rows = [row for row in ranked if row["is_congested"]]
            if congested_rows:
                items = [
                    f"{r['direction']} (rank #{r['demand_rank']}, score {r['demand_score']}, "
                    f"{recommended[str(r['direction'])]}s green vs {baseline[str(r['direction'])]}s baseline)"
                    for r in congested_rows
                ]
                return (
                    "Approaches flagged for attention (above the congestion threshold): "
                    + "; ".join(items)
                    + ". This is a static-data recommendation, not a measured traffic improvement."
                )
            top = ranked[0]
            return (
                f"No approach crossed the congestion threshold. Highest relative demand is "
                f"{top['direction']} (rank #1, score {top['demand_score']}, "
                f"{recommended[str(top['direction'])]}s green vs {baseline[str(top['direction'])]}s baseline). "
                "This is a static-data recommendation, not a measured traffic improvement."
            )

        # Ranking / summary table questions
        if any(word in lowered for word in ("rank", "order", "list", "all approach", "overview")):
            ranking_text = "; ".join(
                f"#{r['demand_rank']} {r['direction']} (score {r['demand_score']}, "
                f"{r['vehicle_count']} vehicles, {recommended[str(r['direction'])]}s green)"
                for r in ranked
            )
            return (
                f"Current congestion ranking: {ranking_text}. "
                "Allocations are calculated from the static inputs, not measured delay reductions."
            )

        if mentioned_direction and any(
            word in lowered
            for word in (
                "why",
                "green",
                "allocation",
                "signal",
                "congest",
                "queue",
                "wait",
                "vehicle",
                "count",
                "score",
                "rank",
            )
        ):
            item = next(
                observation
                for observation in observations
                if observation.direction == mentioned_direction
            )
            row = next(
                result for result in analysis if result["direction"] == mentioned_direction
            )
            return (
                f"{mentioned_direction} has demand score {row['demand_score']}, based on "
                f"{item.vehicle_count} observed vehicles and {item.avg_waiting_time_sec:g}s "
                f"average wait"
                + (
                    f" with {item.queue_length} queued vehicles."
                    if item.queue_length is not None
                    else "; queue length was not supplied."
                )
                + f" The calculated allocation is {recommended[mentioned_direction]}s, "
                f"versus {baseline[mentioned_direction]}s in the equal-time baseline. "
                "This is not a measured traffic improvement."
            )
        if any(word in lowered for word in ("busy", "most vehicle", "highest count", "traffic count")):
            return (
                f"{busiest.direction} had the highest observed vehicle count "
                f"({busiest.vehicle_count}). This is an observation, not a forecast."
            )
        if any(word in lowered for word in ("wait", "waiting")):
            return (
                f"{most_waited.direction} had the highest observed average wait "
                f"({most_waited.avg_waiting_time_sec:g} seconds)."
            )
        if any(word in lowered for word in ("green", "allocation", "signal", "time")):
            return (
                f"The equal-time baseline assigns {baseline[priority]} seconds to {priority}; "
                f"the demand-weighted recommendation assigns {recommended[priority]} seconds. "
                "These are calculated allocations, not measured travel-time improvements."
            )
        return (
            "The current data contains vehicle counts and average waiting times"
            + (
                ", plus queue lengths."
                if all(item.queue_length is not None for item in observations)
                else "; queue length was not supplied."
            )
            + " Ask about the busiest direction, observed waiting time, congestion ranking, "
            "green-time allocation, recommendations, or What-If scenario comparisons."
        )

    congested = [
        f"{row['direction']} ({row['congestion_reason']})"
        for row in analysis
        if row["is_congested"]
    ]
    bullets = [
        f"- **Priority Approach:** {priority} (highest combined demand score: {ranked[0]['demand_score']}).",
        f"- **Highest Volume:** {busiest.direction} with {busiest.vehicle_count} observed vehicles.",
        f"- **Longest Wait:** {most_waited.direction} averaging {most_waited.avg_waiting_time_sec:g}s.",
        f"- **Signal Timing:** {priority} receives {recommended[priority]}s green vs. {baseline[priority]}s in the equal-time baseline.",
    ]
    if congested:
        bullets.append("- **Congestion Indicators:** " + "; ".join(congested) + ".")
    bullets.append("- **Note:** Static-data recommendation, not a measured real-world improvement.")
    return "\n".join(bullets)
