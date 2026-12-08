# claudio-benchmark

Benchmark suite for comparing agent engines (**adk**, **claude_code**,
**opencode**) against the open-source agent benchmarks listed in the
normative spec [`docs/agent_benchmarks.md`](docs/agent_benchmarks.md).

## Layout

```
docs/agent_benchmarks.md   normative benchmark spec (10 benchmark suites)
config/engines.json        engine declarations + Claudio Agent API endpoints
bench/                     suite code (client, config, results, runner)
run_benchmarks.sh          top-level runner
results/<benchmark>/<engine>.json   one JSON artifact per benchmark per engine
tests/test_engines.py      offline unit tests (stubbed HTTP server)
```

## Engines and endpoints

`config/engines.json` declares each engine's Claudio Agent API settings:
`base_url`, `api_endpoint` (run endpoint), `probe_path` (identity endpoint
returning `{"engine": "<name>"}`), and `timeout_seconds`.

## Engine identity probe

Before any benchmark runs, `bench.engine_client.EngineClient.probe()` queries
the engine's probe endpoint and verifies the responding identity matches the
requested engine. It fails loudly:

- `EngineMismatchError` — endpoint answers as a different engine.
- `EngineUnreachableError` — endpoint down, HTTP error, or non-JSON reply.

`run_benchmark()` always probes first, so benchmarks can never be dispatched
to a mislabeled endpoint.

## Running

```bash
pip install -r requirements.txt   # pytest only; runtime is stdlib-only
./run_benchmarks.sh                       # probe all engines, write artifacts
./run_benchmarks.sh --engine claude_code  # single engine
./run_benchmarks.sh --benchmark swe_bench # single benchmark
```

The runner creates `results/<benchmark_id>/<engine>.json` for every
benchmark/engine pair. Per-benchmark harness wiring is the next milestone;
artifacts currently record the verified probe outcome with status `pending`.

## Tests

Fully offline — a stubbed `http.server` on an ephemeral localhost port stands
in for the Claudio Agent API:

```bash
python3 -m pytest tests/test_engines.py -q
```
