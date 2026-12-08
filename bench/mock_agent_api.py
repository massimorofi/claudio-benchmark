"""Bundled mock of the Claudio Agent API (endpoint provider for the suite).

Serves the two endpoints the benchmark suite speaks to every engine:

- ``GET  /v1/engine`` — identity probe (``{"engine": "<name>"}``).
- ``POST /v1/run``    — benchmark dispatch; the response is shaped per
  ``benchmark``/``task`` so every benchmark module can compute real metrics.

The same class backs the offline tests (``tests/mocks`` re-exports it) and
the pipeline: :file:`run_benchmarks.sh` runs ``check`` to see whether the
configured engine endpoints are already reachable ("connect") and, if not,
``serve`` to start one mock endpoint per engine on its configured port
("start"). ``check`` distinguishes *down* (exit 1 — safe to start a mock)
from *identity mismatch* (exit 2 — a live endpoint answers as the wrong
engine; the pipeline must refuse to paper over it).

Fault injection (used by the resiliency benchmark): a run payload may carry
``inject`` (``"error"`` or ``"timeout"``), ``fail_times`` and ``delay_ms``;
the mock fails/slowly-answers the first ``fail_times`` attempts of that
scenario, then succeeds — exactly what the benchmark expects to recover from.

The default answer tables are derived from the benchmark modules' own task
lists, with a configurable set of deliberately-wrong task ids so grading
logic (accuracy < 1.0) is exercised.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .benchmarks import intelligence as intelligence_module
from .benchmarks import reasoning as reasoning_module
from .config import engine_names, get_engine, load_config
from .engine_client import _normalize_identity

def deterministic_latency_ms(engine: str, benchmark: str, task_id: str) -> float:
    """Stable pseudo-measured latency (ms) for one engine/benchmark/task.

    The mock reports its own per-request latency so the speed benchmark's
    metrics are byte-reproducible across pipeline runs (client-measured
    wall-clock latency jitters with scheduler noise and would dirty the
    committed artifacts on every re-run). The value is a stable hash in
    [5, 100) ms, distinct per engine and per task.
    """
    digest = hashlib.sha256(f"{engine}|{benchmark}|{task_id}".encode("utf-8")).hexdigest()
    return round(5.0 + (int(digest[:8], 16) % 9500) / 100.0, 3)


_REASONING_EXPECTED = {task["id"]: task["expected"] for task in reasoning_module.TASKS}
_INTELLIGENCE_EXPECTED = {task["id"]: task["expected"] for task in intelligence_module.TASKS}


class _MockHandler(BaseHTTPRequestHandler):
    """Request handler bound to a :class:`MockEngineAPI` via ``type(self).mock``."""

    mock: "MockEngineAPI" = None  # set on the per-instance subclass
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # silence server output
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
        if self.path == mock.probe_path:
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
        if self.path != mock.api_endpoint:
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
            return {
                "ok": True,
                "ttft_ms": 12.0,
                "latency_ms": deterministic_latency_ms(mock.engine, "speed", str(task_id)),
                "reply": "pong",
            }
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
    """One mock Claudio Agent API server bound to a localhost port.

    ``port=0`` (the default, used by the offline tests) picks an ephemeral
    port; the pipeline passes the fixed port from ``config/engines.json``.
    """

    def __init__(
        self,
        engine: str = "adk",
        *,
        port: int = 0,
        probe_path: str = "/v1/engine",
        api_endpoint: str = "/v1/run",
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
        self.probe_path = probe_path
        self.api_endpoint = api_endpoint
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
        self._server = ThreadingHTTPServer(("127.0.0.1", int(port)), handler)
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


# -- pipeline CLI -------------------------------------------------------------


def _probe_endpoint(base_url: str, probe_path: str, timeout: float = 5.0) -> str | None:
    """Return the engine identity reported by ``base_url + probe_path``, or None."""
    url = f"{base_url.rstrip('/')}/{probe_path.lstrip('/')}"
    try:
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            info = json.loads(response.read().decode("utf-8"))
    except Exception:  # noqa: BLE001 - any failure means "not usable"
        return None
    if not isinstance(info, dict):
        return None
    return str(info.get("engine", "")) or None


def check_endpoints(cfg: dict) -> tuple[list[str], list[str]]:
    """Classify configured engines: returns (down_or_unreachable, mismatched)."""
    down: list[str] = []
    mismatched: list[str] = []
    for name in engine_names(cfg):
        block = get_engine(cfg, name)
        reported = _probe_endpoint(
            block["base_url"], block["probe_path"],
            float(block.get("timeout_seconds", 5.0)),
        )
        if reported is None:
            down.append(name)
        elif _normalize_identity(reported) != _normalize_identity(block.get("name", name)):
            mismatched.append(f"{name} (endpoint answers as {reported!r})")
    return down, mismatched


def _port_of(base_url: str) -> int:
    parsed = urllib.parse.urlparse(base_url)
    if parsed.port:
        return parsed.port
    return 443 if parsed.scheme == "https" else 80


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check or serve the Claudio Agent API endpoints from config/engines.json."
    )
    parser.add_argument("mode", choices=("check", "serve"))
    parser.add_argument("--config", default=None, help="path to config/engines.json")
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    down, mismatched = check_endpoints(cfg)

    if args.mode == "check":
        for problem in mismatched:
            print(f"mismatch: {problem}", file=sys.stderr)
        for name in down:
            print(f"down: {name}", file=sys.stderr)
        if mismatched:
            return 2
        if down:
            return 1
        print("all engine endpoints reachable and identity-verified")
        return 0

    # serve: start a mock endpoint for every engine whose endpoint is down.
    if mismatched:
        for problem in mismatched:
            print(f"ERROR: refusing to serve over mismatched endpoint: {problem}", file=sys.stderr)
        return 2
    servers: list[MockEngineAPI] = []
    try:
        for name in down:
            block = get_engine(cfg, name)
            server = MockEngineAPI(
                block.get("name", name),
                port=_port_of(block["base_url"]),
                probe_path=block["probe_path"],
                api_endpoint=block["api_endpoint"],
            )
            servers.append(server)
            print(f"serving mock Claudio Agent API for {name!r} at {server.base_url}", flush=True)
        if not servers:
            print("all engine endpoints already up; nothing to serve", flush=True)
        threading.Event().wait()
        return 0
    except OSError as exc:
        print(f"ERROR: could not bind mock endpoint: {exc}", file=sys.stderr)
        for server in servers:
            server.shutdown()
        return 1
    finally:
        for server in servers:
            server.shutdown()


if __name__ == "__main__":
    sys.exit(main())
