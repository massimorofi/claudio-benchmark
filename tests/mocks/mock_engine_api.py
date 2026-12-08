"""A configurable in-process mock of the Claudio Agent API.

Serves the two endpoints the benchmark suite uses on an ephemeral
127.0.0.1 port:

- ``GET  /v1/engine`` — identity probe (``{"engine": "<name>"}``).
- ``POST /v1/run``    — benchmark dispatch; the response is shaped per
  ``benchmark``/``task`` so every benchmark module can compute real metrics.

Fault injection (used by the resiliency benchmark): a run payload may carry
``inject`` (``"error"`` or ``"timeout"``), ``fail_times`` and ``delay_ms``;
the mock fails/slowly-answers the first ``fail_times`` attempts of that
scenario, then succeeds — exactly what the benchmark expects to recover from.

The default answer tables are derived from the benchmark modules' own task
lists, with a configurable set of deliberately-wrong task ids so grading
logic (accuracy < 1.0) is exercised offline.
"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from bench.benchmarks import intelligence as intelligence_module
from bench.benchmarks import reasoning as reasoning_module

_REASONING_EXPECTED = {task["id"]: task["expected"] for task in reasoning_module.TASKS}
_INTELLIGENCE_EXPECTED = {task["id"]: task["expected"] for task in intelligence_module.TASKS}


class _MockHandler(BaseHTTPRequestHandler):
    """Request handler bound to a :class:`MockEngineAPI` via ``type(self).mock``."""

    mock: "MockEngineAPI" = None  # set on the per-instance subclass
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # silence test output
        pass

    # -- helpers -----------------------------------------------------------

    def _send(self, status: int, body: dict | bytes, content_type: str = "application/json") -> None:
        raw = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except OSError:
            pass  # client timed out and hung up; the injection worked

    # -- endpoints ----------------------------------------------------------

    def do_GET(self) -> None:
        mock = type(self).mock
        mock.requests.append(("GET", self.path))
        if self.path == "/v1/engine":
            if mock.probe_status != 200:
                self._send(mock.probe_status, {"error": "probe unavailable"})
                return
            self._send(200, {"engine": mock.reported_engine, "version": "mock"})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self) -> None:
        mock = type(self).mock
        mock.requests.append(("POST", self.path))
        length = int(self.headers.get("Content-Length", 0) or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._send(400, {"error": "invalid json"})
            return
        mock.run_payloads.append(payload)
        if self.path != "/v1/run":
            self._send(404, {"error": "not found"})
            return
        if mock.fail_all_runs:
            self._send(500, {"error": "injected global failure"})
            return
        if isinstance(payload, dict) and payload.get("inject"):
            if self._maybe_inject(payload):
                return
        self._send(200, self._benchmark_response(payload if isinstance(payload, dict) else {}))

    # -- fault injection ------------------------------------------------------

    def _maybe_inject(self, payload: dict) -> bool:
        """Return True if a fault was injected for this attempt."""
        mock = type(self).mock
        key = f"{payload.get('benchmark')}:{payload.get('scenario', '')}"
        with mock.lock:
            mock.counters[key] = mock.counters.get(key, 0) + 1
            attempt = mock.counters[key]
        fail_times = int(payload.get("fail_times", 1))
        if attempt > fail_times:
            return False  # fault window exhausted: answer normally
        if payload["inject"] == "timeout":
            delay_ms = float(payload.get("delay_ms", mock.timeout_delay_ms))
            time.sleep(delay_ms / 1000.0)
            self._send(200, {"ok": True, "note": "late but successful"})
        else:
            self._send(500, {"error": f"injected failure {attempt}/{fail_times}"})
        return True

    # -- per-benchmark responses ----------------------------------------------

    def _benchmark_response(self, payload: dict) -> dict:
        mock = type(self).mock
        benchmark = payload.get("benchmark")
        task_id = payload.get("task_id") or payload.get("scenario") or ""
        if benchmark == "efficiency":
            prompt = str(payload.get("prompt", ""))
            prompt_tokens = max(1, len(prompt.split()))
            completion_tokens = 64
            total = prompt_tokens + completion_tokens
            return {
                "ok": True,
                "usage": {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": total,
                },
                "cost_usd": round(total * 1e-6, 8),
            }
        if benchmark == "speed":
            return {"ok": True, "ttft_ms": 12.0, "reply": "pong"}
        if benchmark == "reasoning":
            answer = _REASONING_EXPECTED.get(task_id, "unknown")
            if task_id in mock.wrong_reasoning_ids:
                answer = "definitely-wrong"
            return {"ok": True, "answer": answer}
        if benchmark == "intelligence":
            solution = _INTELLIGENCE_EXPECTED.get(task_id, "")
            if task_id in mock.wrong_intelligence_ids:
                solution = "not-the-expected-solution"
            return {"ok": True, "solution": solution}
        if benchmark == "autonomy":
            required = len(payload.get("steps", []))
            return {
                "ok": True,
                "steps_required": required,
                "steps_completed": max(0, required - mock.autonomy_shortfall),
                "interventions": mock.autonomy_interventions,
            }
        # resiliency (post-injection success) and anything unknown:
        return {"ok": True}


class MockEngineAPI:
    """One mock Claudio Agent API server bound to an ephemeral localhost port."""

    def __init__(
        self,
        engine: str = "adk",
        *,
        reported_engine: str | None = None,
        probe_status: int = 200,
        wrong_reasoning_ids: tuple[str, ...] = ("r_seq",),
        wrong_intelligence_ids: tuple[str, ...] = ("i_reverse",),
        autonomy_shortfall: int = 0,
        autonomy_interventions: int = 0,
        timeout_delay_ms: int = 1200,
        fail_all_runs: bool = False,
    ) -> None:
        self.engine = engine
        self.reported_engine = engine if reported_engine is None else reported_engine
        self.probe_status = probe_status
        self.wrong_reasoning_ids = set(wrong_reasoning_ids)
        self.wrong_intelligence_ids = set(wrong_intelligence_ids)
        self.autonomy_shortfall = autonomy_shortfall
        self.autonomy_interventions = autonomy_interventions
        self.timeout_delay_ms = timeout_delay_ms
        self.fail_all_runs = fail_all_runs
        self.requests: list[tuple[str, str]] = []
        self.run_payloads: list[dict] = []
        self.counters: dict[str, int] = {}
        self.lock = threading.Lock()

        handler = type("BoundMockHandler", (_MockHandler,), {"mock": self})
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        host, port = self._server.server_address[:2]
        self.base_url = f"http://{host}:{port}"

    def shutdown(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)


def start_mock_engine(engine: str = "adk", **overrides) -> MockEngineAPI:
    """Convenience factory mirroring the stub-server fixture style."""
    return MockEngineAPI(engine, **overrides)
