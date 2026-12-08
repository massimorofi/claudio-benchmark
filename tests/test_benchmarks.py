"""Offline unit tests for every benchmark module and the suite runner.

All HTTP interactions go through a mock Claudio Agent API (``tests/mocks``)
bound to 127.0.0.1 on ephemeral ports — no network access and no real engine
required. The tests exercise each benchmark module end-to-end (probe → run →
grade → normalized artifact) and verify the runner writes exactly one artifact
per benchmark per engine (count = benchmarks × 3).
"""

from __future__ import annotations

import atexit
import json
import shutil
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(_REPO_ROOT))
sys.path.insert(0, str(_TESTS_DIR))

# Keep the worktree clean across test runs (no .gitignore is available in this
# repo, and the evidence gate re-runs pytest and then checks `git status`).
# 1) Suppress bytecode for everything imported *after* this line.
sys.dont_write_bytecode = True
# 2) pytest's assertion-rewrite hook writes this test module's own rewritten
#    .pyc *before* the module body executes, so (1) cannot cover it. Remove any
#    __pycache__ directories the run produced when the interpreter exits; git
#    never tracks the empty dirs, so `git status --porcelain` stays empty.
for _cache_dir in (
    _TESTS_DIR / "__pycache__",
    _TESTS_DIR / "mocks" / "__pycache__",
    _REPO_ROOT / "bench" / "__pycache__",
    _REPO_ROOT / "bench" / "benchmarks" / "__pycache__",
):
    atexit.register(shutil.rmtree, _cache_dir, ignore_errors=True)

from bench import runner  # noqa: E402
from bench.benchmarks import BENCHMARK_IDS, get_benchmark, get_benchmarks  # noqa: E402
from bench.benchmarks.base import validate_result  # noqa: E402
from bench.engine_client import EngineClient, EngineMismatchError  # noqa: E402
from mocks import MockEngineAPI  # noqa: E402

REQUIRED_CAPABILITIES = {
    "efficiency",
    "speed",
    "reasoning",
    "intelligence",
    "autonomy",
    "resiliency",
}


@pytest.fixture
def mock_engine():
    """Start mock Claudio Agent APIs; shut them all down after the test."""
    apis: list[MockEngineAPI] = []

    def start(engine: str = "adk", **overrides) -> MockEngineAPI:
        api = MockEngineAPI(engine, **overrides)
        apis.append(api)
        return api

    yield start

    for api in apis:
        api.shutdown()


def _client(api: MockEngineAPI, engine: str = "adk") -> EngineClient:
    return EngineClient(engine, api.base_url, timeout=5.0)


def _write_config(tmp_path: Path, urls: dict[str, str]) -> Path:
    cfg = {
        "results_dir": str(tmp_path / "results"),
        "spec": "docs/agent_benchmarks.md",
        "engines": {
            name: {
                "name": name,
                "base_url": url,
                "api_endpoint": "/v1/run",
                "probe_path": "/v1/engine",
                "timeout_seconds": 5.0,
            }
            for name, url in urls.items()
        },
        "benchmarks": [{"id": bid} for bid in BENCHMARK_IDS],
    }
    path = tmp_path / "engines.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    return path


# -- registry ---------------------------------------------------------------


def test_registry_covers_required_capabilities():
    assert REQUIRED_CAPABILITIES <= set(BENCHMARK_IDS)
    assert len(set(BENCHMARK_IDS)) == len(BENCHMARK_IDS)  # no duplicate ids


def test_every_registered_benchmark_has_interface():
    for bench in get_benchmarks():
        assert bench.id and bench.title and bench.description
        assert callable(getattr(bench, "run", None))
        assert callable(getattr(bench, "execute", None))


# -- every benchmark module against the mock endpoint ------------------------


@pytest.mark.parametrize("benchmark_id", BENCHMARK_IDS)
def test_benchmark_emits_normalized_schema(mock_engine, benchmark_id):
    api = mock_engine("adk")
    result = get_benchmark(benchmark_id).run(_client(api))
    validate_result(result)  # raises AssertionError-free only if schema holds
    assert result["benchmark"] == benchmark_id
    assert result["engine"] == "adk"
    assert result["engine_identity_verified"] == "adk"
    assert result["api_endpoint"].endswith("/v1/run")
    assert result["status"] == "ok"
    assert result["metrics"], "successful benchmark must report metrics"
    assert result["raw_scores"], "successful benchmark must report raw scores"
    assert result["started_at"] <= result["finished_at"]
    assert result["duration_seconds"] >= 0.0


@pytest.mark.parametrize("benchmark_id", BENCHMARK_IDS)
def test_benchmark_probes_engine_before_any_run_request(mock_engine, benchmark_id):
    """Identity verification is never bypassed: probe first, POST only after."""
    api = mock_engine("adk")
    get_benchmark(benchmark_id).run(_client(api))
    assert api.requests[0] == ("GET", "/v1/engine")
    assert any(method == "POST" for method, _ in api.requests)
    assert all(path == "/v1/run" for method, path in api.requests if method == "POST")


@pytest.mark.parametrize("benchmark_id", BENCHMARK_IDS)
def test_benchmark_refuses_mismatched_endpoint(mock_engine, benchmark_id):
    """An endpoint answering as a different engine must block every benchmark."""
    api = mock_engine("adk", reported_engine="opencode")
    client = EngineClient("adk", api.base_url, timeout=5.0)
    with pytest.raises(EngineMismatchError):
        get_benchmark(benchmark_id).run(client)
    assert [method for method, _ in api.requests if method == "POST"] == []


# -- per-benchmark scoring semantics ------------------------------------------


def test_efficiency_tokens_and_cost(mock_engine):
    api = mock_engine("adk")
    result = get_benchmark("efficiency").run(_client(api))
    metrics = result["metrics"]
    assert metrics["tasks"] == 3
    assert metrics["total_tokens"] == metrics["prompt_tokens"] + metrics["completion_tokens"]
    assert metrics["total_tokens"] > 0
    assert metrics["mean_tokens_per_task"] > 0
    assert metrics["total_cost_usd"] > 0
    assert metrics["cost_per_task_usd"] == pytest.approx(metrics["total_cost_usd"] / 3, rel=1e-3)
    assert set(result["raw_scores"]) == {"e_summary", "e_translate", "e_code"}


def test_speed_latency_and_ttft(mock_engine):
    api = mock_engine("adk")
    result = get_benchmark("speed").run(_client(api))
    metrics = result["metrics"]
    assert metrics["requests"] == 5
    assert metrics["mean_latency_ms"] > 0
    assert metrics["min_latency_ms"] <= metrics["mean_latency_ms"] <= metrics["max_latency_ms"]
    assert metrics["mean_ttft_ms"] == pytest.approx(12.0)  # mock-reported TTFT
    assert metrics["total_duration_s"] > 0
    assert len(result["raw_scores"]["latencies_ms"]) == 5
    assert len(result["raw_scores"]["ttft_ms"]) == 5


def test_speed_metrics_are_reproducible_across_runs(mock_engine):
    """The pipeline must be re-runnable without changing committed results.

    The mock reports a deterministic per-task latency, so two runs of the
    speed benchmark produce identical metrics/raw_scores; only the
    wall-clock bookkeeping fields may differ.
    """
    api = mock_engine("adk")
    first = get_benchmark("speed").run(_client(api))
    second = get_benchmark("speed").run(_client(api))
    volatile = {"started_at", "finished_at", "duration_seconds"}
    assert {k: v for k, v in first.items() if k not in volatile} == \
        {k: v for k, v in second.items() if k not in volatile}


def test_write_artifact_keeps_recorded_timestamps_when_results_match(tmp_path):
    """Re-writing identical results must not bump the recorded timestamps."""
    from bench.results import read_artifact, write_artifact

    path = tmp_path / "speed" / "adk.json"
    base = {
        "benchmark": "speed",
        "engine": "adk",
        "metrics": {"mean_latency_ms": 42.0},
        "started_at": "2026-01-01T00:00:00+00:00",
        "finished_at": "2026-01-01T00:00:01+00:00",
        "duration_seconds": 1.0,
    }
    write_artifact(path, base)
    later = dict(base, started_at="2026-02-02T00:00:00+00:00",
                 finished_at="2026-02-02T00:00:09+00:00", duration_seconds=9.0)
    write_artifact(path, later)
    on_disk = read_artifact(path)
    assert on_disk["started_at"] == base["started_at"], "identical results must not rewrite timestamps"

    changed = dict(base, metrics={"mean_latency_ms": 43.0})
    write_artifact(path, changed)
    assert read_artifact(path)["metrics"] == changed["metrics"], "changed results must be rewritten"


def test_reasoning_grades_puzzle_answers(mock_engine):
    api = mock_engine("adk")  # mock answers r_seq wrong by default
    result = get_benchmark("reasoning").run(_client(api))
    metrics = result["metrics"]
    assert metrics["questions"] == 4
    assert metrics["correct"] == 3
    assert metrics["accuracy"] == pytest.approx(0.75)
    assert result["raw_scores"]["r_seq"]["correct"] is False
    assert result["raw_scores"]["r_arith"]["correct"] is True


def test_intelligence_grades_tasks(mock_engine):
    api = mock_engine("adk")  # mock fails i_reverse by default
    result = get_benchmark("intelligence").run(_client(api))
    metrics = result["metrics"]
    assert metrics["tasks"] == 5
    assert metrics["passed"] == 4
    assert metrics["score"] == pytest.approx(0.8)
    assert result["raw_scores"]["i_reverse"]["passed"] is False
    assert result["raw_scores"]["i_json"]["passed"] is True


def test_autonomy_full_completion(mock_engine):
    api = mock_engine("adk")
    result = get_benchmark("autonomy").run(_client(api))
    metrics = result["metrics"]
    assert metrics["step_completion_ratio"] == pytest.approx(1.0)
    assert metrics["interventions"] == 0
    assert metrics["autonomy_score"] == pytest.approx(1.0)


def test_autonomy_detects_shortfall_and_interventions(mock_engine):
    api = mock_engine("adk", autonomy_shortfall=1, autonomy_interventions=1)
    result = get_benchmark("autonomy").run(_client(api))
    metrics = result["metrics"]
    assert metrics["step_completion_ratio"] < 1.0
    assert metrics["interventions"] == 3
    assert metrics["autonomy_score"] == pytest.approx(0.0)


def test_resiliency_recovers_from_injected_errors_and_timeouts(mock_engine):
    api = mock_engine("adk")
    client = _client(api)
    original_timeout = client.timeout
    result = get_benchmark("resiliency").run(client)
    assert client.timeout == original_timeout  # temporarily lowered, then restored
    metrics = result["metrics"]
    assert metrics["scenarios"] == 3
    assert metrics["injected_failures"] == 4  # 1 + 2 + 1
    assert metrics["recovered"] == 3
    assert metrics["recovery_rate"] == pytest.approx(1.0)
    raw = result["raw_scores"]
    assert raw["http_500_once"] == {
        "injected": "error", "fail_times": 1, "attempts": 2, "recovered": True,
    }
    assert raw["http_500_twice"]["attempts"] == 3
    assert raw["slow_response"]["recovered"] is True
    assert raw["slow_response"]["attempts"] == 2


def test_resiliency_reports_unrecovered_scenarios(mock_engine):
    api = mock_engine("adk", fail_all_runs=True)
    result = get_benchmark("resiliency").run(_client(api))
    metrics = result["metrics"]
    assert metrics["recovered"] == 0
    assert metrics["recovery_rate"] == pytest.approx(0.0)
    assert all(entry["recovered"] is False for entry in result["raw_scores"].values())


# -- schema validator ----------------------------------------------------------


def _good_artifact() -> dict:
    return {
        "schema_version": "1.0",
        "benchmark": "demo",
        "title": "Demo",
        "engine": "adk",
        "engine_identity_verified": "adk",
        "api_endpoint": "http://x/v1/run",
        "spec": "docs/agent_benchmarks.md",
        "status": "ok",
        "started_at": "2026-01-01T00:00:00+00:00",
        "finished_at": "2026-01-01T00:00:01+00:00",
        "duration_seconds": 1.0,
        "metrics": {"score": 1.0},
        "raw_scores": {"task": {"passed": True}},
    }


def test_validate_result_accepts_normalized_artifact():
    validate_result(_good_artifact())


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.pop("benchmark"),
        lambda d: d.update(status="weird"),
        lambda d: d.update(metrics={"x": "not-a-number"}),
        lambda d: d.update(metrics={"x": True}),
        lambda d: d.update(raw_scores=[]),
        lambda d: d.update(started_at="yesterday"),
        lambda d: d.update(duration_seconds="slow"),
        lambda d: d.update(status="ok", metrics={}),
    ],
)
def test_validate_result_rejects_bad_artifacts(mutate):
    artifact = _good_artifact()
    mutate(artifact)
    with pytest.raises(ValueError):
        validate_result(artifact)


# -- runner: benchmarks × engines artifacts ------------------------------------


def test_runner_writes_one_artifact_per_benchmark_per_engine(tmp_path, mock_engine):
    urls = {name: mock_engine(name).base_url for name in ("adk", "claude_code", "opencode")}
    cfg_path = _write_config(tmp_path, urls)
    rc = runner.run(cfg_path)
    assert rc == 0
    results_root = tmp_path / "results"
    artifacts = sorted(results_root.rglob("*.json"))
    expected = {
        results_root / bench_id / f"{engine}.json"
        for bench_id in BENCHMARK_IDS
        for engine in urls
    }
    assert len(artifacts) == len(BENCHMARK_IDS) * 3  # benchmarks × engines
    assert {path for path in artifacts} == expected
    for path in artifacts:
        data = json.loads(path.read_text(encoding="utf-8"))
        validate_result(data)
        assert data["benchmark"] == path.parent.name
        assert data["engine"] == path.stem == data["engine_identity_verified"]
        assert data["status"] == "ok"


def test_runner_aborts_engine_on_identity_mismatch(tmp_path, mock_engine):
    liar = mock_engine("adk", reported_engine="someone_else")
    urls = {name: liar.base_url for name in ("adk", "claude_code", "opencode")}
    cfg_path = _write_config(tmp_path, urls)
    rc = runner.run(cfg_path)
    assert rc == 1
    assert list((tmp_path / "results").rglob("*.json")) == []
    assert [method for method, _ in liar.requests if method == "POST"] == []


def test_runner_writes_error_artifacts_when_runs_fail(tmp_path, mock_engine):
    urls = {name: mock_engine(name, fail_all_runs=True).base_url for name in ("adk", "claude_code", "opencode")}
    cfg_path = _write_config(tmp_path, urls)
    rc = runner.run(cfg_path)
    assert rc == 1
    artifacts = list((tmp_path / "results").rglob("*.json"))
    assert len(artifacts) == len(BENCHMARK_IDS) * 3  # invariant holds even on failure
    statuses = {json.loads(p.read_text(encoding="utf-8"))["status"] for p in artifacts}
    assert "error" in statuses
    for path in artifacts:
        validate_result(json.loads(path.read_text(encoding="utf-8")))


def test_runner_benchmark_filter(tmp_path, mock_engine):
    urls = {name: mock_engine(name).base_url for name in ("adk", "claude_code", "opencode")}
    cfg_path = _write_config(tmp_path, urls)
    rc = runner.run(cfg_path, benchmarks=["efficiency"])
    assert rc == 0
    artifacts = list((tmp_path / "results").rglob("*.json"))
    assert len(artifacts) == 3  # one benchmark × three engines
    assert {p.parent.name for p in artifacts} == {"efficiency"}


def test_runner_rejects_unknown_benchmark(tmp_path, mock_engine):
    urls = {name: mock_engine(name).base_url for name in ("adk", "claude_code", "opencode")}
    cfg_path = _write_config(tmp_path, urls)
    assert runner.run(cfg_path, benchmarks=["nope"]) == 2
