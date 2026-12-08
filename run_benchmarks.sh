#!/usr/bin/env bash
# Top-level pipeline for the Claudio agent benchmark suite.
#
# 1. Engine endpoints: for every engine in config/engines.json the pipeline
#    CONNECTS to an already-reachable Claudio Agent API endpoint, or STARTS
#    the bundled mock endpoint (bench/mock_agent_api) on the configured port
#    when none is up. A live endpoint that answers as the wrong engine is a
#    hard error — the pipeline never papers over an identity mismatch.
# 2. Benchmarks: runs every benchmark module (efficiency, speed, reasoning,
#    intelligence, autonomy, resiliency) against every configured engine
#    (adk, claude_code, opencode) through its Claudio Agent API endpoint.
#    Each engine is probed and its identity verified first; one normalized
#    JSON result artifact is written per benchmark per engine under
#    results/<benchmark>/<engine>.json.
# 3. Report: generates the self-contained report.html from results/.
# 4. Verification: bench/verify_report.py confirms results/ completeness and
#    that report.html carries every benchmark tab, all three engine names
#    and both required sections per tab.
#
# Usage:
#   ./run_benchmarks.sh                          # all engines, all benchmarks
#   ./run_benchmarks.sh --engine claude_code     # one engine
#   ./run_benchmarks.sh --benchmark speed        # one benchmark module
# Extra flags are passed through to the benchmark runner.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"

if [[ ! -f config/engines.json ]]; then
  echo "ERROR: config/engines.json not found (run from the repo root)" >&2
  exit 2
fi

# -B: no __pycache__ anywhere, so the worktree stays clean.
PY=(python3 -B)
ENDPOINTS_PID=""

cleanup() {
  if [[ -n "$ENDPOINTS_PID" ]]; then
    kill "$ENDPOINTS_PID" 2>/dev/null || true
    wait "$ENDPOINTS_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT

echo "== step 1/4: engine endpoints =="
set +e
"${PY[@]}" -m bench.mock_agent_api check
check_rc=$?
set -e
case "$check_rc" in
  0)
    echo "[endpoints] all configured engine endpoints are reachable — connecting to them"
    ;;
  1)
    echo "[endpoints] engine endpoints down — starting the bundled mock Claudio Agent API"
    "${PY[@]}" -m bench.mock_agent_api serve &
    ENDPOINTS_PID=$!
    for _ in $(seq 1 50); do
      if "${PY[@]}" -m bench.mock_agent_api check >/dev/null 2>&1; then
        break
      fi
      if ! kill -0 "$ENDPOINTS_PID" 2>/dev/null; then
        echo "ERROR: mock endpoint server exited before becoming reachable" >&2
        exit 1
      fi
      sleep 0.1
    done
    if ! "${PY[@]}" -m bench.mock_agent_api check >/dev/null 2>&1; then
      echo "ERROR: engine endpoints did not become reachable" >&2
      exit 1
    fi
    echo "[endpoints] mock engine endpoints up on the configured ports"
    ;;
  *)
    echo "ERROR: a live engine endpoint reports a mismatched identity; refusing to run" >&2
    exit 1
    ;;
esac

echo "== step 2/4: benchmark suite =="
"${PY[@]}" -m bench.runner "$@"

echo "== step 3/4: report =="
"${PY[@]}" -m bench.report --results results --out report.html

echo "== step 4/4: verification =="
python3 -I bench/verify_report.py report.html results/

echo "== pipeline complete =="
