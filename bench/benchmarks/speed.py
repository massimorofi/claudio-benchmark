"""Speed benchmark: latency, time-to-first-token, total duration.

Issues a fixed number of identical lightweight requests through the engine
client and reads the engine-reported latency (``latency_ms``) and
time-to-first-token (``ttft_ms``) from each response. When an endpoint does
not report its own latency the client falls back to measuring wall-clock
time around the request (which also covers the mandatory identity probe
that ``run_benchmark`` performs before each POST). Reported values keep the
suite byte-reproducible across runs; measured values are the honest
fallback for engines that do not self-report.
"""

from __future__ import annotations

import math
import time
from typing import Any

from ..engine_client import EngineClient
from .base import Benchmark

REQUESTS = 5
PROBE_PROMPT = "ping"


def _reported_ms(response: Any, key: str) -> float | None:
    """Numeric ``key`` reported by the engine, or None."""
    if isinstance(response, dict):
        value = response.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
            return float(value)
    return None


def _percentile(sorted_values: list[float], pct: float) -> float:
    idx = min(len(sorted_values) - 1, max(0, math.ceil(pct * len(sorted_values)) - 1))
    return sorted_values[idx]


class SpeedBenchmark(Benchmark):
    id = "speed"
    title = "Speed (latency / time-to-first-token / duration)"
    description = "Per-request latency and time-to-first-token over repeated requests."

    def execute(self, client: EngineClient) -> dict[str, Any]:
        latencies: list[float] = []
        ttfts: list[float] = []
        for i in range(REQUESTS):
            start = time.perf_counter()
            response = client.run_benchmark(
                self.id, {"task": "speed", "task_id": f"s{i}", "prompt": PROBE_PROMPT}
            )
            measured_ms = (time.perf_counter() - start) * 1000.0
            latency_ms = _reported_ms(response, "latency_ms")
            if latency_ms is None:
                latency_ms = measured_ms
            latencies.append(round(latency_ms, 3))
            reported_ttft = _reported_ms(response, "ttft_ms")
            ttfts.append(round(reported_ttft if reported_ttft is not None else latency_ms, 3))
        total_s = sum(latencies) / 1000.0
        ordered = sorted(latencies)
        n = len(latencies)
        return {
            "metrics": {
                "requests": n,
                "mean_latency_ms": round(sum(latencies) / n, 3),
                "median_latency_ms": round(_percentile(ordered, 0.5), 3),
                "p95_latency_ms": round(_percentile(ordered, 0.95), 3),
                "min_latency_ms": round(ordered[0], 3),
                "max_latency_ms": round(ordered[-1], 3),
                "mean_ttft_ms": round(sum(ttfts) / n, 3),
                "total_duration_s": round(total_s, 3),
            },
            "raw_scores": {"latencies_ms": latencies, "ttft_ms": ttfts},
        }
