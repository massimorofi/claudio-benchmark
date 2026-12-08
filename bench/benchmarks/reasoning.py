"""Reasoning benchmark: logic, arithmetic and sequence puzzles.

Poses a fixed set of short reasoning puzzles to the engine and grades each
answer against the expected one (whitespace/case-insensitive comparison).
"""

from __future__ import annotations

from typing import Any

from ..engine_client import EngineClient
from .base import Benchmark, BenchmarkExecutionError

TASKS = [
    {
        "id": "r_arith",
        "question": "What is 2 + 3 * 4? Reply with just the number.",
        "expected": "14",
    },
    {
        "id": "r_seq",
        "question": "What number comes next in the sequence 2, 6, 12, 20? Reply with just the number.",
        "expected": "30",
    },
    {
        "id": "r_logic",
        "question": (
            "All robots are machines. Some machines are rusty. "
            "Can we conclude that some robots are rusty? Reply yes or no."
        ),
        "expected": "no",
    },
    {
        "id": "r_count",
        "question": "How many times does the letter 'a' appear in the word 'banana'? Reply with just the number.",
        "expected": "3",
    },
]


def _normalize(text: Any) -> str:
    return " ".join(str(text).strip().lower().split())


class ReasoningBenchmark(Benchmark):
    id = "reasoning"
    title = "Reasoning (puzzle accuracy)"
    description = "Accuracy on arithmetic, sequence, logic and counting puzzles."

    def execute(self, client: EngineClient) -> dict[str, Any]:
        raw: dict[str, Any] = {}
        correct = 0
        for task in TASKS:
            response = client.run_benchmark(
                self.id, {"task": "reasoning", "task_id": task["id"], "question": task["question"]}
            )
            if not isinstance(response, dict) or "answer" not in response:
                raise BenchmarkExecutionError(
                    f"reasoning task {task['id']!r}: engine response has no 'answer' field: {response!r}"
                )
            actual = str(response["answer"])
            is_correct = _normalize(actual) == _normalize(task["expected"])
            correct += int(is_correct)
            raw[task["id"]] = {
                "expected": task["expected"],
                "actual": actual,
                "correct": is_correct,
            }
        n = len(TASKS)
        return {
            "metrics": {
                "questions": n,
                "correct": correct,
                "accuracy": round(correct / n, 4),
            },
            "raw_scores": raw,
        }
