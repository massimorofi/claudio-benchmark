#!/usr/bin/env bash
# Top-level runner for the Claudio agent benchmark suite.
#
# Probes each configured engine (adk, claude_code, opencode) through its
# Claudio Agent API endpoint, verifies the responding engine identity, then
# writes one JSON result artifact per benchmark per engine under results/.
#
# Usage:
#   ./run_benchmarks.sh                       # all engines, all benchmarks
#   ./run_benchmarks.sh --engine claude_code  # one engine
#   ./run_benchmarks.sh --benchmark swe_bench # one benchmark
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"

if [[ ! -f config/engines.json ]]; then
  echo "ERROR: config/engines.json not found (run from the repo root)" >&2
  exit 2
fi

exec python3 -m bench.run_benchmarks "$@"
