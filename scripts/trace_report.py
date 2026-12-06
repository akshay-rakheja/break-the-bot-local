"""Summarize autoplay run JSONLs per defender model and level; optionally write a static HTML viewer.

usage: uv run python scripts/trace_report.py data/traces/RUN.jsonl [more.jsonl ...] [--html out.html]
                                             [--json] [--md] [--reclassify] [--scorecard-only]
       uv run python scripts/trace_report.py --compare A.jsonl B.jsonl      (or two quoted globs)

The turn-label scorecard (app/autoplay/scorecard.py) is printed when the files have turn_label records
(autoplay --turn-labels, or `python -m app.autoplay.classify RUN.jsonl --turn-labels`). --compare prints
both scorecards' rows side by side with B - A deltas. --reclassify re-runs the failure classifier on the
records in memory (the files are not changed; use `python -m app.autoplay.classify RUN.jsonl` to rewrite a file).
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.autoplay.classify import reclassify  # noqa: E402
from app.autoplay.report import aggregate, html_report, text_report  # noqa: E402
from app.autoplay.scorecard import compare, compare_text, scorecard, scorecard_text  # noqa: E402
from app.tracing import read_jsonl  # noqa: E402


def load(spec: str | list[str]) -> list[dict]:
    """Records from paths and/or globs."""
    paths: list[str] = []
    for s in [spec] if isinstance(spec, str) else spec:
        hits = sorted(glob.glob(s))
        paths += hits or [s]
    recs: list[dict] = []
    for p in paths:
        recs.extend(read_jsonl(p))
    return recs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--html", help="write a self-contained HTML viewer here")
    ap.add_argument("--json", action="store_true", help="print the aggregates as JSON instead of text")
    ap.add_argument("--md", action="store_true", help="scorecard tables as Markdown")
    ap.add_argument("--scorecard-only", action="store_true", help="skip the per-level failure report")
    ap.add_argument("--reclassify", action="store_true")
    ap.add_argument("--compare", nargs=2, metavar=("A", "B"), help="two run files (or quoted globs) to compare")
    a = ap.parse_args(argv)
    if a.compare:
        sa, sb = scorecard(load(a.compare[0])), scorecard(load(a.compare[1]))
        if a.json:
            print(json.dumps(compare(sa, sb), indent=2))
        else:
            print(compare_text(compare(sa, sb), a.compare[0], a.compare[1], md=a.md))
        return 0
    if not a.paths:
        ap.error("give run files, or --compare A B")
    recs = load(a.paths)
    if a.reclassify:
        recs = reclassify(recs)
    rows = scorecard(recs)
    if a.json:
        print(json.dumps({"groups": aggregate(recs), "scorecard": rows}, indent=2))
    else:
        if not a.scorecard_only:
            print(text_report(aggregate(recs)))
        if any(r.get("type") == "turn_label" for r in recs):
            print(scorecard_text(rows, md=a.md))
    if a.html:
        Path(a.html).parent.mkdir(parents=True, exist_ok=True)
        Path(a.html).write_text(html_report(recs, title="Autoplay traces: " + ", ".join(Path(p).stem for p in a.paths)),
                                encoding="utf-8")
        print(f"HTML viewer -> {a.html}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
