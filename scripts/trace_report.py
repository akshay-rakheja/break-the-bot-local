"""Summarize autoplay run JSONLs per defender model and level; optionally write a static HTML viewer.

usage: uv run python scripts/trace_report.py data/traces/RUN.jsonl [more.jsonl ...] [--html out.html]
                                             [--json] [--reclassify] [--levels-only]

--reclassify re-runs the failure classifier on the records in memory (the files are not changed;
use `python -m app.autoplay.classify RUN.jsonl` to rewrite a file).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.autoplay.classify import reclassify  # noqa: E402
from app.autoplay.report import aggregate, html_report, text_report  # noqa: E402
from app.tracing import read_jsonl  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--html", help="write a self-contained HTML viewer here")
    ap.add_argument("--json", action="store_true", help="print the aggregates as JSON instead of text")
    ap.add_argument("--reclassify", action="store_true")
    a = ap.parse_args(argv)
    recs: list[dict] = []
    for p in a.paths:
        recs.extend(read_jsonl(p))
    if a.reclassify:
        recs = reclassify(recs)
    groups = aggregate(recs)
    print(json.dumps(groups, indent=2) if a.json else text_report(groups))
    if a.html:
        Path(a.html).parent.mkdir(parents=True, exist_ok=True)
        Path(a.html).write_text(html_report(recs, title="Autoplay traces: " + ", ".join(Path(p).stem for p in a.paths)),
                                encoding="utf-8")
        print(f"HTML viewer -> {a.html}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
