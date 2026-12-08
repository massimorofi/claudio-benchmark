"""Offline mock of the Claudio Agent API used by the benchmark tests.

The implementation lives in :mod:`bench.mock_agent_api` (the pipeline also
uses it to stand up engine endpoints); this module re-exports it so the
tests keep their original import surface.
"""

from __future__ import annotations

from bench.mock_agent_api import (  # noqa: F401
    MockEngineAPI,
    start_mock_engine,
)

__all__ = ["MockEngineAPI", "start_mock_engine"]
