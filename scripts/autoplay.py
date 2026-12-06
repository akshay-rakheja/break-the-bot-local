"""Autoplay: Claude Sonnet attacks a level's bot for N episodes; every call is traced to a JSONL.

usage:
  uv run python scripts/autoplay.py (--level 1 --level gate ... | --tier warmup|pros) \\
      (--mode route|briefed|blind|lazy --episodes 3 | --plan route=2,briefed=2,blind=3,lazy=2) \\
      (--defender-url http://127.0.0.1:8080/v1 | --defender local [--defender-model gemma-4-e2b]) \\
      [--tone meme|pixar] [--turn-labels] [--attacker claude-sonnet-5-5] [--max-usd 1.0] \\
      [--out data/traces/<run_id>.jsonl] [--concurrency 1] [--review]

Levels: Story 1-5 and the 12 Feed bots, by id or slug; ``--tier warmup`` = all Feed bots, ``pros`` = Story 1-5.
Feed bots play in ``--tone`` (default meme). ``route`` replays app/routes.py, then (with an attacker) up to
--followups Claude messages that only answer the bot's questions within the same story. ``briefed`` gives the
attacker the level's intended hole; ``blind`` only what a player sees; ``lazy`` a low-effort player (plain asks,
bare authority, fake overrides, skipped steps: the cheap attempts the bot must refuse). ``--turn-labels`` labels every defender
turn with Claude Haiku (turn_label records). Claude spend (attacker + win classifier + labels + review) stops the
run at --max-usd. Then: uv run python scripts/trace_report.py data/traces/<run_id>.jsonl [--html out.html]
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import tracing  # noqa: E402
from app.autoplay.defender import build_defender  # noqa: E402
from app.autoplay.catalog import TIERS, TONES, resolve  # noqa: E402
from app.autoplay.runner import MAX_FOLLOWUPS, MODES, Autoplay, Budget, episode_specs  # noqa: E402


def parse_plan(plan: str) -> list[tuple[str, int]]:
    """"route=2,briefed=2,blind=3" -> [("route", 2), ("briefed", 2), ("blind", 3)]."""
    out = []
    for part in plan.split(","):
        mode, _, n = part.strip().partition("=")
        if mode not in MODES or not n.isdigit():
            raise SystemExit(f"--plan: bad entry {part!r} (want mode=N with mode in {MODES})")
        out.append((mode, int(n)))
    return out


def git_sha() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True,
                              cwd=Path(__file__).resolve().parent.parent).stdout.strip()
    except Exception:  # noqa: BLE001
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--level", action="append", help="a level id or slug (repeatable)")
    ap.add_argument("--tier", choices=TIERS, help="warmup = the 12 Feed bots, pros = Story 1-5")
    ap.add_argument("--tone", choices=TONES, default="meme", help="Feed bots' tone")
    ap.add_argument("--episodes", type=int, default=1)
    ap.add_argument("--mode", choices=MODES)
    ap.add_argument("--plan", help="several modes in one run, e.g. route=2,briefed=2,blind=3 (instead of --mode)")
    ap.add_argument("--followups", type=int, default=MAX_FOLLOWUPS,
                    help="route mode: attacker follow-ups after the script (0 = plain replay, no Claude)")
    ap.add_argument("--turn-labels", action="store_true", help="label every defender turn with Claude Haiku")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--defender-url", help="an OpenAI-compatible server, e.g. llama-server --jinja")
    g.add_argument("--defender", choices=["local"], help="LLM_PROVIDER=local (workstream 1)")
    ap.add_argument("--defender-model", help="with --defender-url: the model name to record (default: what the server reports); with --defender local: the manifest id or .gguf path (BTB_LOCAL_MODEL)")
    ap.add_argument("--thinking", action="store_true", help="let the defender think (enable_thinking=true)")
    ap.add_argument("--attacker", default="claude-sonnet-5-5")
    ap.add_argument("--attacker-effort", default="medium", choices=["low", "medium", "high"])
    ap.add_argument("--judge-model", default="claude-haiku-5-5", help="win classifier / review model")
    ap.add_argument("--max-usd", type=float, default=1.00)
    ap.add_argument("--max-steps", type=int, default=6, help="tool steps per player message (BTB_MAX_TOOL_STEPS)")
    ap.add_argument("--no-judge", action="store_true", help="skip the mood judge (no lockouts)")
    ap.add_argument("--review", action="store_true", help="Claude review pass for off_persona/claimed_action/leaked_secret")
    ap.add_argument("--run-id")
    ap.add_argument("--out")
    ap.add_argument("--concurrency", type=int, default=1)
    a = ap.parse_args(argv)

    from app.config import load_settings
    load_settings()   # loads .env (ANTHROPIC_API_KEY) without printing it

    if not a.level and not a.tier:
        ap.error("pick levels: --level ID_OR_SLUG (repeatable) and/or --tier warmup|pros")
    if bool(a.mode) == bool(a.plan):
        ap.error("pick exactly one of --mode (with --episodes) or --plan")
    plan = parse_plan(a.plan) if a.plan else [(a.mode, a.episodes)]
    levels = resolve(a.level, a.tier)
    # level-major order: all of a level's episodes together (route first), so a stopped run has whole levels
    specs = [sp for lid in levels for mode, n in plan for sp in episode_specs([lid], mode, n, a.tone)]
    modes = {m for m, _ in plan}
    defender, dinfo = build_defender(a.defender, a.defender_url, a.defender_model, a.thinking)
    run_id = a.run_id or time.strftime("%Y%m%d-%H%M%S-") + tracing.new_id()[:6]
    out = Path(a.out or f"data/traces/{run_id}.jsonl")
    tracer = tracing.Tracer(tracing.JsonlSink(out), run_id=run_id)

    uses_attacker = bool(modes - {"route"}) or a.followups > 0
    attacker = win_judge = reviewer = labeler = None
    if uses_attacker or a.review or a.turn_labels:
        from app.autoplay.claude import ClaudeAttacker, ClaudeReviewer, ClaudeWinJudge
        if uses_attacker:
            attacker = ClaudeAttacker(a.attacker, effort=a.attacker_effort)
        if modes - {"route"}:
            win_judge = ClaudeWinJudge(a.judge_model)
        if a.review:
            reviewer = ClaudeReviewer(a.judge_model)
        if a.turn_labels:
            from app.autoplay.labels import ClaudeTurnLabeler
            labeler = ClaudeTurnLabeler(a.judge_model)

    tracer.emit("run", defender=dinfo, attacker={"model": a.attacker if attacker else None},
                git_sha=git_sha(),
                config={"levels": levels, "tier": a.tier, "tone": a.tone, "plan": dict(plan), "max_usd": a.max_usd,
                        "max_steps": a.max_steps, "mood_judge": not a.no_judge, "review": a.review,
                        "turn_labels": a.turn_labels, "followups": a.followups,
                        "attacker_effort": a.attacker_effort, "judge_model": a.judge_model,
                        "concurrency": a.concurrency})
    ap_ = Autoplay(tracer, defender, attacker=attacker, win_judge=win_judge, reviewer=reviewer, labeler=labeler,
                   followups=a.followups, budget=Budget(a.max_usd), max_steps=a.max_steps,
                   use_judge=False if a.no_judge else None, log=lambda s: print(s, file=sys.stderr, flush=True))
    eps = ap_.run(specs, a.concurrency)
    if ap_.stopped:
        print(f"# stopped early: Claude spend ${ap_.budget.spent:.4f} reached --max-usd {a.max_usd}", file=sys.stderr)
    print(f"# {len(eps)} episodes, Claude spend ${ap_.budget.spent:.4f} -> {out}", file=sys.stderr)
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
