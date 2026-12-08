"""Offline unit tests for the engine client, config, and results layout.

All HTTP interactions use a stubbed ``http.server`` bound to 127.0.0.1 on an
ephemeral port — no network access and no real Claudio Agent API required.
"""

from __future__ import annotations

import atexit
import json
import shutil
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO_ROOT))

# Keep the worktree clean across test runs (no .gitignore is available in this
# repo, and the evidence gate re-runs pytest and then checks `git status`).
# 1) Suppress bytecode for everything imported *after* this line (the bench
#    package below).
sys.dont_write_bytecode = True
# 2) pytest's assertion-rewrite hook writes this test module's own rewritten
#    .pyc *before* the module body executes, so (1) cannot cover it. Remove any
#    __pycache__ directories the run produced when the interpreter exits; git
#    never tracks the empty dirs, so `git status --porcelain` stays empty.
for _cache_dir in (_REPO_ROOT / "tests" / "__pycache__", _REPO_ROOT / "bench" / "__pycache__"):
    atexit.register(shutil.rmtree, _cache_dir, ignore_errors=True)

from bench import results  # noqa: E402
from bench.config import (  # noqa: E402
    REQUIRED_ENGINES,
    ConfigError,
    benchmark_ids,
    engine_names,
    load_config,
)
from bench.engine_client import (  # noqa: E402
    EngineClient,
    EngineMismatchError,
    EngineUnreachableError,
)


class StubAgentAPIHandler(BaseHTTPRequestHandler):
    """Minimal stub of the Claudio Agent API.

    Class attributes are configured per test:
      ``engine``        identity reported by GET /v1/engine (None => omit field)
      ``raw_body``      if set, returned verbatim instead of JSON
      ``probe_status``  HTTP status for the probe endpoint
    """

    engine = "adk"
    raw_body: bytes | None = None
    probe_status = 200
    requests: list[tuple[str, str]] = []

    def log_message(self, *args):  # silence test output
        pass

    def _send(self, status: int, body: bytes, content_type: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        type(self).requests.append(("GET", self.path))
        if self.path == "/v1/engine":
            if self.raw_body is not None:
                self._send(self.probe_status, self.raw_body)
                return
            if self.probe_status != 200:
                self._send(self.probe_status, b'{"error": "boom"}')
                return
            if self.engine is None:
                self._send(200, json.dumps({"status": "ok"}).encode())
            else:
                self._send(200, json.dumps({"engine": self.engine, "version": "stub"}).encode())
        else:
            self._send(404, b'{"error": "not found"}')

    def do_POST(self) -> None:
        type(self).requests.append(("POST", self.path))
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length) or b"{}")
        self._send(200, json.dumps({"ok": True, "echo": payload}).encode())


@pytest.fixture
def stub_server():
    """Start a stubbed Claudio Agent API on an ephemeral localhost port."""
    servers: list[ThreadingHTTPServer] = []

    def start(engine: str = "adk", **overrides) -> str:
        StubAgentAPIHandler.requests.clear()
        handler = type("BoundStub", (StubAgentAPIHandler,), dict(overrides))
        handler.engine = engine
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        servers.append(server)
        host, port = server.server_address[:2]
        return f"http://{host}:{port}"

    yield start

    for server in servers:
        server.shutdown()
        server.server_close()


def _closed_port_url() -> str:
    """Return a URL on a port that is not listening."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return f"http://127.0.0.1:{port}"


# -- probe: identity verification ------------------------------------------


def test_probe_matching_engine_returns_identity(stub_server):
    base = stub_server(engine="claude_code")
    client = EngineClient("claude_code", base)
    assert client.probe() == "claude_code"


def test_probe_mismatch_raises_clear_error(stub_server):
    """A stub responding as a *different* engine must fail loudly."""
    base = stub_server(engine="opencode")
    client = EngineClient("adk", base)
    with pytest.raises(EngineMismatchError) as excinfo:
        client.probe()
    message = str(excinfo.value)
    assert "adk" in message
    assert "opencode" in message
    assert "mismatch" in message.lower()


def test_probe_mismatch_blocks_benchmark_run(stub_server):
    """run_benchmark must probe first and never POST to a mismatched engine."""
    base = stub_server(engine="opencode")
    client = EngineClient("claude_code", base)
    with pytest.raises(EngineMismatchError):
        client.run_benchmark("swe_bench")
    assert [method for method, _ in StubAgentAPIHandler.requests if method == "POST"] == []


def test_probe_unreachable_endpoint_raises(stub_server):
    client = EngineClient("adk", _closed_port_url(), timeout=2.0)
    with pytest.raises(EngineUnreachableError) as excinfo:
        client.probe()
    assert "unreachable" in str(excinfo.value).lower()


def test_probe_http_error_raises_unreachable(stub_server):
    base = stub_server(engine="adk", probe_status=503)
    client = EngineClient("adk", base)
    with pytest.raises(EngineUnreachableError) as excinfo:
        client.probe()
    assert "503" in str(excinfo.value)


def test_probe_non_json_response_raises_unreachable(stub_server):
    base = stub_server(engine="adk", raw_body=b"<html>not json</html>")
    client = EngineClient("adk", base)
    with pytest.raises(EngineUnreachableError):
        client.probe()


def test_probe_missing_engine_field_raises_unreachable(stub_server):
    base = stub_server(engine=None)
    client = EngineClient("adk", base)
    with pytest.raises(EngineUnreachableError) as excinfo:
        client.probe()
    assert "engine" in str(excinfo.value)


def test_probe_identity_comparison_is_lenient(stub_server):
    """Whitespace/case/underscore-vs-hyphen differences are the same engine."""
    base = stub_server(engine="Claude-Code")
    client = EngineClient("claude_code", base)
    assert client.probe() == "Claude-Code"


# -- run_benchmark: probe happens before any benchmark runs -----------------


def test_run_benchmark_probes_before_posting(stub_server):
    base = stub_server(engine="adk")
    client = EngineClient("adk", base)
    response = client.run_benchmark("swe_bench", payload={"task": "demo"})
    methods = [method for method, _ in StubAgentAPIHandler.requests]
    assert methods[0] == "GET"  # probe first
    assert "POST" in methods
    assert response["ok"] is True
    assert response["echo"]["benchmark"] == "swe_bench"
    assert response["echo"]["task"] == "demo"


# -- config -----------------------------------------------------------------


def test_config_declares_three_engines_with_endpoints():
    cfg = load_config()
    assert set(engine_names(cfg)) >= set(REQUIRED_ENGINES)
    for name in REQUIRED_ENGINES:
        engine = cfg["engines"][name]
        assert engine["base_url"].startswith(("http://", "https://"))
        assert engine["api_endpoint"].startswith("/")
        assert engine["probe_path"].startswith("/")


def test_config_benchmarks_match_spec():
    cfg = load_config()
    ids = benchmark_ids(cfg)
    assert "swe_bench" in ids and "terminal_bench" in ids
    assert len(ids) >= 10  # spec lists 10 benchmark entries


def test_client_from_config_uses_declared_endpoints():
    cfg = load_config()
    client = EngineClient.from_config(cfg, "opencode")
    assert client.engine == "opencode"
    assert client.probe_url == cfg["engines"]["opencode"]["base_url"] + "/v1/engine"


def test_load_config_rejects_missing_file(tmp_path):
    with pytest.raises(ConfigError):
        load_config(tmp_path / "nope.json")


def test_load_config_rejects_missing_engine(tmp_path):
    bad = tmp_path / "cfg.json"
    bad.write_text(json.dumps({"engines": {"adk": {"base_url": "http://x", "api_endpoint": "/r", "probe_path": "/p"}}, "benchmarks": [{"id": "b"}], "results_dir": "results"}))
    with pytest.raises(ConfigError):
        load_config(bad)


# -- results layout ----------------------------------------------------------


def test_artifact_path_layout(tmp_path):
    path = results.artifact_path(tmp_path, "swe_bench", "claude_code")
    assert path == tmp_path / "swe_bench" / "claude_code.json"


def test_ensure_layout_and_roundtrip(tmp_path):
    root = results.ensure_layout(tmp_path / "results", ["swe_bench", "bfcl"], ["adk"])
    assert (root / "swe_bench").is_dir() and (root / "bfcl").is_dir()
    artifact = results.artifact_path(root, "bfcl", "adk")
    results.write_artifact(artifact, {"benchmark": "bfcl", "engine": "adk", "status": "pending"})
    assert results.read_artifact(artifact) == {
        "benchmark": "bfcl",
        "engine": "adk",
        "status": "pending",
    }
