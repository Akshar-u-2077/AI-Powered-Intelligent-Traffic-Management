"""OpenAI-powered traffic simulation analyst with deterministic rule-based fallback."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from src.config import AppSettings, get_settings
from src.schemas import (
    AIExplanationResponse,
    RunSummaryMetrics,
    StrategyComparison,
)

_SYSTEM_PROMPT = (
    "You are a senior Traffic Systems & Sustainability Analyst for the "
    "'AI Smart Traffic Simulation & Optimization' platform (Junction A & Junction B "
    "connected by a 300m arterial road).\n"
    "STRICT GROUNDING RULES:\n"
    "1. Every single numerical statistic you mention MUST come directly from the JSON telemetry/KPI payload provided.\n"
    "2. NEVER invent, estimate, or extrapolate traffic numbers that are not in the payload.\n"
    "3. If the user asks for information not present in the measured data, explicitly state that it is unavailable in the current telemetry.\n"
    "4. Return valid JSON matching this exact schema:\n"
    '{"summary": "<concise paragraph>", '
    '"congestion_root_causes": ["<cause 1>", ...], '
    '"recommendations": ["<actionable recommendation 1>", ...]}'
)


class AITrafficExplainer:
    """Generates grounded natural-language insights from measured simulation metrics."""

    def __init__(
        self,
        settings: Optional[AppSettings] = None,
        client: Optional[Any] = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._client = client

    def _get_openai_client(self) -> Optional[Any]:
        """Lazily initialize the official OpenAI SDK client when configured."""
        if self._client is not None:
            return self._client
        if not self.settings.is_openai_configured:
            return None
        try:
            from openai import OpenAI  # type: ignore[import-not-found]
        except ImportError:
            return None
        self._client = OpenAI(api_key=self.settings.openai_api_key)
        return self._client

    def _call_openai(self, user_prompt: str) -> Optional[AIExplanationResponse]:
        """Invoke OpenAI Chat Completions API and parse structured JSON response."""
        client = self._get_openai_client()
        if client is None:
            return None

        try:
            completion = client.chat.completions.create(
                model=self.settings.openai_model,
                temperature=0.2,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
            )
            content = completion.choices[0].message.content or ""
            payload = json.loads(content)
            return AIExplanationResponse(
                summary=str(payload.get("summary", "")).strip()
                or "Simulation analysis completed.",
                congestion_root_causes=[
                    str(x) for x in payload.get("congestion_root_causes", [])
                ],
                recommendations=[
                    str(x) for x in payload.get("recommendations", [])
                ],
                model_used=self.settings.openai_model,
                is_fallback=False,
            )
        except Exception:
            return None

    @staticmethod
    def _fallback_run_summary(metrics: RunSummaryMetrics) -> AIExplanationResponse:
        """Deterministic rule-based summary strictly citing measured KPIs."""
        causes: List[str] = []
        recommendations: List[str] = []

        if metrics.avg_waiting_time_sec >= 30.0:
            causes.append(
                f"High average waiting time ({metrics.avg_waiting_time_sec:.2f}s; "
                f"peak {metrics.max_waiting_time_sec:.2f}s) indicates queues accumulated faster than green clearance."
            )
        if metrics.peak_queue_length >= 15:
            causes.append(
                f"Peak combined queue reached {metrics.peak_queue_length} vehicles "
                f"(average {metrics.avg_queue_length:.2f} vehicles)."
            )
        if metrics.total_vehicles_spawned > metrics.total_vehicles_completed:
            remaining = metrics.total_vehicles_spawned - metrics.total_vehicles_completed
            causes.append(
                f"{remaining} of {metrics.total_vehicles_spawned} spawned vehicles had not exited "
                "before simulation end."
            )
        if not causes:
            causes.append(
                f"Measured queues stayed moderate (avg {metrics.avg_queue_length:.2f}, "
                f"peak {metrics.peak_queue_length}) with avg wait {metrics.avg_waiting_time_sec:.2f}s."
            )

        if metrics.strategy.value == "fixed_time":
            recommendations.append(
                "Evaluate Adaptive Control to dynamically reallocate green time toward higher-queue approaches."
            )
        else:
            if metrics.coordination_events_count > 0:
                recommendations.append(
                    f"Inter-junction coordination triggered {metrics.coordination_events_count} gating event(s); "
                    "tune downstream_congestion_threshold if upstream cross-street queues grow."
                )
            else:
                recommendations.append(
                    "No upstream gating events triggered; connecting road remained below congestion threshold."
                )

        summary = (
            f"Run Summary ({metrics.strategy.value}): {metrics.total_vehicles_completed}/"
            f"{metrics.total_vehicles_spawned} vehicles completed trips with an average waiting time "
            f"of {metrics.avg_waiting_time_sec:.2f}s (max {metrics.max_waiting_time_sec:.2f}s), "
            f"average queue length of {metrics.avg_queue_length:.2f} vehicles (peak {metrics.peak_queue_length}), "
            f"and average travel time of {metrics.avg_travel_time_sec:.2f}s."
        )
        return AIExplanationResponse(
            summary=summary,
            congestion_root_causes=causes,
            recommendations=recommendations,
            model_used="rule-based-fallback",
            is_fallback=True,
        )

    @staticmethod
    def _fallback_comparison(
        comparison: StrategyComparison,
    ) -> AIExplanationResponse:
        """Deterministic comparative explanation grounded in baseline vs candidate KPIs."""
        b = comparison.baseline_metrics
        c = comparison.candidate_metrics

        summary = (
            f"Comparison ({b.strategy.value} vs. {c.strategy.value}): "
            f"Average waiting time changed from {b.avg_waiting_time_sec:.2f}s to {c.avg_waiting_time_sec:.2f}s "
            f"({comparison.waiting_time_reduction_pct:+.2f}% reduction), average queue length changed from "
            f"{b.avg_queue_length:.2f} to {c.avg_queue_length:.2f} vehicles "
            f"({comparison.queue_length_reduction_pct:+.2f}% reduction), throughput changed from "
            f"{b.total_vehicles_completed} to {c.total_vehicles_completed} vehicles "
            f"({comparison.throughput_change_pct:+.2f}%), and average travel time changed from "
            f"{b.avg_travel_time_sec:.2f}s to {c.avg_travel_time_sec:.2f}s "
            f"({comparison.travel_time_reduction_pct:+.2f}% reduction)."
        )

        causes = [
            f"Baseline {b.strategy.value} operated fixed intervals, reaching peak queue {b.peak_queue_length} "
            f"and max wait {b.max_waiting_time_sec:.2f}s.",
            f"Candidate {c.strategy.value} recorded {c.coordination_events_count} coordination event(s) "
            f"and peak queue {c.peak_queue_length}.",
        ]
        recommendations = [
            "Keep Adaptive + Coordination enabled for asymmetric or corridor-surge scenarios.",
            "Test multiple random seeds and inspect per-step queue curves to verify stability across demand bursts.",
        ]
        return AIExplanationResponse(
            summary=summary,
            congestion_root_causes=causes,
            recommendations=recommendations,
            model_used="rule-based-fallback",
            is_fallback=True,
        )

    def summarize_run(self, metrics: RunSummaryMetrics) -> AIExplanationResponse:
        """Summarize performance and congestion patterns for a single simulation run."""
        prompt = (
            "Summarize this single SUMO traffic simulation run using ONLY the measured JSON metrics below. "
            "Explain congestion patterns and give 2-3 practical signal tuning recommendations.\n\n"
            f"METRICS_JSON:\n{metrics.model_dump_json(indent=2)}"
        )
        ai_resp = self._call_openai(prompt)
        return ai_resp if ai_resp is not None else self._fallback_run_summary(metrics)

    def explain_comparison(
        self,
        comparison: StrategyComparison,
    ) -> AIExplanationResponse:
        """Explain Fixed-Time vs. Adaptive performance differences and recommendations."""
        prompt = (
            "Compare the baseline and candidate traffic signal strategies using ONLY the measured JSON payload below. "
            "Highlight exact waiting time, queue length, throughput, and travel time differences, explain why they occurred, "
            "and provide concrete recommendations.\n\n"
            f"COMPARISON_JSON:\n{comparison.model_dump_json(indent=2)}"
        )
        ai_resp = self._call_openai(prompt)
        return ai_resp if ai_resp is not None else self._fallback_comparison(comparison)

    def answer_question(
        self,
        question: str,
        comparison: Optional[StrategyComparison] = None,
        run_metrics: Optional[RunSummaryMetrics] = None,
    ) -> AIExplanationResponse:
        """Answer a natural-language question strictly grounded in simulation data."""
        clean_q = question.strip()
        if not clean_q:
            raise ValueError("Question must not be empty.")

        if comparison is None and run_metrics is None:
            return AIExplanationResponse(
                summary=(
                    "No simulation metrics are available yet to answer your question. "
                    "Please run a simulation first so the analysis can be grounded in measured telemetry."
                ),
                congestion_root_causes=[],
                recommendations=["Run Fixed-Time or Adaptive simulation first."],
                model_used="rule-based-fallback",
                is_fallback=True,
            )

        context_payload: Dict[str, Any] = {}
        if comparison is not None:
            context_payload["comparison"] = comparison.model_dump()
        if run_metrics is not None:
            context_payload["run_metrics"] = run_metrics.model_dump()

        prompt = (
            f"USER_QUESTION: {clean_q}\n\n"
            "Answer the question using ONLY the measured data in TELEMETRY_CONTEXT_JSON. "
            "If the requested detail is not present in this JSON, state clearly that it is not available.\n\n"
            f"TELEMETRY_CONTEXT_JSON:\n{json.dumps(context_payload, indent=2)}"
        )
        ai_resp = self._call_openai(prompt)
        if ai_resp is not None:
            return ai_resp

        # Grounded fallback Q&A
        if comparison is not None:
            base = self._fallback_comparison(comparison)
            return AIExplanationResponse(
                summary=f"Grounded Fallback Answer to '{clean_q}': {base.summary}",
                congestion_root_causes=base.congestion_root_causes,
                recommendations=base.recommendations,
                model_used="rule-based-fallback",
                is_fallback=True,
            )
        assert run_metrics is not None
        base_run = self._fallback_run_summary(run_metrics)
        return AIExplanationResponse(
            summary=f"Grounded Fallback Answer to '{clean_q}': {base_run.summary}",
            congestion_root_causes=base_run.congestion_root_causes,
            recommendations=base_run.recommendations,
            model_used="rule-based-fallback",
            is_fallback=True,
        )
