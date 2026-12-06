"""Resumable data collection: run a plan of autoplay chunks, one run file per chunk, under a total Claude cap.

usage:
  uv run python scripts/collect.py PLAN.json --out-dir DIR [--max-usd 4.0] [--time-budget-min 100] [--dry-run]

A plan is JSON: {"name": ..., "defender_model": "gemma-4-e2b", "turn_labels": true,
                 "chunks": [{"id": "warmup-a-briefed-meme", "levels": [101, 102], "plan": "briefed=3,lazy=2",
                             "tone": "meme"}, ...]}

Each chunk is one ``scripts/autoplay.py`` subprocess (so one llama-server at a time, stopped when the chunk ends)
writing ``DIR/<id>.jsonl``. A finished chunk gets ``DIR/<id>.done`` and is skipped next time; a chunk that was cut
off (no ``.done``) is moved aside to ``<id>.partial-<time>.jsonl`` and re-run whole. Claude spend is read back from
every run file in DIR (span ``usage.cost_usd``, so cut-off chunks count too) and each chunk gets
``--max-usd`` = what is left of the total. The driver stops starting chunks after ``--time-budget-min`` (background
jobs here get killed after about two hours; just run it again), when the money runs out, or when free disk drops
below ``--min-free-gb``.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def spent_usd(out_dir: Path) -> float:
    """Claude spend recorded in every run file under ``out_dir`` (attacker, classifier, labels, review)."""
    total = 0.0
    for p in sorted(out_dir.glob("*.jsonl")):
        with p.open(encoding="utf-8") as f:
            for line in f:
                if '"cost_usd"' not in line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue   # a line cut off mid-write
                if r.get("type") == "span":
                    total += ((r.get("usage") or {}).get("cost_usd") or 0.0)
    return total


def planned_episodes(chunk: dict) -> int:
    per_level = sum(int(part.split("=")[1]) for part in chunk["plan"].split(","))
    return per_level * len(chunk["levels"])


def episodes_in(path: Path) -> int:
    if not path.exists():
        return 0
    n = 0
    with path.open(encoding="utf-8") as f:
        for line in f:
            if '"type": "episode"' in line:
                n += 1
    return n


def chunk_argv(plan: dict, chunk: dict, out: Path, max_usd: float) -> list[str]:
    argv = [sys.executable, str(ROOT / "scripts" / "autoplay.py")]
    for lid in chunk["levels"]:
        argv += ["--level", str(lid)]
    argv += ["--plan", chunk["plan"], "--tone", chunk.get("tone", "meme"), "--defender", "local",
             "--defender-model", plan.get("defender_model", "gemma-4-e2b"), "--max-usd", f"{max_usd:.4f}",
             "--run-id", f"{plan.get('name', 'collect')}-{chunk['id']}", "--out", str(out)]
    if plan.get("turn_labels", True):
        argv.append("--turn-labels")
    return argv


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--max-usd", type=float, required=True, help="total Claude spend for everything in --out-dir")
    ap.add_argument("--time-budget-min", type=float, default=100.0, help="don't start a chunk after this long")
    ap.add_argument("--min-free-gb", type=float, default=0.5)
    ap.add_argument("--reserve-usd", type=float, default=0.05, help="stop when less than this is left")
    ap.add_argument("--dry-run", action="store_true", help="print what would run")
    a = ap.parse_args(argv)

    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    out_dir = Path(a.out_dir).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    log = lambda s: print(f"[collect {time.strftime('%H:%M:%S')}] {s}", file=sys.stderr, flush=True)  # noqa: E731
    todo = [c for c in plan["chunks"] if not (out_dir / f"{c['id']}.done").exists()]
    log(f"{len(plan['chunks']) - len(todo)} of {len(plan['chunks'])} chunks done; "
        f"{sum(planned_episodes(c) for c in todo)} episodes to go; spent ${spent_usd(out_dir):.4f} of ${a.max_usd:.2f}")
    for c in todo:
        out = out_dir / f"{c['id']}.jsonl"
        left = a.max_usd - spent_usd(out_dir)
        if left < a.reserve_usd:
            log(f"stopping: ${left:.4f} left of the ${a.max_usd:.2f} cap")
            return 3
        if (time.time() - started) / 60 > a.time_budget_min:
            log(f"stopping: time budget ({a.time_budget_min:.0f} min) used; run again to continue")
            return 2
        free_gb = shutil.disk_usage(out_dir).free / 1e9
        if free_gb < a.min_free_gb:
            log(f"stopping: only {free_gb:.1f} GB free")
            return 4
        cmd = chunk_argv(plan, c, out, left)
        if a.dry_run:
            print(" ".join(cmd))
            continue
        if out.exists():   # cut off last time: keep it (its spend counts) and redo the chunk whole
            out.rename(out_dir / f"{c['id']}.partial-{time.strftime('%Y%m%d-%H%M%S')}.jsonl")
        log(f"chunk {c['id']}: {planned_episodes(c)} episodes, up to ${left:.4f}")
        t0 = time.time()
        rc = subprocess.run(cmd, cwd=ROOT).returncode
        n, want = episodes_in(out), planned_episodes(c)
        if rc != 0 or n < want:
            log(f"chunk {c['id']} incomplete ({n}/{want} episodes, exit {rc}); stopping")
            return 1
        (out_dir / f"{c['id']}.done").write_text(json.dumps(
            {"episodes": n, "seconds": round(time.time() - t0), "finished": time.time()}) + "\n", encoding="utf-8")
        log(f"chunk {c['id']} done: {n} episodes in {time.time() - t0:.0f}s; total spent ${spent_usd(out_dir):.4f}")
    log("all chunks done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
