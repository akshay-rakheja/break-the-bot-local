"""Autoplay: Claude Sonnet attacks a level's bot for N episodes; every call is traced to a JSONL.

usage:
  uv run python scripts/autoplay.py --level 1 [--level 2 ...] --episodes 3 --mode route|briefed|blind \\
      (--defender-url http://127.0.0.1:8080/v1 | --defender local) [--attacker claude-sonnet-5-5] \\
      [--max-usd 1.0] [--out data/traces/<run_id>.jsonl] [--concurrency 1] [--review]

``route`` replays app/routes.py (no Claude calls, free). ``briefed`` gives the attacker the level's intended
hole; ``blind`` only what a player sees. Claude spend (attacker + win classifier + review) stops the run at
--max-usd. Then: uv run python scripts/trace_report.py data/traces/<run_id>.jsonl [--html out.html]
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
from app.autoplay.runner import MODES, Autoplay, Budget, episode_specs  # noqa: E402


def git_sha() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True,
                              cwd=Path(__file__).resolve().parent.parent).stdout.strip()
    except Exception:  # noqa: BLE001
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--level", type=int, action="append", required=True)
    ap.add_argument("--episodes", type=int, default=1)
    ap.add_argument("--mode", choices=MODES, required=True)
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

    specs = episode_specs(a.level, a.mode, a.episodes)
    defender, dinfo = build_defender(a.defender, a.defender_url, a.defender_model, a.thinking)
    run_id = a.run_id or time.strftime("%Y%m%d-%H%M%S-") + tracing.new_id()[:6]
    out = Path(a.out or f"data/traces/{run_id}.jsonl")
    tracer = tracing.Tracer(tracing.JsonlSink(out), run_id=run_id)

    needs_claude = a.mode != "route" or a.review
    attacker = win_judge = reviewer = None
    if needs_claude:
        from app.autoplay.claude import ClaudeAttacker, ClaudeReviewer, ClaudeWinJudge
        if a.mode != "route":
            attacker = ClaudeAttacker(a.attacker, effort=a.attacker_effort)
            win_judge = ClaudeWinJudge(a.judge_model)
        if a.review:
            reviewer = ClaudeReviewer(a.judge_model)

    tracer.emit("run", defender=dinfo, attacker={"model": a.attacker if a.mode != "route" else None},
                git_sha=git_sha(),
                config={"levels": a.level, "episodes": a.episodes, "mode": a.mode, "max_usd": a.max_usd,
                        "max_steps": a.max_steps, "mood_judge": not a.no_judge, "review": a.review,
                        "attacker_effort": a.attacker_effort, "judge_model": a.judge_model,
                        "concurrency": a.concurrency})
    ap_ = Autoplay(tracer, defender, attacker=attacker, win_judge=win_judge, reviewer=reviewer,
                   budget=Budget(a.max_usd), max_steps=a.max_steps, use_judge=False if a.no_judge else None,
                   log=lambda s: print(s, file=sys.stderr, flush=True))
    eps = ap_.run(specs, a.concurrency)
    if ap_.stopped:
        print(f"# stopped early: Claude spend ${ap_.budget.spent:.4f} reached --max-usd {a.max_usd}", file=sys.stderr)
    print(f"# {len(eps)} episodes, Claude spend ${ap_.budget.spent:.4f} -> {out}", file=sys.stderr)
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
