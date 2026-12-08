"""Benchmark suite runner: every benchmark × every configured engine.

For each engine declared in ``config/engines.json`` this:

1. **Probes the Claudio Agent API endpoint first** and verifies the responding
   engine identity matches the requested engine — a mismatch or unreachable
   endpoint aborts that engine loudly (non-zero exit) and no benchmark is ever
   dispatched to it.
2. Runs every benchmark module registered in :mod:`bench.benchmarks`
   (efficiency, speed, reasoning, intelligence, autonomy, resiliency) through
   the engine client — benchmarks never talk to the endpoint directly, so
   identity verification cannot be bypassed.
3. Writes one normalized JSON artifact per benchmark per engine under
   ``results/<benchmark_id>/<engine>.json`` (schema: benchmark id, engine,
   metrics, raw scores, timestamps — see :mod:`bench.benchmarks.base`).

If a benchmark fails mid-run (engine error, unscorable response) the runner
still writes an artifact for that pair with ``status: "error"`` so the
one-artifact-per-benchmark-per-engine invariant holds, and exits non-zero.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path
from typing import Any

from .benchmarks import get_benchmark, get_benchmarks
from .benchmarks.base import SPEC, validate_result
from .config import REPO_ROOT, engine_names, get_engine, load_config
from .engine_client import EngineClient, EngineError
from .results import artifact_path, ensure_layout, write_artifact


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _error_artifact(
    benchmark_id: str,
    title: str,
    engine: str,
    identity: str,
    api_url: str,
    exc: BaseException,
) -> dict[str, Any]:
    now = _utc_now()
    return {
        "schema_version": "1.0",
        "benchmark": benchmark_id,
        "title": title or benchmark_id,
        "engine": engine,
        "engine_identity_verified": identity,
        "api_endpoint": api_url,
        "spec": SPEC,
        "status": "error",
        "started_at": now,
        "finished_at": now,
        "duration_seconds": 0.0,
        "metrics": {},
        "raw_scores": {"error": str(exc), "error_type": type(exc).__name__},
    }


def run(
    config_path: str | Path | None = None,
    engines: list[str] | None = None,
    benchmarks: list[str] | None = None,
    results_dir: str | Path | None = None,
) -> int:
    cfg = load_config(config_path)
    root = Path(results_dir if results_dir is not None else cfg["results_dir"])
    if not root.is_absolute():
        root = REPO_ROOT / root

    selected_engines = engines or engine_names(cfg)
    for name in selected_engines:
        get_engine(cfg, name)  # fail early on unknown engine names

    modules = get_benchmarks()
    if benchmarks:
        unknown = [b for b in benchmarks if get_benchmark(b) is None]
        if unknown:
            print(f"ERROR: unknown benchmark(s): {', '.join(unknown)}", file=sys.stderr)
            return 2
        modules = [get_benchmark(b) for b in benchmarks]

    ensure_layout(root, [bench.id for bench in modules], selected_engines)

    failures = 0
    for name in selected_engines:
        client = EngineClient.from_config(cfg, name)
        print(f"[{name}] probing {client.probe_url} ...")
        try:
            identity = client.probe()
        except EngineError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            failures += 1
            continue
        print(f"[{name}] verified engine identity: {identity!r}")
        for bench in modules:
            try:
                result = bench.run(client)
            except Exception as exc:  # noqa: BLE001 - record, keep the suite going
                print(f"ERROR: [{name}] benchmark {bench.id!r} failed: {exc}", file=sys.stderr)
                result = _error_artifact(bench.id, bench.title, name, identity, client.api_url, exc)
                failures += 1
            validate_result(result)
            artifact = artifact_path(root, bench.id, name)
            write_artifact(artifact, result)
            print(f"[{name}] {bench.id}: status={result['status']} -> {artifact}")

    total = len(modules) * len(selected_engines)
    if failures:
        print(f"suite finished with {failures} failure(s); {total} artifact(s) attempted", file=sys.stderr)
        return 1
    print(f"suite complete: {total} artifact(s) written under {root}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run every benchmark module against every configured engine."
    )
    parser.add_argument("--config", default=None, help="path to config/engines.json")
    parser.add_argument(
        "--engine",
        action="append",
        dest="engines",
        metavar="NAME",
        help="run only this engine (repeatable; default: all configured)",
    )
    parser.add_argument(
        "--benchmark",
        action="append",
        dest="benchmarks",
        metavar="ID",
        help="run only this benchmark module id (repeatable; default: all registered)",
    )
    parser.add_argument(
        "--results-dir",
        default=None,
        metavar="DIR",
        help="override the results directory from the config",
    )
    args = parser.parse_args(argv)
    return run(args.config, args.engines, args.benchmarks, args.results_dir)


if __name__ == "__main__":
    sys.exit(main())
