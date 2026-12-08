"""Self-contained HTML report generator for the benchmark suite.

Reads the normalized result artifacts written by the runner
(``results/<benchmark>/<engine>.json``, schema in
:mod:`bench.benchmarks.base`) and emits a single ``report.html`` with:

- a **frontpage summary** aggregating every benchmark result across the
  three engines (ADK, Claude Code, Open Code), and
- **one tab per benchmark** with per-engine results, a head-to-head
  comparison, a *What this measures* section and an *Improvement
  suggestions* section.

Suggestions are produced by a templated/heuristic analysis of the
metrics so the pipeline stays fully automated: ADK is the only
modifiable engine (custom-developed); Claude Code and Open Code are
explicitly marked non-modifiable and their numbers only inform
orchestration/config choices.
"""

from __future__ import annotations

from .generator import generate_report
from .heuristics import build_measure_section, build_suggestions
from .loader import (
    ENGINE_DISPLAY_NAMES,
    ENGINE_ORDER,
    MODIFIABLE_ENGINES,
    NON_MODIFIABLE_ENGINES,
    engine_display,
    engine_key,
    load_results,
)

__all__ = [
    "ENGINE_DISPLAY_NAMES",
    "ENGINE_ORDER",
    "MODIFIABLE_ENGINES",
    "NON_MODIFIABLE_ENGINES",
    "build_measure_section",
    "build_suggestions",
    "engine_display",
    "engine_key",
    "generate_report",
    "load_results",
]
