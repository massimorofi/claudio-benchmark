#!/usr/bin/env bash
# Top-level runner for the Claudio agent benchmark suite.
#
# Runs every benchmark module (efficiency, speed, reasoning, intelligence,
# autonomy, resiliency) against every configured engine (adk, claude_code,
# opencode) through its Claudio Agent API endpoint. Each engine is probed and
# its identity verified first; one normalized JSON result artifact is written
# per benchmark per engine under results/<benchmark>/<engine>.json.
#
# Usage:
#   ./run_benchmarks.sh                          # all engines, all benchmarks
#   ./run_benchmarks.sh --engine claude_code     # one engine
#   ./run_benchmarks.sh --benchmark efficiency   # one benchmark module
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"

if [[ ! -f config/engines.json ]]; then
  echo "ERROR: config/engines.json not found (run from the repo root)" >&2
  exit 2
fi

exec python3 -m bench.runner "$@"
