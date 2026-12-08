"""Results directory layout: one JSON artifact per benchmark per engine.

Layout::

    results/
      <benchmark_id>/
        <engine>.json

e.g. ``results/swe_bench/claude_code.json``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

#: Fields that legitimately differ between two runs of the same benchmark
#: (wall-clock bookkeeping). Everything else is the measured result.
VOLATILE_KEYS = ("started_at", "finished_at", "duration_seconds")


def artifact_path(results_dir: str | Path, benchmark_id: str, engine: str) -> Path:
    """Return ``<results_dir>/<benchmark_id>/<engine>.json``."""
    return Path(results_dir) / benchmark_id / f"{engine}.json"


def ensure_layout(results_dir: str | Path, benchmark_ids: list[str], engines: list[str]) -> Path:
    """Create the results directory tree and return its root path."""
    root = Path(results_dir)
    for benchmark_id in benchmark_ids:
        (root / benchmark_id).mkdir(parents=True, exist_ok=True)
    return root


def _stable_view(data: dict[str, Any]) -> dict[str, Any]:
    """Drop the volatile wall-clock fields so two runs can be compared."""
    return {key: value for key, value in data.items() if key not in VOLATILE_KEYS}


def write_artifact(path: str | Path, data: dict[str, Any]) -> Path:
    """Write one JSON result artifact, creating parent directories.

    Idempotent: if the artifact already exists and its *measured* content
    (everything except :data:`VOLATILE_KEYS`) is identical to ``data``, the
    file is left untouched so re-running the pipeline never rewrites
    committed results just to bump timestamps.
    """
    path = Path(path)
    if path.is_file():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            existing = None
        if isinstance(existing, dict) and _stable_view(existing) == _stable_view(data):
            return path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def read_artifact(path: str | Path) -> dict[str, Any]:
    """Read back one JSON result artifact."""
    return json.loads(Path(path).read_text(encoding="utf-8"))
