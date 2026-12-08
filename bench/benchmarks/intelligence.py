"""Intelligence benchmark: task correctness on graded tasks.

Each task is a small instruction with a machine-checkable expected result
(exact match, substring containment, or JSON equality). The score is the
fraction of tasks whose graded check passes.
"""

from __future__ import annotations

import json
from typing import Any

from ..engine_client import EngineClient
from .base import Benchmark, BenchmarkExecutionError

TASKS = [
    {
        "id": "i_json",
        "prompt": "Return the numbers 3, 1, 2 as a JSON array sorted ascending.",
        "expected": "[1, 2, 3]",
        "grader": "json",
    },
    {
        "id": "i_upper",
        "prompt": "Convert the phrase 'hello world' to upper case.",
        "expected": "HELLO WORLD",
        "grader": "exact",
    },
    {
        "id": "i_words",
        "prompt": "How many words are in the sentence 'the quick brown fox'? Reply with just the number.",
        "expected": "4",
        "grader": "exact",
    },
    {
        "id": "i_reverse",
        "prompt": "Reverse the string 'stressed'.",
        "expected": "desserts",
        "grader": "exact",
    },
    {
        "id": "i_capital",
        "prompt": "Name the capital of France in one word.",
        "expected": "Paris",
        "grader": "contains",
    },
]


def _normalize(text: Any) -> str:
    return " ".join(str(text).strip().lower().split())


def _grade(grader: str, actual: str, expected: str) -> bool:
    if grader == "contains":
        return _normalize(expected) in _normalize(actual)
    if grader == "json":
        try:
            return json.loads(actual) == json.loads(expected)
        except (json.JSONDecodeError, TypeError):
            return False
    return _normalize(actual) == _normalize(expected)


class IntelligenceBenchmark(Benchmark):
    id = "intelligence"
    title = "Intelligence (graded task correctness)"
    description = "Fraction of instruction tasks whose graded output matches the expected result."

    def execute(self, client: EngineClient) -> dict[str, Any]:
        raw: dict[str, Any] = {}
        passed = 0
        for task in TASKS:
            response = client.run_benchmark(
                self.id,
                {"task": "intelligence", "task_id": task["id"], "prompt": task["prompt"]},
            )
            if not isinstance(response, dict) or "solution" not in response:
                raise BenchmarkExecutionError(
                    f"intelligence task {task['id']!r}: engine response has no 'solution' field: {response!r}"
                )
            actual = str(response["solution"])
            ok = _grade(task["grader"], actual, task["expected"])
            passed += int(ok)
            raw[task["id"]] = {
                "expected": task["expected"],
                "actual": actual,
                "grader": task["grader"],
                "passed": ok,
            }
        n = len(TASKS)
        return {
            "metrics": {
                "tasks": n,
                "passed": passed,
                "score": round(passed / n, 4),
            },
            "raw_scores": raw,
        }
