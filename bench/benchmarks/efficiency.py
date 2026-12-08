"""Efficiency benchmark: tokens and cost consumed per task.

Sends a fixed set of representative prompts through the engine client and
reads the ``usage`` accounting (prompt/completion tokens) and ``cost_usd``
each response reports, then normalizes them into per-task token and cost
metrics.
"""

from __future__ import annotations

from typing import Any

from ..engine_client import EngineClient
from .base import Benchmark, BenchmarkExecutionError

TASKS = [
    {"id": "e_summary", "prompt": "Summarize the quarterly report in one paragraph.", "max_tokens": 128},
    {"id": "e_translate", "prompt": "Translate 'good morning' to French.", "max_tokens": 16},
    {"id": "e_code", "prompt": "Write a function that returns the sum of a list.", "max_tokens": 256},
]


class EfficiencyBenchmark(Benchmark):
    id = "efficiency"
    title = "Efficiency (tokens/cost per task)"
    description = "Tokens and estimated cost consumed to complete each task."

    def execute(self, client: EngineClient) -> dict[str, Any]:
        per_task: dict[str, Any] = {}
        prompt_tokens = completion_tokens = 0
        total_cost = 0.0
        cost_known = True
        for task in TASKS:
            response = client.run_benchmark(
                self.id,
                {
                    "task": "efficiency",
                    "task_id": task["id"],
                    "prompt": task["prompt"],
                    "max_tokens": task["max_tokens"],
                },
            )
            usage = response.get("usage") if isinstance(response, dict) else None
            if not isinstance(usage, dict):
                raise BenchmarkExecutionError(
                    f"efficiency task {task['id']!r}: engine response has no 'usage' object: {response!r}"
                )
            pt = int(usage.get("prompt_tokens", 0))
            ct = int(usage.get("completion_tokens", 0))
            total = int(usage.get("total_tokens", pt + ct))
            cost = response.get("cost_usd")
            entry: dict[str, Any] = {
                "prompt_tokens": pt,
                "completion_tokens": ct,
                "total_tokens": total,
            }
            prompt_tokens += pt
            completion_tokens += ct
            if isinstance(cost, (int, float)) and not isinstance(cost, bool):
                entry["cost_usd"] = float(cost)
                total_cost += float(cost)
            else:
                cost_known = False
            per_task[task["id"]] = entry
        n = len(TASKS)
        metrics: dict[str, Any] = {
            "tasks": n,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "mean_tokens_per_task": round((prompt_tokens + completion_tokens) / n, 4),
        }
        if cost_known:
            metrics["total_cost_usd"] = round(total_cost, 8)
            metrics["cost_per_task_usd"] = round(total_cost / n, 8)
        return {
            "metrics": metrics,
            "raw_scores": per_task,
            "notes": {"cost_reported": cost_known},
        }
