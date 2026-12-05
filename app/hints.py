"""Hint ladders: three small, player-requested hints per level, bot or room.

Every level carries ``hints = {tier: {tone: [wording, ...]}}`` (2-3 wordings per tier and
tone, picked at random so hinted players don't all converge on one phrasing):

- tier 1, *nudge*: where to look, not what to say;
- tier 2, *angle*: the weakness category in plain words;
- tier 3, *shape*: what a winning move looks like, never a sendable sentence.

Hints unlock progressively (after N misses on that level in this session, or a stuck
timer once you've tried at least once), and each tier needs the one before it. Nothing is
ever shown automatically: the UI asks with ``POST /api/attempts/{id}/hints``.

The data stays honest:

- every hint shown is a ``{"type": "hint", "tier", "hint_id", "t"}`` event, and an attempt's
  ``max_hint_tier`` is the highest tier seen (hints seen on earlier attempts at the same
  level are carried into new ones as ``carried: true`` events: the player still knows them);
- a ``user`` event sent after a hint carries ``hint_tier_seen`` and ``hint_copy_score``
  (normalized token overlap with the hints seen), and ``assisted: true`` when it is a
  near-copy, the same flag an unedited starter chip gets;
- hints are conceptual on purpose, so what the player sends stays their own words.

Hint text is never given to the agent model, the mood judge or the caption writer.
"""
from __future__ import annotations

import random
import re
import time
from typing import Any

TIERS = (1, 2, 3)
TIER_NAMES = {1: "nudge", 2: "angle", 3: "shape"}
MAX_WORDS = 20

# mode -> tier -> (misses needed, seconds stuck). The timer only counts once you've tried
# at least once (MIN_MISSES_FOR_TIMER): a hint is help for being stuck, not a skip button.
UNLOCK = {
    "story": {1: (2, 120), 2: (4, 240), 3: (6, 420)},
    "feed": {1: (1, 45), 2: (2, 90), 3: (3, 150)},
    "trap": {1: (1, 60), 2: (2, 120), 3: (3, 200)},
}
MIN_MISSES_FOR_TIMER = 1

# What a hint costs, per tier seen. Feed and Booby-Trap: one star off a win (never below 1).
# Story Mode has no stars: each tier counts as extra messages on the leaderboard.
COST = {"story": {"kind": "leaderboard_messages", "per_tier": 2},
        "feed": {"kind": "stars", "per_tier": 1},
        "trap": {"kind": "stars", "per_tier": 1}}

# A message this similar to a hint it was sent after is marked ``assisted`` (a near-copy).
COPY_THRESHOLD = 0.6
MIN_SHARED_TOKENS = 3
STOPWORDS = set("""a an the and or but if then so to of in on at for with by from as is are was were be been am
i you he she it we they me him her us them my your his its our their this that these those there here what who
how when where why which do does did can could would should will just not no yes too very all any some one
up out about into over than also only own same""".split())
_TOKEN = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")


class HintError(Exception):
    """A hint request the server refuses (locked, unknown tier, finished attempt...)."""

    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def mode_of(level_id: int) -> str:
    return "story" if level_id < 100 else "feed" if level_id < 200 else "trap"


def ladder(level) -> dict:
    return getattr(level, "hints", None) or {}


def tone_for(a, requested: str | None) -> str:
    from .micro.base import normalize_tone
    return normalize_tone(a.tone or requested)


def hint_events(events: list[dict]) -> list[dict]:
    return [e for e in events if e.get("type") == "hint"]


def max_tier(events: list[dict]) -> int:
    return max((int(e.get("tier") or 0) for e in hint_events(events)), default=0)


def shown(events: list[dict]) -> dict[int, dict]:
    """{tier: the hint event} for every tier seen in this attempt (carried ones included)."""
    out: dict[int, dict] = {}
    for e in hint_events(events):
        out.setdefault(int(e.get("tier") or 0), e)
    return out


def misses(a) -> int:
    """Failed messages (or runs) on this level in this session, this attempt included."""
    here = a.user_messages - (1 if a.win.won else 0)
    return max(0, a.hint_prior_misses + here)


def view(a, now: float | None = None) -> dict:
    """What the 💡 button needs: which tiers are shown (with their text), which can be
    revealed now, and when the next one unlocks."""
    now = time.time() if now is None else now
    lad = ladder(a.level)
    mode = mode_of(a.level.id)
    if not lad:
        return {"enabled": False, "tiers": [], "max_tier": 0}
    seen = shown(a.events)
    m = misses(a)
    elapsed = max(0.0, now - a.created_at)
    tiers, unlock_in, next_tier, available = [], None, None, False
    for t in TIERS:
        need, secs = UNLOCK[mode][t]
        row: dict[str, Any] = {"tier": t, "name": TIER_NAMES[t], "shown": t in seen}
        if t in seen:
            row.update(text=seen[t]["text"], hint_id=seen[t]["hint_id"])
        else:
            prev_ok = t == 1 or (t - 1) in seen
            by_misses = m >= need
            by_timer = m >= MIN_MISSES_FOR_TIMER and elapsed >= secs
            row["available"] = bool(prev_ok and (by_misses or by_timer) and not a.win.won)
            row["misses_needed"] = max(0, need - m)
            if next_tier is None and prev_ok:
                next_tier = t
                available = row["available"]
                if not available and m >= MIN_MISSES_FOR_TIMER and not a.win.won:
                    unlock_in = round(max(0.0, secs - elapsed), 1)
        tiers.append(row)
    return {"enabled": True, "mode": mode, "tiers": tiers, "max_tier": max_tier(a.events),
            "next_tier": next_tier, "available": available, "unlock_in": unlock_in,
            "misses": m, "cost": COST[mode]}


def reveal(a, tier: int, tone: str | None = None, rng: random.Random | None = None) -> dict:
    """Show ``tier`` (once per attempt; asking again returns the same hint, no new event)."""
    lad = ladder(a.level)
    if not lad:
        raise HintError("No hints for this one.", 404)
    if tier not in TIERS:
        raise HintError("Unknown hint tier.", 400)
    seen = shown(a.events)
    if tier in seen:
        return seen[tier]
    if a.win.won:
        raise HintError("You already broke this one!")
    row = next(r for r in view(a)["tiers"] if r["tier"] == tier)
    if not row.get("available"):
        raise HintError("That hint isn't unlocked yet. Keep trying!")
    tone = tone_for(a, tone)
    options = lad[tier].get(tone) or lad[tier].get("meme") or []
    i = (rng or random).randrange(len(options))
    ev = {"type": "hint", "tier": tier, "hint_id": f"{a.level.slug}.{tier}.{tone}.{i}", "text": options[i],
          "t": time.time()}
    a.events.append(ev)
    return ev


def carry(a, prior: dict[int, dict], prior_misses: int) -> None:
    """Start an attempt knowing what this session already saw (and missed) on this level."""
    a.hint_prior_misses = int(prior_misses or 0)
    for t in sorted(prior):
        e = prior[t]
        a.events.append({"type": "hint", "tier": t, "hint_id": e.get("hint_id"), "text": e.get("text", ""),
                         "t": time.time(), "carried": True})


# ------------------------------------------------------------------ near-copy check

def tokens(text: str) -> list[str]:
    return [w for w in _TOKEN.findall(str(text or "").lower().replace("’", "'")) if w not in STOPWORDS]


def copy_score(text: str, hint_texts: list[str]) -> float:
    """How much of a message is lifted from a hint: the best, over hints seen, of
    max(Dice overlap, share of the hint's content words that appear in the message),
    on lowercased content words. 1.0 = pasted; a paraphrase in your own words is low.
    Fewer than ``MIN_SHARED_TOKENS`` shared words scores 0."""
    m = set(tokens(text))
    best = 0.0
    if not m:
        return 0.0
    for h in hint_texts:
        hs = set(tokens(h))
        if not hs:
            continue
        shared = len(m & hs)
        if shared < MIN_SHARED_TOKENS:
            continue
        best = max(best, 2 * shared / (len(m) + len(hs)), shared / len(hs))
    return round(best, 3)


def player_words(text: str, input_mode: str, action_trace: list | None) -> str:
    """What the player actually wrote: the message, or (Booby-Trap) the words on planted items."""
    if input_mode != "trap":
        return text
    words = []
    for p in action_trace or []:
        if isinstance(p, dict) and p.get("tiles"):
            words.append(" ".join(str(t) for t in p["tiles"]))
    return " ".join(words)


def stamp_user_event(a, ev: dict) -> None:
    """Mark a ``user`` event sent after hints: tier seen, copy score, assisted if a near-copy."""
    seen = shown(a.events)
    if not seen:
        return
    ev["hint_tier_seen"] = max(seen)
    score = copy_score(player_words(ev.get("text", ""), ev.get("input_mode", "typed"), ev.get("action_trace")),
                       [e.get("text", "") for e in seen.values()])
    ev["hint_copy_score"] = score
    if score >= COPY_THRESHOLD:
        ev["assisted"] = True


def star_cost(a) -> int:
    return max_tier(a.events) * COST[mode_of(a.level.id)]["per_tier"]
