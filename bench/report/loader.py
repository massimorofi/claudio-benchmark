"""Loading and grouping of benchmark result artifacts.

The runner writes one JSON artifact per benchmark per engine under
``results/<benchmark_id>/<engine>.json`` (see :mod:`bench.results`).  The
loader accepts that nested layout as well as a flat ``results/*.json``
directory, grouping artifacts by benchmark id and canonical engine key.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

#: Canonical engine keys, in report order.
ENGINE_ORDER = ("adk", "claude_code", "opencode")

#: Display names used throughout the report.
ENGINE_DISPLAY_NAMES = {
    "adk": "ADK",
    "claude_code": "Claude Code",
    "opencode": "Open Code",
}

#: ADK is custom-developed, so its code can be changed. The other two
#: engines are third-party and must be treated as fixed.
MODIFIABLE_ENGINES = ("adk",)
NON_MODIFIABLE_ENGINES = ("claude_code", "opencode")

#: Reverse lookup so artifacts may carry either the config key or the
#: display name in their ``engine`` field.
_ALIASES: dict[str, str] = {}
for _key, _display in ENGINE_DISPLAY_NAMES.items():
    _ALIASES[_key] = _key
    _ALIASES[_display.lower()] = _key
_ALIASES["open_code"] = "opencode"
_ALIASES["claudecode"] = "claude_code"


def engine_key(name: str) -> str:
    """Canonical engine key for a config key or display name.

    Unknown names are returned lower-cased with spaces/``-`` folded to
    ``_`` so unexpected engines still group consistently.
    """
    cleaned = str(name).strip().lower().replace(" ", "_").replace("-", "_")
    return _ALIASES.get(cleaned, cleaned)


def engine_display(name: str) -> str:
    """Report display name for any engine key or alias."""
    return ENGINE_DISPLAY_NAMES.get(engine_key(name), str(name))


def load_results(results_dir: str | Path) -> dict[str, dict[str, dict[str, Any]]]:
    """Load every ``*.json`` artifact under ``results_dir``.

    Returns ``{benchmark_id: {engine_key: artifact}}``.  Files that are not
    JSON objects, or that carry neither a ``benchmark`` field nor a
    benchmark-like parent directory, are skipped.  Ordering of benchmarks
    follows the registry order when known, then alphabetical.
    """
    root = Path(results_dir)
    groups: dict[str, dict[str, dict[str, Any]]] = {}
    for path in sorted(root.rglob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        benchmark = str(data.get("benchmark") or path.parent.name or "").strip()
        engine_raw = str(data.get("engine") or path.stem or "").strip()
        if not benchmark or not engine_raw:
            continue
        groups.setdefault(benchmark, {})[engine_key(engine_raw)] = data
    return groups


def sorted_benchmark_ids(groups: dict[str, dict[str, Any]]) -> list[str]:
    """Benchmark ids in registry order first, then any extras alphabetically."""
    try:  # optional dependency on the benchmark registry for stable ordering
        from ..benchmarks import BENCHMARK_IDS

        registry = [b for b in BENCHMARK_IDS if b in groups]
    except Exception:  # pragma: no cover - report must work standalone
        registry = []
    extras = sorted(b for b in groups if b not in registry)
    return registry + extras
