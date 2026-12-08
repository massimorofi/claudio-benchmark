"""Common interface and normalized result schema for benchmark modules.

Every benchmark module in ``bench/benchmarks/`` defines a subclass of
:class:`Benchmark` and registers it in ``bench/benchmarks/__init__.py``.
Benchmarks are *parameterized by engine* through the
:class:`~bench.engine_client.EngineClient` they receive: every request goes
through ``client.run_benchmark()``, which always probes the Claudio Agent
API endpoint first, so engine identity verification can never be bypassed.

Normalized artifact schema (one JSON file per benchmark per engine, written
by the runner under ``results/<benchmark>/<engine>.json``)::

    {
      "schema_version": "1.0",
      "benchmark": "<benchmark id>",
      "title": "<human readable title>",
      "engine": "<engine name>",
      "engine_identity_verified": "<identity reported by the probe>",
      "api_endpoint": "<POST url of the run endpoint>",
      "spec": "docs/agent_benchmarks.md",
      "status": "ok" | "error",
      "started_at": "<ISO-8601 UTC>",
      "finished_at": "<ISO-8601 UTC>",
      "duration_seconds": <float>,
      "metrics": {<metric name>: <number>, ...},
      "raw_scores": {<free-form per-task raw scoring detail>},
      "notes": {<optional extra context>}
    }
"""

from __future__ import annotations

import datetime as dt
import time
from typing import Any

from ..engine_client import EngineClient

SCHEMA_VERSION = "1.0"
SPEC = "docs/agent_benchmarks.md"

#: Keys every normalized artifact must carry, regardless of status.
REQUIRED_KEYS = (
    "schema_version",
    "benchmark",
    "title",
    "engine",
    "engine_identity_verified",
    "api_endpoint",
    "spec",
    "status",
    "started_at",
    "finished_at",
    "duration_seconds",
    "metrics",
    "raw_scores",
)


class BenchmarkExecutionError(Exception):
    """A benchmark could not be scored from the engine's responses."""


def utc_now_iso() -> str:
    """Current UTC time as an ISO-8601 string."""
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_result(data: Any) -> None:
    """Raise ``ValueError`` if ``data`` violates the normalized schema."""
    if not isinstance(data, dict):
        raise ValueError(f"result artifact must be a JSON object, got {type(data).__name__}")
    missing = [key for key in REQUIRED_KEYS if key not in data]
    if missing:
        raise ValueError(f"result artifact is missing required keys: {', '.join(missing)}")
    if data["status"] not in ("ok", "error"):
        raise ValueError(f"status must be 'ok' or 'error', got {data['status']!r}")
    for key in ("benchmark", "engine", "title", "engine_identity_verified", "api_endpoint"):
        if not isinstance(data[key], str) or not data[key]:
            raise ValueError(f"{key!r} must be a non-empty string")
    for key in ("started_at", "finished_at"):
        try:
            dt.datetime.fromisoformat(data[key])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{key!r} is not an ISO-8601 timestamp: {data[key]!r}") from exc
    if not _is_number(data["duration_seconds"]):
        raise ValueError("duration_seconds must be a number")
    if not isinstance(data["metrics"], dict):
        raise ValueError("metrics must be an object")
    if not isinstance(data["raw_scores"], dict):
        raise ValueError("raw_scores must be an object")
    for name, value in data["metrics"].items():
        if not _is_number(value):
            raise ValueError(f"metric {name!r} must be numeric, got {value!r}")
    if data["status"] == "ok" and not data["metrics"]:
        raise ValueError("a successful result must carry at least one metric")


class Benchmark:
    """Base class for all benchmark modules.

    Subclasses set ``id``/``title``/``description`` and implement
    :meth:`execute`, which receives the engine client and returns
    ``{"metrics": {...}, "raw_scores": {...}, "notes": {...}}``. The base
    class wraps that outcome in the normalized artifact schema, including
    the engine identity probe that must pass before any task is dispatched.
    """

    id: str = ""
    title: str = ""
    description: str = ""

    def run(self, client: EngineClient) -> dict[str, Any]:
        """Execute this benchmark against ``client``'s engine and return the
        normalized result dict (not yet written to disk)."""
        if not self.id:
            raise NotImplementedError("benchmark subclasses must define an id")
        # Identity verification first: never dispatch a task to an endpoint
        # that has not been proven to serve the requested engine.
        identity = client.ensure_engine()
        started_at = utc_now_iso()
        t0 = time.perf_counter()
        outcome = self.execute(client)
        duration = time.perf_counter() - t0
        result: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "benchmark": self.id,
            "title": self.title or self.id,
            "engine": client.engine,
            "engine_identity_verified": identity,
            "api_endpoint": client.api_url,
            "spec": SPEC,
            "status": "ok",
            "started_at": started_at,
            "finished_at": utc_now_iso(),
            "duration_seconds": round(duration, 6),
            "metrics": dict(outcome["metrics"]),
            "raw_scores": dict(outcome["raw_scores"]),
        }
        if outcome.get("notes"):
            result["notes"] = dict(outcome["notes"])
        validate_result(result)
        return result

    def execute(self, client: EngineClient) -> dict[str, Any]:
        """Run the benchmark's tasks against ``client`` and return the raw
        scoring outcome: ``{"metrics": {...}, "raw_scores": {...}}``."""
        raise NotImplementedError
