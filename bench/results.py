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


def artifact_path(results_dir: str | Path, benchmark_id: str, engine: str) -> Path:
    """Return ``<results_dir>/<benchmark_id>/<engine>.json``."""
    return Path(results_dir) / benchmark_id / f"{engine}.json"


def ensure_layout(results_dir: str | Path, benchmark_ids: list[str], engines: list[str]) -> Path:
    """Create the results directory tree and return its root path."""
    root = Path(results_dir)
    for benchmark_id in benchmark_ids:
        (root / benchmark_id).mkdir(parents=True, exist_ok=True)
    return root


def write_artifact(path: str | Path, data: dict[str, Any]) -> Path:
    """Write one JSON result artifact, creating parent directories."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def read_artifact(path: str | Path) -> dict[str, Any]:
    """Read back one JSON result artifact."""
    return json.loads(Path(path).read_text(encoding="utf-8"))
