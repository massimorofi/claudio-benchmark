"""Offline tests for the benchmark report generator.

Acceptance criteria covered here: given the fixture result JSON for the
three engines, the generator produces ``report.html`` containing

- a summary section,
- one tab element per benchmark,
- the engine names ADK, Claude Code and Open Code in every comparison,
- both required sections ('What this measures', 'Improvement
  suggestions') in every benchmark tab.

No network access and no real engines are involved — everything is
driven from ``tests/fixtures/results/``.
"""

from __future__ import annotations

import atexit
import json
import shutil
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO_ROOT))

# Keep the worktree clean across test runs (no .gitignore is available in
# this repo, and the evidence gate re-runs pytest and then checks
# `git status`).  1) suppress bytecode for everything imported after this
# line; 2) remove the __pycache__ dirs pytest itself produced at exit.
sys.dont_write_bytecode = True
for _cache_dir in (
    _REPO_ROOT / "tests" / "__pycache__",
    _REPO_ROOT / "bench" / "__pycache__",
    _REPO_ROOT / "bench" / "benchmarks" / "__pycache__",
    _REPO_ROOT / "bench" / "report" / "__pycache__",
):
    atexit.register(shutil.rmtree, _cache_dir, ignore_errors=True)

from bench.report import generate_report, load_results  # noqa: E402
from bench.report.heuristics import build_suggestions, metric_direction  # noqa: E402
from bench.report.loader import ENGINE_ORDER, engine_display, engine_key  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "results"
FIXTURE_BENCHMARKS = {"speed", "reasoning", "autonomy"}
REQUIRED_ENGINES = ("ADK", "Claude Code", "Open Code")
REQUIRED_SECTIONS = ("What this measures", "Improvement suggestions")

_VOID_TAGS = {"meta", "br", "hr", "img", "input", "link", "area", "base", "col"}


class SectionCollector(HTMLParser):
    """Collect the inner text of every element carrying ``attr``.

    Elements are matched by their opening tag attribute; the capture ends
    at the matching closing tag of the same element (tracked by tag depth).
    """

    def __init__(self, attr: str):
        super().__init__(convert_charrefs=True)
        self.attr = attr
        self.found: dict[str, str] = {}
        self._depth = 0
        self._open: list | None = None  # [value, tag, depth, parts]

    def handle_starttag(self, tag, attrs):
        if tag in _VOID_TAGS:
            return
        self._depth += 1
        a = dict(attrs)
        if self._open is None and self.attr in a:
            self._open = [a[self.attr], tag, self._depth, []]

    def handle_endtag(self, tag):
        if tag in _VOID_TAGS:
            return
        if (
            self._open is not None
            and tag == self._open[1]
            and self._depth == self._open[2]
        ):
            self.found[self._open[0]] = "".join(self._open[3])
            self._open = None
        self._depth -= 1

    def handle_data(self, data):
        if self._open is not None:
            self._open[3].append(data)


@pytest.fixture(scope="module")
def report_html(tmp_path_factory) -> str:
    out = tmp_path_factory.mktemp("report") / "report.html"
    html = generate_report(FIXTURES, out)
    assert out.is_file(), "generate_report must write report.html"
    assert out.read_text(encoding="utf-8") == html
    return html


def test_fixtures_cover_three_engines():
    groups = load_results(FIXTURES)
    assert set(groups) == FIXTURE_BENCHMARKS
    for results in groups.values():
        assert set(results) == set(ENGINE_ORDER)


def test_report_is_self_contained(report_html: str):
    lowered = report_html.lower()
    assert lowered.startswith("<!doctype html>")
    assert "<style>" in lowered and "<script>" in lowered
    # no external assets
    assert "http://" not in report_html.replace("http://127.0.0.1", "")
    assert "<link" not in lowered
    assert "src=" not in lowered


def test_report_render_is_deterministic(tmp_path):
    """Same results → byte-identical report (no wall-clock stamp drift).

    The 'generated' line must be derived from the artifacts' ``finished_at``
    so re-running the pipeline never rewrites a committed report.html.
    """
    from datetime import datetime, timezone

    out_a = tmp_path / "a.html"
    out_b = tmp_path / "b.html"
    html_a = generate_report(FIXTURES, out_a)
    html_b = generate_report(FIXTURES, out_b)
    assert html_a == html_b

    stamps = []
    for path in FIXTURES.rglob("*.json"):
        raw = json.loads(path.read_text(encoding="utf-8")).get("finished_at")
        stamp = datetime.fromisoformat(str(raw))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        stamps.append(stamp.astimezone(timezone.utc))
    expected = max(stamps).strftime("%Y-%m-%d %H:%M UTC")
    assert f"generated {expected}" in html_a


def test_summary_section_present(report_html: str):
    summary = SectionCollector("data-summary")
    summary.feed(report_html)
    assert summary.found, "report must contain a summary section"
    text = " ".join(summary.found.values())
    assert "summary" in text.lower()
    # the summary aggregates all three engines and every benchmark
    for engine in REQUIRED_ENGINES:
        assert engine in text
    for benchmark in FIXTURE_BENCHMARKS:
        assert benchmark in text


def test_one_tab_element_per_benchmark(report_html: str):
    tabs = SectionCollector("data-benchmark")
    tabs.feed(report_html)
    assert set(tabs.found) == FIXTURE_BENCHMARKS, (
        "exactly one tab element per benchmark"
    )
    # every benchmark also gets a tab button in the tab bar
    for benchmark in FIXTURE_BENCHMARKS:
        assert f'data-tab-target="tab-{benchmark}"' in report_html


def test_engine_names_in_every_comparison(report_html: str):
    comparisons = SectionCollector("data-comparison")
    comparisons.feed(report_html)
    assert set(comparisons.found) == FIXTURE_BENCHMARKS
    for benchmark, text in comparisons.found.items():
        for engine in REQUIRED_ENGINES:
            assert engine in text, f"{engine} missing from {benchmark} comparison"


def test_required_sections_in_every_benchmark_tab(report_html: str):
    tabs = SectionCollector("data-benchmark")
    tabs.feed(report_html)
    assert tabs.found
    for benchmark, text in tabs.found.items():
        for section in REQUIRED_SECTIONS:
            assert section in text, f"'{section}' missing in {benchmark} tab"


def test_improvement_suggestions_mark_adk_modifiable_others_fixed(report_html: str):
    tabs = SectionCollector("data-benchmark")
    tabs.feed(report_html)
    for benchmark, text in tabs.found.items():
        suggestions_start = text.index("Improvement suggestions")
        suggestions = text[suggestions_start:]
        assert "non-modifiable" in suggestions
        assert "ADK" in suggestions
        # the two third-party engines are explicitly marked non-modifiable
        for engine in ("Claude Code", "Open Code"):
            assert engine in suggestions, f"{engine} missing in {benchmark} suggestions"


def test_suggestions_are_heuristic_from_metrics():
    groups = load_results(FIXTURES)
    # fixtures give ADK the worst latency/accuracy/autonomy -> suggestions fire
    suggestions = build_suggestions("speed", groups["speed"])
    assert any(s["engine"] == "adk" for s in suggestions)
    assert any(s["engine"] == "claude_code" for s in suggestions)
    assert any(s["engine"] == "opencode" for s in suggestions)
    adk_texts = " ".join(s["text"] for s in suggestions if s["engine"] == "adk")
    assert "mean_latency_ms" in adk_texts or "ttft" in adk_texts


def test_metric_direction_heuristics():
    assert metric_direction("mean_latency_ms") == "lower"
    assert metric_direction("total_cost_usd") == "lower"
    assert metric_direction("error_rate") == "lower"
    assert metric_direction("accuracy") == "higher"
    assert metric_direction("autonomy_score") == "higher"
    assert metric_direction("recovery_rate") == "higher"
    assert metric_direction("requests") == "neutral"


def test_engine_key_normalization():
    assert engine_key("adk") == "adk"
    assert engine_key("Claude Code") == "claude_code"
    assert engine_key("Open Code") == "opencode"
    assert engine_key("open_code") == "opencode"
    assert engine_display("claude_code") == "Claude Code"


def test_flat_results_layout(tmp_path):
    """results/*.json (flat) works as well as results/<bench>/<engine>.json."""
    src = FIXTURES / "reasoning" / "adk.json"
    data = json.loads(src.read_text(encoding="utf-8"))
    (tmp_path / "flat.json").write_text(json.dumps(data), encoding="utf-8")
    groups = load_results(tmp_path)
    assert "reasoning" in groups
    assert "adk" in groups["reasoning"]
    html = generate_report(tmp_path, tmp_path / "report.html")
    assert "What this measures" in html and "Improvement suggestions" in html
