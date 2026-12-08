"""Templated/heuristic analysis of benchmark metrics for the report.

Two generators keep the pipeline fully automated:

- :func:`build_measure_section` explains, per benchmark, *what was
  tested*, *how it was measured* and *how to interpret the numbers*,
  derived from the artifact title and metric names.
- :func:`build_suggestions` compares ADK against the other engines on
  every directional metric and emits actionable suggestions.  ADK is the
  only modifiable engine (custom-developed), so implementation-level
  suggestions target ADK exclusively; Claude Code and Open Code are
  explicitly marked non-modifiable and their numbers only inform
  orchestration/config choices.
"""

from __future__ import annotations

from typing import Any

from .loader import ENGINE_ORDER, NON_MODIFIABLE_ENGINES, engine_display

#: Relative gap over the best engine that triggers a suggestion.
GAP_THRESHOLD = 0.10

# Metric-name fragments decide both the direction and the suggestion
# family.  Order matters: neutral counts first, then lower-is-better,
# then higher-is-better (e.g. "error_rate" -> lower, "success_rate" ->
# higher).
_NEUTRAL_HINTS = ("requests", "questions", "tasks", "scenarios", "steps_required",
                  "steps_completed", "passed", "correct", "recovered", "count")
_LOWER_HINTS = ("latency", "ttft", "duration", "time", "cost", "token",
                "error", "fail", "intervention")
_HIGHER_HINTS = ("accuracy", "score", "success", "completion", "pass",
                 "rate", "solved", "correct", "recovered")

#: Short human descriptions for known metrics (fallback: derived from name).
METRIC_DESCRIPTIONS = {
    "requests": "number of requests issued",
    "mean_latency_ms": "mean end-to-end request latency (ms)",
    "median_latency_ms": "median request latency (ms)",
    "p95_latency_ms": "95th-percentile request latency (ms)",
    "min_latency_ms": "fastest request latency (ms)",
    "max_latency_ms": "slowest request latency (ms)",
    "mean_ttft_ms": "mean time-to-first-token (ms)",
    "total_duration_s": "total wall-clock benchmark duration (s)",
    "duration_seconds": "wall-clock duration of the benchmark run (s)",
    "total_cost_usd": "total reported cost (USD)",
    "cost_per_task_usd": "average reported cost per task (USD)",
    "questions": "number of reasoning questions asked",
    "correct": "number of correct answers",
    "accuracy": "share of correct answers (0..1)",
    "tasks": "number of graded tasks",
    "passed": "number of tasks passed",
    "score": "share of tasks passed (0..1)",
    "steps_required": "total steps the multi-step tasks required",
    "steps_completed": "steps the engine completed unaided",
    "step_completion_ratio": "share of required steps completed (0..1)",
    "interventions": "human interventions needed (0 is fully autonomous)",
    "autonomous_tasks": "tasks completed with zero intervention",
    "autonomy_score": "share of tasks completed autonomously (0..1)",
    "scenarios": "number of injected-failure scenarios",
    "injected_failures": "total failures injected into the endpoint",
    "recovered": "scenarios the engine recovered from",
    "recovery_rate": "share of scenarios recovered (0..1)",
    "mean_attempts_to_recover": "mean attempts needed to recover",
}

#: Suggestion templates per metric family, applied to ADK only.
_ADK_TEMPLATES: dict[str, list[str]] = {
    "latency": [
        "Enable response streaming in the ADK agent loop and surface the "
        "first token as soon as it is decoded, so perceived latency drops "
        "even when total generation time is unchanged.",
        "Cache the engine-identity probe per endpoint in the ADK client "
        "layer (verify once, reuse the session) to remove repeated probe "
        "round-trips from every measured request.",
        "Add connection pooling / keep-alive and warm-up calls to the ADK "
        "endpoint so per-request TLS and cold-start overhead is amortized.",
    ],
    "cost": [
        "Turn on prompt caching for the stable system prompt and tool "
        "definitions in the ADK agent, and trim retrieved context to the "
        "minimum needed per task.",
        "Route trivial subtasks to a cheaper model tier inside the ADK "
        "orchestration and reserve the large model for steps that failed "
        "at the cheap tier.",
        "Cap tool-result size (truncate/summarize long outputs before they "
        "re-enter the ADK context window) to keep token growth bounded.",
    ],
    "quality": [
        "Harden the ADK system prompt for this benchmark's task type: add "
        "explicit output-format contracts and 2-3 worked examples "
        "(few-shot) drawn from the failing cases.",
        "Add a self-verification step to the ADK loop: before returning, "
        "have the agent re-check its answer against the task's grading "
        "criteria and revise once.",
        "Sharpen ADK tool descriptions (when to use, inputs, failure modes) "
        "so tool selection errors stop propagating into wrong answers.",
    ],
    "reliability": [
        "Add bounded retries with exponential backoff and jitter for "
        "transient endpoint errors in the ADK client, and classify error "
        "types so only retryable ones are re-attempted.",
        "Give the ADK agent an explicit fallback path per failure mode "
        "(alternate tool, simplified plan) instead of aborting the task on "
        "the first injected error.",
        "Raise timeout_seconds only where the benchmark legitimately needs "
        "longer runs, and pair it with progress checkpoints so a timeout "
        "retries resume instead of restarting.",
    ],
    "autonomy": [
        "Introduce an explicit planner in the ADK agent: decompose each "
        "multi-step task into a step list up front and track completion "
        "per step so nothing is silently skipped.",
        "Add a reflection/retry loop on step failure before escalating to "
        "a human intervention, with a per-task budget to avoid loops.",
        "Persist intermediate artifacts (files, state) between ADK steps so "
        "later steps build on completed work rather than re-deriving it.",
    ],
    "generic": [
        "Profile this benchmark's failing tasks against ADK and address the "
        "dominant failure mode (parsing, tool choice, or premature "
        "stopping) in the agent implementation.",
    ],
}

#: Config/orchestration templates for non-modifiable engines.
_ORCHESTRATION_TEMPLATES = {
    "latency": "match its conditions at the orchestration layer (warm "
               "connections, streaming enabled, tighter timeouts) rather "
               "than expecting engine changes",
    "cost": "mirror its economics via orchestration/config choices "
            "(prompt caching, smaller-context routing) since the engine "
            "itself cannot be tuned",
    "quality": "feed its strong outputs into ADK's pipeline as reference "
               "solutions or grading hints; do not attempt engine edits",
    "reliability": "replicate its retry/timeout posture in the runner "
                   "config (timeout_seconds, retry policy) around the "
                   "fixed engine",
    "autonomy": "use its task traces to calibrate ADK's step budgets and "
                "intervention policy; the engine's own loop is fixed",
    "generic": "treat its numbers as a fixed external reference that only "
               "informs orchestration/config choices",
}


def metric_direction(name: str) -> str:
    """``"lower"``, ``"higher"`` or ``"neutral"`` for a metric name."""
    lowered = name.lower()
    if any(h in lowered for h in _NEUTRAL_HINTS):
        return "neutral"
    if any(h in lowered for h in _LOWER_HINTS):
        return "lower"
    if any(h in lowered for h in _HIGHER_HINTS):
        return "higher"
    return "neutral"


def metric_family(name: str) -> str:
    """Suggestion family a metric belongs to."""
    lowered = name.lower()
    if any(h in lowered for h in ("latency", "ttft", "duration", "time")):
        return "latency"
    if any(h in lowered for h in ("cost", "token")):
        return "cost"
    if any(h in lowered for h in ("recovery", "recovered", "error", "fail", "attempt")):
        return "reliability"
    if any(h in lowered for h in ("autonomy", "intervention", "step", "completion")):
        return "autonomy"
    if any(h in lowered for h in ("accuracy", "score", "success", "pass", "correct")):
        return "quality"
    return "generic"


def metric_description(name: str) -> str:
    """Human-readable one-liner for a metric name."""
    if name in METRIC_DESCRIPTIONS:
        return METRIC_DESCRIPTIONS[name]
    direction = metric_direction(name)
    pretty = name.replace("_", " ")
    if direction == "lower":
        return f"{pretty} (lower is better)"
    if direction == "higher":
        return f"{pretty} (higher is better)"
    return pretty


def _ok_results(results: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {k: v for k, v in results.items() if v.get("status") == "ok"}


def comparable_metrics(results: dict[str, dict[str, Any]]) -> list[str]:
    """Metric names present in >=2 ok results and carrying a direction."""
    ok = _ok_results(results)
    counts: dict[str, int] = {}
    for artifact in ok.values():
        for metric in artifact.get("metrics", {}):
            counts[metric] = counts.get(metric, 0) + 1
    return sorted(
        m for m, c in counts.items()
        if c >= 2 and metric_direction(m) != "neutral"
    )


def best_value(results: dict[str, dict[str, Any]], metric: str) -> tuple[str, float] | None:
    """(engine_key, value) of the best ok result for a directional metric."""
    direction = metric_direction(metric)
    ok = _ok_results(results)
    pairs = [
        (key, float(artifact["metrics"][metric]))
        for key, artifact in ok.items()
        if isinstance(artifact.get("metrics", {}).get(metric), (int, float))
    ]
    if not pairs or direction == "neutral":
        return None
    return min(pairs, key=lambda p: p[1]) if direction == "lower" else max(pairs, key=lambda p: p[1])


def build_measure_section(
    benchmark_id: str,
    title: str,
    results: dict[str, dict[str, Any]],
) -> dict[str, list[str]]:
    """Templated 'What this measures' content: tested / measured / interpret."""
    ok = _ok_results(results)
    engines = ", ".join(engine_display(k) for k in ENGINE_ORDER if k in results) or "the engines"
    metrics = sorted({m for a in ok.values() for m in a.get("metrics", {})})
    durations = [float(a["duration_seconds"]) for a in ok.values()
                 if isinstance(a.get("duration_seconds"), (int, float))]

    tested = [
        f"The <b>{title or benchmark_id}</b> benchmark was executed against "
        f"every available engine ({engines}) through the Claudio Agent API, "
        "after each engine's identity was verified by the mandatory probe.",
        f"{len(ok)} of {len(results)} engine runs completed with status "
        f"'ok'"
        + (f"; the whole benchmark took {sum(durations):.1f}s of wall-clock "
           "time across engines." if durations else "."),
    ]
    measured = [
        f"Each engine run produced {len(metrics)} normalized metric(s); "
        "values are read from the result artifact written by the runner "
        "(<code>results/&lt;benchmark&gt;/&lt;engine&gt;.json</code>)."
    ]
    measured += [f"<code>{m}</code> — {metric_description(m)}" for m in metrics]
    interpret = [
        "In the head-to-head table the best value per metric is highlighted. "
        "Directional metrics are compared directly (lower is better for "
        "latency/cost/error-style metrics, higher is better for "
        "accuracy/score/recovery-style metrics); count-style metrics are "
        "context, not a ranking.",
        "Ratios are 0..1 shares of the tasks or steps attempted, so they are "
        "comparable across engines even when task counts differ.",
    ]
    return {"tested": tested, "measured": measured, "interpret": interpret}


def build_suggestions(
    benchmark_id: str,
    results: dict[str, dict[str, Any]],
) -> list[dict[str, str]]:
    """Heuristic improvement suggestions.

    Returns a list of ``{"engine": <key>, "kind": <family>, "text": ...}``
    entries.  ADK gets implementation-level suggestions (it is the
    custom-developed, modifiable engine); Claude Code and Open Code get
    explicit non-modifiable notes plus orchestration/config guidance only.
    """
    suggestions: list[dict[str, str]] = []
    ok = _ok_results(results)
    adk = ok.get("adk")

    # ADK missing or failed entirely -> top-priority suggestion.
    if adk is None:
        adk_artifact = results.get("adk")
        if adk_artifact is not None and adk_artifact.get("status") != "ok":
            suggestions.append({
                "engine": "adk",
                "kind": "reliability",
                "text": "ADK returned status 'error' for this benchmark: "
                        "fix the failing run path (endpoint availability, "
                        "response parsing) in the custom ADK code before "
                        "any other optimization is meaningful.",
            })
        else:
            suggestions.append({
                "engine": "adk",
                "kind": "generic",
                "text": "No ADK result artifact was found for this "
                        "benchmark — ensure the ADK endpoint is configured "
                        "and the runner dispatches this benchmark to it.",
            })

    families_seen: set[str] = set()
    for metric in comparable_metrics(results):
        best = best_value(results, metric)
        if best is None:
            continue
        best_engine, best_value_ = best
        family = metric_family(metric)
        direction = metric_direction(metric)
        adk_value = adk.get("metrics", {}).get(metric) if adk else None

        if isinstance(adk_value, (int, float)) and best_value_ != 0:
            # "how much worse ADK is than the best engine", always >= 0
            # when ADK is behind.
            if direction == "higher":
                gap = (best_value_ - adk_value) / abs(best_value_)
            else:
                gap = (adk_value - best_value_) / abs(best_value_)
            if gap > GAP_THRESHOLD:
                template = _ADK_TEMPLATES[family][len(families_seen) % len(_ADK_TEMPLATES[family])]
                suggestions.append({
                    "engine": "adk",
                    "kind": family,
                    "text": f"ADK trails {engine_display(best_engine)} on "
                            f"<code>{metric}</code> ({_fmt(adk_value)} vs "
                            f"{_fmt(best_value_)}, {gap * 100:.0f}% worse). "
                            f"ADK-specific change: {template}",
                })
            elif best_engine == "adk":
                suggestions.append({
                    "engine": "adk",
                    "kind": family,
                    "text": f"ADK is the best engine on <code>{metric}</code> "
                            f"({_fmt(best_value_)}). Keep the current "
                            "implementation for this dimension and guard it "
                            "with a regression threshold in CI.",
                })
        families_seen.add(family)

    # Non-modifiable engines: explicit disclaimer + orchestration/config only.
    for engine in NON_MODIFIABLE_ENGINES:
        artifact = results.get(engine)
        if artifact is None:
            continue
        leads = [
            m for m in comparable_metrics(results)
            if (best := best_value(results, m)) and best[0] == engine
        ]
        if leads:
            families = {metric_family(m) for m in leads}
            family = next(iter(families))
            suggestions.append({
                "engine": engine,
                "kind": "config",
                "text": f"<b>{engine_display(engine)} is a non-modifiable "
                        f"engine</b> — its results only inform "
                        f"orchestration/config choices, never engine edits. "
                        f"It leads on {', '.join(f'<code>{m}</code>' for m in leads)}; "
                        f"{_ORCHESTRATION_TEMPLATES[family]}.",
            })
        else:
            suggestions.append({
                "engine": engine,
                "kind": "config",
                "text": f"<b>{engine_display(engine)} is a non-modifiable "
                        "engine</b> — no changes can be proposed for it. Its "
                        f"numbers here ({_fmt_status(artifact)}) serve only "
                        f"as a fixed reference: {_ORCHESTRATION_TEMPLATES['generic']}.",
            })
    return suggestions


def _fmt(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:,.3f}".rstrip("0").rstrip(".")
    return str(value)


def _fmt_status(artifact: dict[str, Any]) -> str:
    status = artifact.get("status", "unknown")
    if status == "ok":
        return "status ok"
    return f"status {status}"
