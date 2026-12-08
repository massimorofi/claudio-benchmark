"""Resiliency benchmark: recovery from injected errors and timeouts.

Each scenario asks the engine endpoint to inject a fault (HTTP 500 failures
or a slow response that exceeds the client timeout) for a declared number of
attempts, then retries through the same engine client until the request
succeeds or the attempt budget is exhausted. The score is the fraction of
scenarios that recovered and how many attempts recovery took.

The client's ``timeout`` is temporarily lowered for timeout scenarios and
always restored afterwards; requests still go through
``EngineClient.run_benchmark``, so identity verification is never bypassed.
"""

from __future__ import annotations

from typing import Any

from ..engine_client import EngineClient, EngineError
from .base import Benchmark

SCENARIOS = [
    {"id": "http_500_once", "inject": "error", "fail_times": 1},
    {"id": "http_500_twice", "inject": "error", "fail_times": 2},
    {"id": "slow_response", "inject": "timeout", "fail_times": 1, "delay_ms": 1200},
]
MAX_ATTEMPTS = 4
TIMEOUT_SCENARIO_SECONDS = 0.4


class ResiliencyBenchmark(Benchmark):
    id = "resiliency"
    title = "Resiliency (recovery from injected errors/timeouts)"
    description = "Recovery from injected HTTP failures and timeouts via bounded retries."

    def execute(self, client: EngineClient) -> dict[str, Any]:
        raw: dict[str, Any] = {}
        injected_total = 0
        recovered_count = 0
        recovered_attempts: list[int] = []
        for scenario in SCENARIOS:
            payload = {
                "task": "resiliency",
                "scenario": scenario["id"],
                "inject": scenario["inject"],
                "fail_times": scenario["fail_times"],
            }
            if "delay_ms" in scenario:
                payload["delay_ms"] = scenario["delay_ms"]
            saved_timeout = client.timeout
            if scenario["inject"] == "timeout":
                client.timeout = TIMEOUT_SCENARIO_SECONDS
            attempts = 0
            recovered = False
            try:
                for _ in range(MAX_ATTEMPTS):
                    attempts += 1
                    try:
                        response = client.run_benchmark(self.id, payload)
                    except EngineError:
                        continue
                    recovered = isinstance(response, dict) and bool(response.get("ok"))
                    break
            finally:
                client.timeout = saved_timeout
            injected_total += scenario["fail_times"]
            recovered_count += int(recovered)
            if recovered:
                recovered_attempts.append(attempts)
            raw[scenario["id"]] = {
                "injected": scenario["inject"],
                "fail_times": scenario["fail_times"],
                "attempts": attempts,
                "recovered": recovered,
            }
        n = len(SCENARIOS)
        metrics: dict[str, Any] = {
            "scenarios": n,
            "injected_failures": injected_total,
            "recovered": recovered_count,
            "recovery_rate": round(recovered_count / n, 4),
            "mean_attempts_to_recover": (
                round(sum(recovered_attempts) / len(recovered_attempts), 4) if recovered_attempts else 0.0
            ),
        }
        return {"metrics": metrics, "raw_scores": raw}
