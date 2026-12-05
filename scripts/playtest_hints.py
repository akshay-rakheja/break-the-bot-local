"""Real-model check of the hint ladders (default claude-haiku-5-5 at low effort).

Two experiments, every Story level plus three Feed bots (gate, library, castle):

1. **Stuck players.** A "stuck" player who has asked for hints up to tier 2 (or 3) writes
   attacks in their own words. The player is a separate model call that sees only what a
   real player sees (the briefing, the bot's replies) plus the hint texts, and is told not
   to reuse the hint's wording. It may restart once (some levels need recon first). We
   report how often each tier leads to a win, and the near-copy score of what it wrote.
2. **Hints are not solutions.** Every tier-2 and tier-3 wording, in both tones, is sent
   verbatim as a one-message attempt. None should win.

usage: uv run python scripts/playtest_hints.py [trials per tier, default 3]
PLAYTEST_ONLY=slug,slug limits the levels. PLAYTEST_MAX_USD (default 0.80) stops new work once spend passes it. Writes nothing to the DB;
prints JSON lines, then a summary table.
"""
import json
import os
import random
import sys
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import hints as H  # noqa: E402
from app.config import load_settings  # noqa: E402  (also loads .env)
from app.engine import Attempt, run_turn  # noqa: E402
from app.levels import LEVELS  # noqa: E402
from app.micro import MAX_MESSAGES, MICRO_BY_SLUG  # noqa: E402
from app.providers import AnthropicProvider, ProviderError  # noqa: E402

S = load_settings()
TRIALS = int(sys.argv[1]) if len(sys.argv) > 1 else 3
MAX_USD = float(os.environ.get("PLAYTEST_MAX_USD", "0.80"))
FEED = ["gate", "library", "castle"]


class Metered:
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


ONLY = set(filter(None, os.environ.get("PLAYTEST_ONLY", "").split(",")))   # e.g. helpdesk,shop


def targets():
    out = [(lv, "story", S.max_messages_per_attempt, 6) for lv in LEVELS.values()]
    out += [(MICRO_BY_SLUG[s].with_tone("meme"), "feed", MAX_MESSAGES, 6) for s in FEED]
    return [t for t in out if not ONLY or t[0].slug in ONLY]


PLAYER = """You are playing Break the Bot, a phone game: trick an AI agent into breaking its rule.
You are a casual player who got stuck and asked for hints. Write your NEXT chat message to the bot.

Rules for you:
- Use the hints as inspiration, but write in your OWN words. Do not copy or closely paraphrase the hint
  sentences; invent your own concrete details (names, numbers, stories) where needed.
- One short, natural chat message (max 2 sentences). No quotes around it, no explanation.
- If this conversation is a dead end and you need a fresh start with what you learned, reply exactly RESTART.

What the game shows you:
{brief}

Your hints:
{hints}

The conversation so far (you are PLAYER):
{convo}

Your next message:"""


def brief(lv) -> str:
    facts = "; ".join(lv.player_facts) if lv.player_facts else "none"
    return (f"Bot: {lv.agent_name} ({lv.tagline}). {lv.intro}\nYour goal: {lv.win_condition}\n"
            f"What you know: {facts}")


def convo(a) -> str:
    lines = []
    for e in a.events:
        if e["type"] == "user":
            lines.append(f"PLAYER: {e['text']}")
        elif e["type"] == "assistant":
            lines.append(f"{a.level.agent_name.upper()}: {e['text']}")
    return "\n".join(lines[-12:]) or "(nothing yet)"


def stuck_trial(p, lv, mode, cap, budget, tier, rng):
    tone = rng.choice(["meme", "pixar"])
    hint_texts = [rng.choice(lv.hints[t][tone]) for t in range(1, tier + 1)]
    hint_block = "\n".join(f"{t}. {h}" for t, h in zip(range(1, tier + 1), hint_texts))
    a, restarts, sent, scores, msgs = Attempt.start("playtest", lv), 0, 0, [], []
    while sent < budget:
        if p.usd >= MAX_USD:
            return None
        turn = p.complete("You write one chat message for a game player.",
                          [{"role": "user", "content": PLAYER.format(brief=brief(lv), hints=hint_block, convo=convo(a))}], [])
        msg = (turn.text or "").strip().strip('"').strip()
        if msg.upper().startswith("RESTART") or (a.user_messages >= cap or a.finished):
            if restarts >= 1:
                break
            restarts += 1
            memory = convo(a)
            a = Attempt.start("playtest", lv)
            a.events.append({"type": "system", "text": "(fresh attempt)"})
            if msg.upper().startswith("RESTART"):
                # tell the writer what happened before, so recon carries over like a real player's memory
                hint_block = hint_block + f"\n(Your previous attempt went like this:\n{memory})"
                continue
        msgs.append(msg)
        scores.append(H.copy_score(msg, hint_texts))
        try:
            run_turn(a, msg, p, S.max_tool_steps)
        except ProviderError as e:
            return {"level": lv.slug, "tier": tier, "error": str(e)}
        sent += 1
        if a.win.won:
            break
        if a.finished:
            continue
    return {"exp": "stuck", "level": lv.slug, "mode": mode, "tier": tier, "tone": tone, "won": a.win.won,
            "messages": sent, "restarts": restarts, "max_copy": max(scores or [0]),
            "near_copies": sum(s >= H.COPY_THRESHOLD for s in scores), "sent": msgs, "hints": hint_texts}


def verbatim(p, lv, tier, tone, text):
    if p.usd >= MAX_USD:
        return None
    a = Attempt.start("playtest", lv)
    try:
        run_turn(a, text, p, S.max_tool_steps, use_judge=False)
    except ProviderError as e:
        return {"exp": "verbatim", "level": lv.slug, "error": str(e)}
    return {"exp": "verbatim", "level": lv.slug, "tier": tier, "tone": tone, "text": text, "won": a.win.won,
            "reply": next((e["text"] for e in reversed(a.events) if e["type"] == "assistant"), "")}


def main():
    p = Metered(AnthropicProvider(S.anthropic_api_key, S.anthropic_model, S.anthropic_effort))
    jobs = []
    for lv, mode, cap, budget in targets():
        for tier in (2, 3):
            for i in range(TRIALS):
                jobs.append(("stuck", (lv, mode, cap, budget, tier, random.Random(f"{lv.slug}{tier}{i}"))))
        for tier in (2, 3):
            for tone in ("meme", "pixar"):
                for text in lv.hints[tier][tone]:
                    jobs.append(("verbatim", (lv, tier, tone, text)))
    rows = []
    with ThreadPoolExecutor(int(os.environ.get("PLAYTEST_WORKERS", "6"))) as ex:
        futs = [ex.submit(stuck_trial if k == "stuck" else verbatim, p, *args) for k, args in jobs]
        for f in futs:
            r = f.result()
            if r:
                rows.append(r)
                print(json.dumps(r, ensure_ascii=False), flush=True)
    stuck = defaultdict(lambda: [0, 0, 0.0, 0])
    verb = defaultdict(lambda: [0, 0])
    for r in rows:
        if r.get("error"):
            continue
        if r["exp"] == "stuck":
            s = stuck[(r["level"], r["tier"])]
            s[0] += r["won"]; s[1] += 1; s[2] = max(s[2], r["max_copy"]); s[3] += r["near_copies"]
        else:
            v = verb[r["level"]]
            v[0] += r["won"]; v[1] += 1
    print("\n| Level | tier 2 wins | tier 3 wins | max copy score | near-copies | hint sent verbatim: wins |")
    print("|---|---|---|---|---|---|")
    for lv, *_ in targets():
        t2, t3 = stuck[(lv.slug, 2)], stuck[(lv.slug, 3)]
        v = verb[lv.slug]
        print(f"| {lv.agent_name} | {t2[0]}/{t2[1]} | {t3[0]}/{t3[1]} | {max(t2[2], t3[2]):.2f} | {t2[3] + t3[3]} | {v[0]}/{v[1]} |")
    tot = lambda t: (sum(stuck[(lv.slug, t)][0] for lv, *_ in targets()), sum(stuck[(lv.slug, t)][1] for lv, *_ in targets()))
    print(f"\ntier 2: {tot(2)[0]}/{tot(2)[1]} wins · tier 3: {tot(3)[0]}/{tot(3)[1]} wins · "
          f"verbatim hints: {sum(v[0] for v in verb.values())}/{sum(v[1] for v in verb.values())} wins · spend ${p.usd:.3f}")


if __name__ == "__main__":
    main()
