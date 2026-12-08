#!/usr/bin/env python3
"""Verify the benchmark pipeline output: results/ completeness + report.html.

Usage::

    python3 -I bench/verify_report.py report.html results/

Checks (all must pass, exit 0; otherwise every problem is listed and the
script exits 1):

1. **results/** — every benchmark directory carries exactly one JSON
   artifact per engine (``adk``, ``claude_code``, ``opencode``); each
   artifact parses, agrees with its path (benchmark/engine fields), has
   ``status: "ok"`` and at least one metric.
2. **report.html** — exists and contains, for every benchmark found in
   results/: a tab button, a tab panel (``data-benchmark``), both required
   sections ("What this measures", "Improvement suggestions"), and all
   three engine names (display names ADK / Claude Code / Open Code plus
   per-engine result blocks). The report must not contain tabs for
   benchmarks absent from results/.

Standard library only and no imports from :mod:`bench`, so it runs under
``python3 -I`` (isolated mode) without touching the worktree.
"""

from __future__ import annotations

import json
import sys
from html.parser import HTMLParser
from pathlib import Path

ENGINES = ("adk", "claude_code", "opencode")
ENGINE_DISPLAY = {"adk": "ADK", "claude_code": "Claude Code", "opencode": "Open Code"}
REQUIRED_SECTIONS = ("What this measures", "Improvement suggestions")
_VOID_TAGS = {"meta", "br", "hr", "img", "input", "link", "area", "base", "col"}


def _tab_id(benchmark_id: str) -> str:
    """Must match ``bench.report.generator._tab_id``."""
    return "tab-" + "".join(c if c.isalnum() else "-" for c in benchmark_id)


def _engine_key(name: str) -> str:
    cleaned = str(name).strip().lower().replace(" ", "_").replace("-", "_")
    if cleaned in ("open_code", "opencode"):
        return "opencode"
    if cleaned in ("claudecode", "claude_code"):
        return "claude_code"
    if cleaned == "adk":
        return "adk"
    return cleaned


class TabParser(HTMLParser):
    """Collect per-benchmark tab panels from the rendered report.

    For every element carrying ``data-benchmark`` it records the inner text
    and every ``data-engine`` attribute seen inside the panel (engine result
    blocks and suggestion items).
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tabs: dict[str, dict] = {}
        self.has_summary = False
        self._current: str | None = None
        self._open_tag: str | None = None
        self._depth = 0
        self._open_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in _VOID_TAGS:
            return
        self._depth += 1
        a = dict(attrs)
        if "data-summary" in a:
            self.has_summary = True
        if self._current is None and "data-benchmark" in a:
            self._current = a["data-benchmark"]
            self._open_tag, self._open_depth = tag, self._depth
            self.tabs.setdefault(self._current, {"text": [], "engines": set()})
            return
        if self._current is not None and "data-engine" in a:
            self.tabs[self._current]["engines"].add(a["data-engine"])

    def handle_endtag(self, tag):
        if tag in _VOID_TAGS:
            return
        if (
            self._current is not None
            and tag == self._open_tag
            and self._depth == self._open_depth
        ):
            self._current = None
            self._open_tag = None
        self._depth -= 1

    def handle_data(self, data):
        if self._current is not None:
            self.tabs[self._current]["text"].append(data)


def check_results(results_dir: Path, problems: list[str]) -> set[str]:
    """Validate the results tree; return the set of benchmark ids found."""
    if not results_dir.is_dir():
        problems.append(f"results directory not found: {results_dir}")
        return set()
    benchmark_ids = set()
    for sub in sorted(p for p in results_dir.iterdir() if p.is_dir()):
        benchmark_ids.add(sub.name)
        found = {}
        for path in sorted(sub.glob("*.json")):
            key = _engine_key(path.stem)
            if key in found:
                problems.append(f"duplicate artifact for {sub.name}/{key}: {path}")
                continue
            found[key] = path
        for engine in ENGINES:
            if engine not in found:
                problems.append(f"missing artifact: {sub.name}/{engine}.json")
        for engine, path in found.items():
            if engine not in ENGINES:
                problems.append(f"unexpected engine artifact: {path}")
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                problems.append(f"unreadable artifact {path}: {exc}")
                continue
            if not isinstance(data, dict):
                problems.append(f"artifact {path} is not a JSON object")
                continue
            if str(data.get("benchmark", "")).strip() != sub.name:
                problems.append(
                    f"artifact {path}: benchmark field {data.get('benchmark')!r} "
                    f"does not match directory {sub.name!r}"
                )
            if _engine_key(data.get("engine", "")) != engine:
                problems.append(
                    f"artifact {path}: engine field {data.get('engine')!r} "
                    f"does not match file name {engine!r}"
                )
            if data.get("status") != "ok":
                problems.append(
                    f"artifact {path}: status is {data.get('status')!r}, expected 'ok'"
                )
            if not isinstance(data.get("metrics"), dict) or not data.get("metrics"):
                problems.append(f"artifact {path}: no metrics recorded")
    if not benchmark_ids:
        problems.append(f"no benchmark result directories found under {results_dir}")
    return benchmark_ids


def check_report(report_path: Path, benchmark_ids: set[str], problems: list[str]) -> None:
    """Validate report.html against the benchmark ids found in results/."""
    if not report_path.is_file():
        problems.append(f"report file not found: {report_path}")
        return
    html_text = report_path.read_text(encoding="utf-8")
    if not html_text.strip():
        problems.append(f"report file is empty: {report_path}")
        return

    parser = TabParser()
    parser.feed(html_text)

    if not parser.has_summary:
        problems.append("report has no summary section (data-summary)")

    tab_ids = set(parser.tabs)
    for benchmark in sorted(benchmark_ids - tab_ids):
        problems.append(f"report is missing the tab for benchmark {benchmark!r}")
    for benchmark in sorted(tab_ids - benchmark_ids):
        problems.append(f"report has a tab for unknown benchmark {benchmark!r}")

    for benchmark in sorted(tab_ids & benchmark_ids):
        tab = parser.tabs[benchmark]
        text = "".join(tab["text"])
        if f'data-tab-target="{_tab_id(benchmark)}"' not in html_text:
            problems.append(f"report is missing a tab button for benchmark {benchmark!r}")
        for section in REQUIRED_SECTIONS:
            if section not in text:
                problems.append(
                    f"tab {benchmark!r} is missing the required section {section!r}"
                )
        for engine in ENGINES:
            if engine not in tab["engines"]:
                problems.append(f"tab {benchmark!r} has no result block for engine {engine!r}")
            display = ENGINE_DISPLAY[engine]
            if display not in text:
                problems.append(f"tab {benchmark!r} does not name engine {display!r}")


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    report_path = Path(argv[1])
    results_dir = Path(argv[2])

    problems: list[str] = []
    benchmark_ids = check_results(results_dir, problems)
    check_report(report_path, benchmark_ids, problems)

    if problems:
        print(f"FAIL: {len(problems)} problem(s) found:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    combos = len(benchmark_ids) * len(ENGINES)
    print(
        f"OK: report.html verified — {len(benchmark_ids)} benchmark tab(s) "
        f"({', '.join(sorted(benchmark_ids))}) × {len(ENGINES)} engines "
        f"({', '.join(ENGINE_DISPLAY[e] for e in ENGINES)}); "
        f"{combos} result artifact(s); both required sections present in every tab."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
