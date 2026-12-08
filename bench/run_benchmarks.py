"""Benchmark suite runner (skeleton).

For every configured engine this:

1. **Probes the Claudio Agent API endpoint first** and verifies the responding
   engine identity matches the requested engine — any mismatch or unreachable
   endpoint aborts the run loudly (non-zero exit, clear message).
2. Walks the benchmark list from ``docs/agent_benchmarks.md`` and writes one
   JSON artifact per benchmark per engine under ``results/<benchmark>/<engine>.json``.

The concrete per-benchmark harness wiring (SWE-bench, BFCL, ...) is a TODO;
until an engine endpoint implements ``POST /v1/run`` the artifacts record the
verification outcome and a ``pending`` status.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

from .config import benchmark_ids, engine_names, get_engine, load_config
from .engine_client import EngineClient, EngineError
from .results import artifact_path, ensure_layout, write_artifact


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def run(
    config_path: str | Path | None = None,
    engines: list[str] | None = None,
    benchmarks: list[str] | None = None,
) -> int:
    cfg = load_config(config_path)
    results_dir = Path(cfg["results_dir"])
    selected_engines = engines or engine_names(cfg)
    selected_benchmarks = benchmarks or benchmark_ids(cfg)

    for name in selected_engines:
        get_engine(cfg, name)  # fail early on unknown engine names
    known = set(benchmark_ids(cfg))
    unknown = [b for b in selected_benchmarks if b not in known]
    if unknown:
        print(f"ERROR: unknown benchmark(s): {', '.join(unknown)}", file=sys.stderr)
        return 2

    ensure_layout(results_dir, selected_benchmarks, selected_engines)

    for name in selected_engines:
        client = EngineClient.from_config(cfg, name)
        print(f"[{name}] probing {client.probe_url} ...")
        try:
            identity = client.probe()
        except EngineError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        print(f"[{name}] verified engine identity: {identity!r}")
        for bench in selected_benchmarks:
            artifact = artifact_path(results_dir, bench, name)
            write_artifact(
                artifact,
                {
                    "benchmark": bench,
                    "engine": name,
                    "engine_identity_verified": identity,
                    "api_endpoint": client.api_url,
                    "status": "pending",
                    "note": "benchmark harness wiring is a TODO; engine probe passed",
                    "spec": cfg.get("spec", "docs/agent_benchmarks.md"),
                    "timestamp": _utc_now(),
                },
            )
            print(f"[{name}] wrote {artifact}")
    print("suite skeleton run complete: all engine probes passed")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the Claudio agent benchmark suite (skeleton).")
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
        help="run only this benchmark (repeatable; default: all configured)",
    )
    args = parser.parse_args(argv)
    return run(args.config, args.engines, args.benchmarks)


if __name__ == "__main__":
    sys.exit(main())
