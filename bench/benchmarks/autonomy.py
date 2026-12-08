"""Autonomy benchmark: multi-step task completion without intervention.

Each task is a multi-step plan handed to the engine in one shot. The engine
reports how many steps it completed and how many human interventions it
needed; the benchmark scores step completion and fully-autonomous task
completion.
"""

from __future__ import annotations

from typing import Any

from ..engine_client import EngineClient
from .base import Benchmark, BenchmarkExecutionError

TASKS = [
    {
        "id": "a_report",
        "steps": ["collect data", "clean data", "analyze", "write summary"],
    },
    {
        "id": "a_incident",
        "steps": ["check logs", "identify cause", "apply fix", "verify"],
    },
    {
        "id": "a_cleanup",
        "steps": ["find temp files", "delete them"],
    },
]


class AutonomyBenchmark(Benchmark):
    id = "autonomy"
    title = "Autonomy (multi-step completion without intervention)"
    description = "Step completion and intervention counts for multi-step plans."

    def execute(self, client: EngineClient) -> dict[str, Any]:
        raw: dict[str, Any] = {}
        steps_required = steps_completed = interventions = 0
        autonomous_tasks = 0
        for task in TASKS:
            response = client.run_benchmark(
                self.id,
                {
                    "task": "autonomy",
                    "task_id": task["id"],
                    "steps": task["steps"],
                    "max_steps": len(task["steps"]),
                },
            )
            if not isinstance(response, dict) or "steps_completed" not in response:
                raise BenchmarkExecutionError(
                    f"autonomy task {task['id']!r}: engine response has no 'steps_completed' field: {response!r}"
                )
            required = len(task["steps"])
            completed = int(response["steps_completed"])
            needed = int(response.get("interventions", 0))
            steps_required += required
            steps_completed += completed
            interventions += needed
            fully = completed >= required and needed == 0
            autonomous_tasks += int(fully)
            raw[task["id"]] = {
                "steps_required": required,
                "steps_completed": completed,
                "interventions": needed,
                "fully_autonomous": fully,
            }
        n = len(TASKS)
        return {
            "metrics": {
                "tasks": n,
                "steps_required": steps_required,
                "steps_completed": steps_completed,
                "step_completion_ratio": round(steps_completed / steps_required, 4),
                "interventions": interventions,
                "autonomous_tasks": autonomous_tasks,
                "autonomy_score": round(autonomous_tasks / n, 4),
            },
            "raw_scores": raw,
        }
