"""Benchmark module registry.

Each benchmark is a module exposing a :class:`~bench.benchmarks.base.Benchmark`
subclass with a stable ``id``. The runner iterates ``get_benchmarks()`` — every
benchmark × every configured engine — so adding a benchmark means dropping a
new module here and registering its class.

Capability suites (per the task spec, covering the dimensions described in
``docs/agent_benchmarks.md``):

- ``efficiency``   — tokens/cost per task
- ``speed``        — latency / time-to-first-token / total duration
- ``reasoning``    — logic/arithmetic puzzle accuracy
- ``intelligence`` — task correctness on graded tasks
- ``autonomy``     — multi-step task completion without intervention
- ``resiliency``   — recovery from injected errors/timeouts
"""

from __future__ import annotations

from .autonomy import AutonomyBenchmark
from .base import Benchmark, BenchmarkExecutionError, validate_result
from .efficiency import EfficiencyBenchmark
from .intelligence import IntelligenceBenchmark
from .reasoning import ReasoningBenchmark
from .resiliency import ResiliencyBenchmark
from .speed import SpeedBenchmark

BENCHMARK_CLASSES = (
    EfficiencyBenchmark,
    SpeedBenchmark,
    ReasoningBenchmark,
    IntelligenceBenchmark,
    AutonomyBenchmark,
    ResiliencyBenchmark,
)

BENCHMARK_IDS = tuple(cls.id for cls in BENCHMARK_CLASSES)


def get_benchmarks() -> list[Benchmark]:
    """Fresh instances of every registered benchmark, in registry order."""
    return [cls() for cls in BENCHMARK_CLASSES]


def get_benchmark(benchmark_id: str) -> Benchmark | None:
    """Instance of one registered benchmark by id, or ``None`` if unknown."""
    for cls in BENCHMARK_CLASSES:
        if cls.id == benchmark_id:
            return cls()
    return None


__all__ = [
    "BENCHMARK_CLASSES",
    "BENCHMARK_IDS",
    "Benchmark",
    "BenchmarkExecutionError",
    "get_benchmark",
    "get_benchmarks",
    "validate_result",
]
