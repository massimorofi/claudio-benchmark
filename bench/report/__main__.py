"""CLI entry point: ``python -m bench.report --results results --out report.html``."""

from __future__ import annotations

from .generator import main

raise SystemExit(main())
