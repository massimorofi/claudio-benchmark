# claudio-benchmark

Benchmark suite for comparing agent engines (**adk**, **claude_code**,
**opencode**) against the open-source agent benchmarks listed in the
normative spec [`docs/agent_benchmarks.md`](docs/agent_benchmarks.md).

## Layout

```
docs/agent_benchmarks.md   normative benchmark spec (10 benchmark suites)
config/engines.json        engine declarations + Claudio Agent API endpoints
bench/                     suite code (client, config, results, runner, report)
bench/mock_agent_api.py    bundled mock Claudio Agent API (endpoint provider)
bench/verify_report.py     output verification (results/ + report.html)
run_benchmarks.sh          top-level pipeline (endpoints → suite → report → verify)
results/<benchmark>/<engine>.json   one JSON artifact per benchmark per engine
report.html                self-contained HTML report generated from results/
tests/                     offline test suite (mock Claudio Agent API, no network)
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

## Running the full pipeline

```bash
pip install -r requirements.txt   # pytest only; runtime is stdlib-only
bash run_benchmarks.sh            # endpoints → benchmarks → report → verify
```

`run_benchmarks.sh` executes four steps and exits non-zero if any fails:

1. **Engine endpoints** — for every engine in `config/engines.json` the
   pipeline *connects* to an already-reachable Claudio Agent API endpoint,
   or *starts* the bundled mock endpoint (`bench/mock_agent_api serve`) on
   the configured port when none is up. A live endpoint that answers as the
   wrong engine is a hard error — the pipeline refuses to run rather than
   benchmark a mislabeled endpoint.
2. **Benchmark suite** — every benchmark module (`efficiency`, `speed`,
   `reasoning`, `intelligence`, `autonomy`, `resiliency`) runs against every
   engine through its verified API endpoint, writing one normalized JSON
   artifact per pair under `results/<benchmark>/<engine>.json`.
3. **Report** — `python3 -m bench.report` renders the self-contained
   `report.html` (summary tab + one tab per benchmark with per-engine
   results, head-to-head comparison, *What this measures* and *Improvement
   suggestions* sections).
4. **Verification** — `python3 -I bench/verify_report.py report.html
   results/` confirms `results/` carries one `ok` artifact per benchmark per
   engine and that `report.html` contains every benchmark tab, all three
   engine names and both required sections per tab.

Single-engine / single-benchmark runs pass flags through to the runner
(the report then covers whatever is in `results/`):

```bash
./run_benchmarks.sh --engine claude_code   # one engine
./run_benchmarks.sh --benchmark speed      # one benchmark module
```

The mock endpoints started by step 1 are shut down when the script exits;
to keep them up for manual iteration, run
`python3 -m bench.mock_agent_api serve` yourself.

### Reproducibility

The pipeline is idempotent: re-running `bash run_benchmarks.sh` on an
unchanged tree leaves `results/` and `report.html` byte-identical, so the
worktree stays clean. This is achieved by (a) the mock reporting a
deterministic per-task `latency_ms` that the speed benchmark prefers over
jittery client-side wall-clock measurement, (b) `bench.results.write_artifact`
keeping the recorded `started_at`/`finished_at`/`duration_seconds` when the
measured content is unchanged, and (c) the report deriving its *generated*
stamp from the artifacts' `finished_at` instead of the clock.

## Tests

Fully offline — the bundled mock Claudio Agent API (`bench/mock_agent_api`,
re-exported through `tests/mocks`) on ephemeral localhost ports stands in
for the engine endpoints:

```bash
python3 -m pytest tests/ -q
```
