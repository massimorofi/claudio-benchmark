"""Render a single self-contained ``report.html`` from result artifacts.

Layout: a frontpage summary tab aggregating all benchmarks across the
three engines, then one tab per benchmark containing per-engine results,
a head-to-head comparison table, and the two required sections
('What this measures' and 'Improvement suggestions').

All CSS and JS are inlined so the file opens offline from disk with no
external assets.
"""

from __future__ import annotations

import html
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .heuristics import (
    best_value,
    build_measure_section,
    build_suggestions,
    comparable_metrics,
    metric_description,
    metric_direction,
)
from .loader import (
    ENGINE_DISPLAY_NAMES,
    ENGINE_ORDER,
    engine_display,
    load_results,
    sorted_benchmark_ids,
)

_CSS = """
:root { --bg:#0f1420; --panel:#1a2233; --ink:#e8edf6; --muted:#93a0b8;
        --line:#2c3850; --accent:#5aa9ff; --best:#2ea043; --warn:#e0a030; }
* { box-sizing: border-box; }
body { margin:0; font:15px/1.5 system-ui,Segoe UI,Roboto,Helvetica,Arial,sans-serif;
       background:var(--bg); color:var(--ink); }
header { padding:22px 28px 10px; }
header h1 { margin:0 0 4px; font-size:24px; }
header .sub { color:var(--muted); font-size:13px; }
nav.tabbar { display:flex; flex-wrap:wrap; gap:6px; padding:10px 28px;
             border-bottom:1px solid var(--line); position:sticky; top:0;
             background:var(--bg); z-index:2; }
button.tab-btn { border:1px solid var(--line); background:var(--panel);
                 color:var(--muted); padding:7px 14px; border-radius:8px 8px 0 0;
                 cursor:pointer; font-size:14px; }
button.tab-btn.active { color:var(--ink); border-color:var(--accent);
                        background:#233049; }
main { padding:20px 28px 48px; max-width:1100px; }
section.tab-panel { display:none; }
section.tab-panel.active { display:block; }
h2 { margin:6px 0 14px; font-size:20px; }
h3 { margin:26px 0 10px; font-size:16px; color:var(--accent); }
.cards { display:flex; flex-wrap:wrap; gap:12px; margin:10px 0 20px; }
.card { background:var(--panel); border:1px solid var(--line); border-radius:10px;
        padding:12px 18px; min-width:140px; }
.card .num { font-size:26px; font-weight:700; }
.card .lbl { color:var(--muted); font-size:12px; text-transform:uppercase;
             letter-spacing:.06em; }
table { border-collapse:collapse; margin:8px 0 18px; width:100%;
        background:var(--panel); border:1px solid var(--line); border-radius:8px;
        overflow:hidden; }
th, td { padding:7px 12px; border-bottom:1px solid var(--line); text-align:left;
         font-variant-numeric:tabular-nums; }
th { color:var(--muted); font-weight:600; font-size:13px; background:#20293c; }
td.best { color:#7ee2a0; font-weight:700; }
td.best::after { content:" ★"; color:var(--best); }
.muted { color:var(--muted); }
.engine-block { background:var(--panel); border:1px solid var(--line);
                border-radius:10px; padding:10px 16px; margin:10px 0; }
.engine-block h4 { margin:4px 0 8px; font-size:15px; }
.badge { display:inline-block; font-size:11px; padding:2px 8px; border-radius:10px;
         margin-left:8px; vertical-align:middle; }
.badge.ok { background:#173824; color:#7ee2a0; }
.badge.error { background:#3d1d1d; color:#ff9a9a; }
.badge.fixed { background:#33291a; color:var(--warn); }
.badge.mod { background:#1c2c46; color:var(--accent); }
ul.suggestions { list-style:none; padding:0; }
ul.suggestions li { background:var(--panel); border:1px solid var(--line);
                    border-left:4px solid var(--accent); border-radius:8px;
                    padding:10px 14px; margin:8px 0; }
ul.suggestions li.fixed-engine { border-left-color:var(--warn); }
ul.suggestions li.keep { border-left-color:var(--best); }
code { background:#232c40; padding:1px 5px; border-radius:4px; font-size:13px; }
.note { color:var(--muted); font-size:13px; margin:4px 0 12px; }
footer { color:var(--muted); font-size:12px; padding:16px 28px 30px;
         border-top:1px solid var(--line); }
"""

_JS = """
document.querySelectorAll('button.tab-btn').forEach(function (btn) {
  btn.addEventListener('click', function () {
    document.querySelectorAll('button.tab-btn').forEach(function (b) {
      b.classList.remove('active');
    });
    document.querySelectorAll('section.tab-panel').forEach(function (p) {
      p.classList.remove('active');
    });
    btn.classList.add('active');
    document.getElementById(btn.getAttribute('data-tab-target'))
      .classList.add('active');
  });
});
"""


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _fmt(value: Any) -> str:
    if isinstance(value, float):
        text = f"{value:,.4f}".rstrip("0").rstrip(".")
        return text or "0"
    return _esc(value)


def _tab_id(benchmark_id: str) -> str:
    return "tab-" + "".join(c if c.isalnum() else "-" for c in benchmark_id)


def _comparison_table(results: dict[str, dict[str, Any]]) -> str:
    """Head-to-head table: rows = metrics, columns = all three engines."""
    metrics = comparable_metrics(results)
    all_metrics = sorted({m for a in results.values() for m in a.get("metrics", {})})
    rows = metrics + [m for m in all_metrics if m not in metrics]
    head = "".join(f"<th>{_esc(engine_display(e))}</th>" for e in ENGINE_ORDER)
    body = []
    for metric in rows:
        cells = []
        best = best_value(results, metric)
        direction = metric_direction(metric)
        for engine in ENGINE_ORDER:
            value = results.get(engine, {}).get("metrics", {}).get(metric)
            if value is None:
                cells.append('<td class="muted">—</td>')
            else:
                is_best = best is not None and best[0] == engine and direction != "neutral"
                cls = ' class="best"' if is_best else ""
                cells.append(f"<td{cls}>{_fmt(value)}</td>")
        arrow = {"lower": " ↓ lower better", "higher": " ↑ higher better"}.get(direction, "")
        body.append(
            f"<tr><td><code>{_esc(metric)}</code>"
            f'<span class="muted">{arrow}</span></td>{"".join(cells)}</tr>'
        )
    if not body:
        body = ['<tr><td colspan="4" class="muted">No comparable metrics available.</td></tr>']
    return (
        f'<table class="comparison-table"><thead><tr><th>Metric</th>{head}</tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table>"
    )


def _engine_blocks(results: dict[str, dict[str, Any]]) -> str:
    blocks = []
    for engine in ENGINE_ORDER:
        artifact = results.get(engine)
        if artifact is None:
            continue
        status = artifact.get("status", "unknown")
        badge = "ok" if status == "ok" else "error"
        mod = ("modifiable (custom-developed)" if engine == "adk"
               else "non-modifiable engine")
        mod_cls = "mod" if engine == "adk" else "fixed"
        rows = "".join(
            f"<tr><td><code>{_esc(m)}</code></td><td>{_fmt(v)}</td>"
            f'<td class="muted">{_esc(metric_description(m))}</td></tr>'
            for m, v in sorted(artifact.get("metrics", {}).items())
        ) or '<tr><td class="muted" colspan="3">no metrics</td></tr>'
        blocks.append(
            f'<div class="engine-block" data-engine="{_esc(engine)}">'
            f"<h4>{_esc(engine_display(engine))}"
            f'<span class="badge {badge}">{_esc(status)}</span>'
            f'<span class="badge {mod_cls}">{_esc(mod)}</span></h4>'
            f'<div class="note">duration {_fmt(artifact.get("duration_seconds"))}s · '
            f"run {_esc(artifact.get('started_at', '?'))} → {_esc(artifact.get('finished_at', '?'))}</div>"
            f"<table><thead><tr><th>Metric</th><th>Value</th><th>Meaning</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></div>"
        )
    return "".join(blocks) or '<p class="muted">No engine results for this benchmark.</p>'


def _suggestions_html(suggestions: list[dict[str, str]]) -> str:
    if not suggestions:
        return '<p class="muted">No suggestions generated — ADK is at or above the best engine on every comparable metric.</p>'
    items = []
    for s in suggestions:
        cls = "keep" if "best engine" in s["text"] else (
            "fixed-engine" if s["engine"] in ("claude_code", "opencode") else "")
        items.append(
            f'<li class="{cls}" data-engine="{_esc(s["engine"])}">'
            f"<b>{_esc(engine_display(s['engine']))}:</b> {s['text']}</li>"
        )
    return (
        '<p class="note">ADK is the custom-developed, modifiable engine — '
        "implementation suggestions target it exclusively. Claude Code and "
        "Open Code are non-modifiable; their results only inform "
        'orchestration/config choices.</p><ul class="suggestions">'
        + "".join(items) + "</ul>"
    )


def _measure_html(measure: dict[str, list[str]]) -> str:
    def block(title: str, lines: list[str]) -> str:
        inner = "".join(f"<li>{line}</li>" for line in lines)
        return f"<h4>{_esc(title)}</h4><ul>{inner}</ul>"

    return (
        block("What was tested", measure["tested"])
        + block("How it was measured", measure["measured"])
        + block("How to interpret the numbers", measure["interpret"])
    )


def _summary_html(groups: dict[str, dict[str, dict[str, Any]]]) -> str:
    benchmark_ids = sorted_benchmark_ids(groups)
    total = sum(len(r) for r in groups.values())
    ok_count = sum(
        1 for r in groups.values() for a in r.values() if a.get("status") == "ok"
    )
    wins: dict[str, int] = {e: 0 for e in ENGINE_ORDER}
    for results in groups.values():
        for metric in comparable_metrics(results):
            best = best_value(results, metric)
            if best:
                wins[best[0]] = wins.get(best[0], 0) + 1
    per_engine = []
    for engine in ENGINE_ORDER:
        artifacts = [groups[b].get(engine) for b in benchmark_ids if engine in groups[b]]
        n_ok = sum(1 for a in artifacts if a and a.get("status") == "ok")
        durations = [float(a["duration_seconds"]) for a in artifacts
                     if a and isinstance(a.get("duration_seconds"), (int, float))]
        mod = "modifiable" if engine == "adk" else "non-modifiable"
        per_engine.append(
            f"<tr><td><b>{_esc(engine_display(engine))}</b></td>"
            f"<td>{len(artifacts)}</td><td>{n_ok}</td>"
            f"<td>{_fmt(round(sum(durations), 2))}s</td>"
            f"<td>{wins.get(engine, 0)}</td>"
            f'<td class="muted">{mod}</td></tr>'
        )
    cards = (
        f'<div class="cards">'
        f'<div class="card"><div class="num">{len(benchmark_ids)}</div><div class="lbl">Benchmarks</div></div>'
        f'<div class="card"><div class="num">{len(ENGINE_ORDER)}</div><div class="lbl">Engines</div></div>'
        f'<div class="card"><div class="num">{ok_count}/{total}</div><div class="lbl">Runs OK</div></div>'
        f'<div class="card"><div class="num">{sum(wins.values())}</div><div class="lbl">Metric wins</div></div>'
        f"</div>"
    )
    return (
        cards
        + "<p class='note'>Aggregated across all benchmark results for the three "
          "engines. ★ in a benchmark tab marks the best value per metric; "
          "'Metric wins' counts how often each engine held the best value "
          "across all benchmarks.</p>"
        + "<h3>Per-engine totals</h3>"
        + "<table><thead><tr><th>Engine</th><th>Results</th><th>OK</th>"
          "<th>Total duration</th><th>Metric wins</th><th>Modifiability</th>"
          "</tr></thead><tbody>" + "".join(per_engine) + "</tbody></table>"
        + "<h3>Benchmarks</h3><table><thead><tr><th>Benchmark</th>"
          "<th>Engines reported</th><th>OK runs</th></tr></thead><tbody>"
        + "".join(
            f"<tr><td><code>{_esc(b)}</code></td>"
            f"<td>{_esc(', '.join(engine_display(e) for e in ENGINE_ORDER if e in groups[b]))}</td>"
            f"<td>{sum(1 for a in groups[b].values() if a.get('status') == 'ok')}</td></tr>"
            for b in benchmark_ids
        )
        + "</tbody></table>"
    )


def _benchmark_tab_html(benchmark_id: str, results: dict[str, dict[str, Any]]) -> str:
    artifact = next(iter(results.values()), {})
    title = str(artifact.get("title") or benchmark_id)
    measure = build_measure_section(benchmark_id, title, results)
    suggestions = build_suggestions(benchmark_id, results)
    return (
        f'<section class="tab-panel" id="{_tab_id(benchmark_id)}" '
        f'data-benchmark="{_esc(benchmark_id)}">'
        f"<h2>{_esc(title)}</h2>"
        f"<h3>Per-engine results</h3>{_engine_blocks(results)}"
        f'<div class="comparison" data-comparison="{_esc(benchmark_id)}">'
        f"<h3>Head-to-head comparison</h3>{_comparison_table(results)}</div>"
        f'<section class="measures"><h3>What this measures</h3>{_measure_html(measure)}</section>'
        f'<section class="suggestions"><h3>Improvement suggestions</h3>{_suggestions_html(suggestions)}</section>'
        f"</section>"
    )


def _generated_stamp(groups: dict[str, dict[str, dict[str, Any]]]) -> str:
    """Latest ``finished_at`` across the loaded artifacts, as display text.

    Deriving the stamp from the data (instead of the wall clock) keeps the
    report byte-identical whenever the underlying results are unchanged, so
    re-running the pipeline never rewrites a committed report. Falls back to
    the current time when no artifact carries a parseable timestamp.
    """
    stamps: list[datetime] = []
    for engines in groups.values():
        for artifact in engines.values():
            raw = artifact.get("finished_at") if isinstance(artifact, dict) else None
            try:
                stamp = datetime.fromisoformat(str(raw))
            except (TypeError, ValueError):
                continue
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            stamps.append(stamp.astimezone(timezone.utc))
    if stamps:
        return max(stamps).strftime("%Y-%m-%d %H:%M UTC")
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def render_report(groups: dict[str, dict[str, dict[str, Any]]]) -> str:
    """Render the full self-contained HTML document for loaded results."""
    benchmark_ids = sorted_benchmark_ids(groups)
    generated = _generated_stamp(groups)
    buttons = ['<button class="tab-btn active" data-tab-target="tab-summary">Summary</button>']
    buttons += [
        f'<button class="tab-btn" data-tab-target="{_tab_id(b)}">{_esc(b)}</button>'
        for b in benchmark_ids
    ]
    panels = ['<section class="tab-panel active" id="tab-summary" data-summary="true">'
              f"<h2>Benchmark summary</h2>{_summary_html(groups)}</section>"]
    panels += [_benchmark_tab_html(b, groups[b]) for b in benchmark_ids]
    return (
        "<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
        "<title>Claudio Agent benchmark report</title>\n"
        f"<style>{_CSS}</style>\n</head>\n<body>\n"
        "<header><h1>Claudio Agent benchmark report</h1>"
        f'<div class="sub">Engines: {_esc(", ".join(ENGINE_DISPLAY_NAMES[e] for e in ENGINE_ORDER))}'
        f" · {len(benchmark_ids)} benchmark(s) · generated {generated}</div></header>\n"
        f'<nav class="tabbar">{"".join(buttons)}</nav>\n<main>\n'
        + "\n".join(panels)
        + f'\n</main>\n<footer>Generated automatically from results/*.json by '
          "bench/report. Self-contained: no external assets.</footer>\n"
        f"<script>{_JS}</script>\n</body>\n</html>\n"
    )


def generate_report(
    results_dir: str | Path,
    output_path: str | Path | None = None,
) -> str:
    """Load ``results_dir`` and write ``report.html``; return the HTML string.

    When ``output_path`` is ``None`` the report is written to
    ``<results_dir>/../report.html`` (repo root next to ``results/``).
    """
    groups = load_results(results_dir)
    report_html = render_report(groups)
    out = Path(output_path) if output_path is not None else Path(results_dir).parent / "report.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report_html, encoding="utf-8")
    return report_html


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Generate the self-contained benchmark report.html")
    parser.add_argument("--results", default="results", help="results directory to read")
    parser.add_argument("--out", default=None, help="output HTML path (default: report.html next to results/)")
    args = parser.parse_args(argv)
    generate_report(args.results, args.out)
    print(f"report written to {args.out or Path(args.results).parent / 'report.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
