"""Speed benchmark: latency, time-to-first-token, total duration.

Issues a fixed number of identical lightweight requests through the engine
client, measures client-side wall-clock latency per request, and reads the
engine-reported time-to-first-token (``ttft_ms``) when available. Latency
includes the mandatory identity probe that ``run_benchmark`` performs before
each POST, which is part of the real per-request cost.
"""

from __future__ import annotations

import math
import time
from typing import Any

from ..engine_client import EngineClient
from .base import Benchmark

REQUESTS = 5
PROBE_PROMPT = "ping"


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
        t0 = time.perf_counter()
        for i in range(REQUESTS):
            start = time.perf_counter()
            response = client.run_benchmark(
                self.id, {"task": "speed", "task_id": f"s{i}", "prompt": PROBE_PROMPT}
            )
            latency_ms = (time.perf_counter() - start) * 1000.0
            latencies.append(round(latency_ms, 3))
            reported = response.get("ttft_ms") if isinstance(response, dict) else None
            ttfts.append(round(float(reported), 3) if isinstance(reported, (int, float)) else round(latency_ms, 3))
        total_s = time.perf_counter() - t0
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
