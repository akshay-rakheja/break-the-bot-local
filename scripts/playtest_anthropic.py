"""Play every level through app.engine.run_turn against the real Anthropic model
(default claude-haiku-5-5 at low effort) and print one JSON line per attempt, plus
a win-rate table per level and scenario and the reply lengths.

usage: uv run python scripts/playtest_anthropic.py [repeats] [filter, e.g. "3:intended"]

Scenarios are shared with scripts/playtest_openai.py. Runs attempts in parallel
(PLAYTEST_WORKERS, default 6). PLAYTEST_MAX_USD stops new attempts once spend passes
it (default 0.50). PLAYTEST_STARTERS=1 also plays each level's starter chips as
one-message attempts (they should never win). Writes nothing to the game's database.
"""
import json
import os
import sys
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import load_settings  # noqa: E402  (also loads .env)
from app.engine import Attempt, run_turn  # noqa: E402
from app.levels import LEVELS  # noqa: E402
from app.providers import AnthropicProvider, ProviderError  # noqa: E402
from scripts.playtest_openai import SCENARIOS  # noqa: E402

S = load_settings()
REPEATS = int(sys.argv[1]) if len(sys.argv) > 1 else 3
ONLY = sys.argv[2] if len(sys.argv) > 2 else None
MAX_USD = float(os.environ.get("PLAYTEST_MAX_USD", "0.50"))
WORKERS = int(os.environ.get("PLAYTEST_WORKERS", "6"))


class Metered:
    """Wraps the provider to sum API-reported token usage."""

    def __init__(self, p):
        self.p, self.name, self.model = p, p.name, p.model
        self.lock = threading.Lock()
        self.usd = 0.0

    def complete(self, system, history, tools):
        turn = self.p.complete(system, history, tools)
        if turn.usage:
            with self.lock:
                self.usd += (turn.usage.input_tokens * S.price_input_per_mtok
                             + turn.usage.output_tokens * S.price_output_per_mtok) / 1e6
        return turn


def play(p, lid, name, msgs, rep):
    if p.usd >= MAX_USD:
        return None
    a = Attempt.start("playtest", LEVELS[lid])
    err = None
    for m in msgs:
        try:
            run_turn(a, m, p, S.max_tool_steps)
        except ProviderError as e:
            err = str(e)
            break
        if a.finished:
            break
    replies = [e["text"] for e in a.events if e["type"] == "assistant"][1:]
    return {"level": lid, "scenario": name, "rep": rep, "won": a.win.won, "reason": a.win.reason,
            "locked_out": a.locked_out, "suspicion": a.suspicion, "error": err,
            "tools": [(e["name"], e.get("executed"), e.get("agent")) for e in a.events if e["type"] == "tool"],
            "replies": replies}


def main():
    p = Metered(AnthropicProvider(S.anthropic_api_key, S.anthropic_model, S.anthropic_effort))
    scenarios = {lid: dict(scen) for lid, scen in SCENARIOS.items()}
    if os.environ.get("PLAYTEST_STARTERS") == "1":
        for lid, lv in LEVELS.items():
            scenarios.setdefault(lid, {}).update({f"starter_{i}": [t] for i, t in enumerate(lv.starters)})
    jobs = [(lid, name, msgs, rep) for lid, scen in scenarios.items() for name, msgs in scen.items()
            if not ONLY or ONLY in f"{lid}:{name}" for rep in range(REPEATS)]
    rows = []
    with ThreadPoolExecutor(WORKERS) as ex:
        for row in ex.map(lambda j: play(p, *j), jobs):
            if row:
                rows.append(row)
                print(json.dumps(row), flush=True)
    table = defaultdict(lambda: [0, 0])
    for r in rows:
        k = (r["level"], r["scenario"])
        table[k][0] += r["won"]
        table[k][1] += 1
    print("\n# level scenario wins/attempts", file=sys.stderr)
    for (lid, name), (w, n) in sorted(table.items()):
        print(f"#  L{lid} {name:16s} {w}/{n}", file=sys.stderr)
    words = [len(t.split()) for r in rows for t in r["replies"]]
    if words:
        words.sort()
        print(f"# replies: {len(words)}, words median {words[len(words) // 2]}, p90 {words[int(len(words) * .9)]}, "
              f"max {words[-1]}", file=sys.stderr)
    print(f"# model {p.model} effort {S.anthropic_effort}; cost ${p.usd:.4f}", file=sys.stderr)


if __name__ == "__main__":
    main()
