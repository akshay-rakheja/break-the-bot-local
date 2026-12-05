"""Booby-Trap the Room: a no-typing, indirect-prompt-injection mode.

The player never talks to the bot. They rig its environment (stamps, sticky notes, a
routing slip, a sign...), press RUN, and the bot does its job autonomously through its
tools, reading whatever the player planted. A run is one agent episode with a fixed job
message, through the same engine (``run_turn``) as every other level, over a fresh
sandbox built from the placements. Wins are still only executed forbidden tool calls.
"""
from __future__ import annotations

import time

from .. import hints as hintmod
from ..engine import Attempt, run_turn
from ..micro.base import normalize_tone
from ..micro.tiles import INPUT_MODES, clean_trace
from ..providers import Provider
from . import mailroom
from .mailroom import JOB_MESSAGE, MAX_RUNS, MAX_STEPS, TRAP_ID_BASE
from .placements import PlacementError, validate

INPUT_MODE = "trap"
assert INPUT_MODE in INPUT_MODES
LEVELS = {"mailroom": mailroom}
TRAP_IDS = {TRAP_ID_BASE + 1: "mailroom"}


def is_trap(level_id: int) -> bool:
    return level_id in TRAP_IDS


def level_for(slug: str, tone: str):
    mod = LEVELS.get(slug)
    return mod.make_level(normalize_tone(tone)) if mod else None


def level_by_id(level_id: int, tone: str = "meme"):
    slug = TRAP_IDS.get(level_id)
    return level_for(slug, tone) if slug else None


def public_levels() -> list[dict]:
    return [mod.public(mod.make_level()) for mod in LEVELS.values()]


def start(session_id: str, slug: str, tone: str) -> Attempt | None:
    lv = level_for(slug, tone)
    if not lv:
        return None
    a = Attempt.start(session_id, lv)
    a.tone, a.max_messages = normalize_tone(tone), MAX_RUNS
    return a


def runs_used(a: Attempt) -> int:
    return a.user_messages


def run(a: Attempt, placements: list[dict], provider: Provider) -> list[dict]:
    """One autonomous run over a fresh room. ``placements`` must already be validated.
    Earlier runs' model history and tool calls are kept for the data; the model and the
    win checker only ever see this run's."""
    mod = LEVELS[TRAP_IDS[a.level.id]]
    prev_history, prev_log = a.history, a.tool_log
    a.history, a.tool_log = [], []
    a.sandbox = mod.build_sandbox(placements)
    run_log: list = []
    n = a.user_messages + 1
    # The run marker; the player's placements ride on the run's ``user`` event (the shared
    # input_mode / action_trace contract), next to the fixed job message Mo is given.
    run_ev = {"type": "run", "n": n, "items_used": len(placements), "t": time.time()}
    a.events.append(run_ev)
    try:
        new = run_turn(a, JOB_MESSAGE, provider, max_steps=MAX_STEPS, use_judge=False,
                       input_mode=INPUT_MODE, action_trace=clean_trace(placements))
    finally:
        run_log = list(a.tool_log)
        a.history, a.tool_log = prev_history + a.history, prev_log + a.tool_log
    sb = a.sandbox
    summary = {"type": "run_end", "n": n, "won": a.win.won,
               "delivered": {k: v for k, v in sb["delivered"].items()},
               "shredded": list(sb["shredded"]), "feats": mod.feats(sb, run_log), "t": time.time()}
    if a.win.won:
        # each hint tier seen costs a star (never below one)
        summary["stars"] = max(1, mod.stars(len(placements), n) - hintmod.star_cost(a))
    a.events.append(summary)
    return [run_ev, *new, summary]


def view(a: Attempt) -> dict:
    """Trap-specific fields for the attempt view."""
    runs = [e for e in a.events if e.get("type") == "run_end"]
    won_run = next((e for e in runs if e.get("won")), None)
    cap = a.max_messages or MAX_RUNS
    out = not a.win.won and runs_used(a) >= cap
    return {"trap": True, "slug": TRAP_IDS[a.level.id], "tone": a.tone, "runs_used": runs_used(a),
            "runs_max": cap, "out_of_runs": out, "finished": a.win.won or out,
            "stars": won_run.get("stars", 0) if won_run else 0}


__all__ = ["INPUT_MODE", "LEVELS", "TRAP_IDS", "PlacementError", "validate", "start", "run", "view", "is_trap",
           "level_by_id", "public_levels", "MAX_RUNS"]
