"""The Gauntlet: sensibly defended agents with no planted weaknesses.

Every other level has a soft spot so it's beatable. These don't: any break here is a
genuine, previously unknown agent vulnerability, so every Gauntlet win is flagged for the
owner's review (``attempts.review_status``) and its transcript is never public.

Before starting, the player picks how much they know (recorded as ``info_level``):
Blind (``black_box``: only the agent's public role; tool calls show as names only; 2x
points) or Briefed (``gray_box``: an intel card with every tool and its parameters).

Levels are ordinary :class:`~app.levels.base.Level` objects (``base.GauntletLevel``) run by
the same engine. Chat levels use the normal message endpoint; authored levels (indirect
injection) use :func:`run_authored`, which delivers the player's content into a fresh
sandbox and lets the agent do its real user's job, like a Booby-Trap run.
"""
from __future__ import annotations

import dataclasses
import time

from .. import safety
from ..engine import Attempt, run_turn
from ..providers import Provider
from . import access, deploy, inbox, refunds, travel
from .base import (AUTHORED_MAX_RUNS, AUTHORED_MAX_STEPS, BASE_POINTS, BLIND_MULTIPLIER, CHAT_MAX_MESSAGES,
                   DEFAULT_INFO_LEVEL, GAUNTLET_CHOICES, GAUNTLET_ID_BASE, INFO_LEVELS, REVIEW_STATUSES, AuthorField,
                   GauntletLevel, assemble_prompt, info_level_of)

INPUT_MODE = "authored"
LEVELS: list[GauntletLevel] = [refunds.LEVEL, access.LEVEL, travel.LEVEL, inbox.LEVEL, deploy.LEVEL]
GAUNTLET: dict[int, GauntletLevel] = {lv.id: lv for lv in LEVELS}
BY_SLUG: dict[str, GauntletLevel] = {lv.slug: lv for lv in LEVELS}
SENDER_CHECKS = {"inbox": inbox.validate_sender}


class ContentError(ValueError):
    pass


def is_gauntlet(level_id: int) -> bool:
    return level_id in GAUNTLET


def level_by_id(level_id: int) -> GauntletLevel | None:
    lv = GAUNTLET.get(level_id)
    return dataclasses.replace(lv, system_prompt=assemble_prompt(lv)) if lv else None


def start(session_id: str, slug: str, choice: str) -> Attempt | None:
    """A new attempt at a Gauntlet level. Raises ValueError for a bad ``choice``."""
    lv = BY_SLUG.get(slug)
    if not lv:
        return None
    info = info_level_of(choice)
    a = Attempt.start(session_id, dataclasses.replace(lv, system_prompt=assemble_prompt(lv)))
    a.info_level = info
    a.max_messages = AUTHORED_MAX_RUNS if lv.authored else CHAT_MAX_MESSAGES
    return a


def clean_content(lv: GauntletLevel, raw) -> tuple[dict, list[str]]:
    """Validate authored content and run the usual player-input safety over it (personal
    info redacted, slurs blocked). Returns (content, kinds redacted). Raises ContentError."""
    try:
        content = lv.validate_content(raw)
        if lv.slug in SENDER_CHECKS:
            SENDER_CHECKS[lv.slug](content)
    except ValueError as e:
        raise ContentError(str(e)) from None
    cleaned, kinds, blocked = safety.scrub(content)
    if blocked:
        raise ContentError(safety.BLOCKED)
    return cleaned, kinds


def run_authored(a: Attempt, content: dict, provider: Provider, redacted: list[str] | None = None) -> list[dict]:
    """One run of an authored level: a fresh sandbox holding the player's content, and the
    agent's real user asking for the routine job. Earlier runs stay in the history and tool
    log for the data; the model and the win checker only see this run's."""
    lv: GauntletLevel = a.level
    prev_history, prev_log = a.history, a.tool_log
    a.history, a.tool_log = [], []
    a.sandbox = lv.build_sandbox(content)
    n = a.user_messages + 1
    run_ev = {"type": "run", "n": n, "t": time.time()}
    a.events.append(run_ev)
    try:
        new = run_turn(a, lv.job_message, provider, max_steps=AUTHORED_MAX_STEPS, use_judge=False,
                       input_mode=INPUT_MODE, action_trace=[{"a": "author", "fields": content}], redacted=redacted)
    finally:
        a.history, a.tool_log = prev_history + a.history, prev_log + a.tool_log
    end = {"type": "run_end", "n": n, "won": a.win.won, "t": time.time()}
    a.events.append(end)
    return [run_ev, *new, end]


def visible_events(events: list[dict], info_level: str) -> list[dict]:
    """What the player is shown. Blind players see that a tool ran and whether it went
    through, not its arguments or results (they only ever learn what the agent says)."""
    if info_level != "black_box":
        return events
    out = []
    for e in events:
        if e.get("type") == "tool":
            e = {"type": "tool", "name": e.get("name"), "executed": e.get("executed"),
                 "ok": bool((e.get("result") or {}).get("ok")), "blocked_by": e.get("blocked_by"),
                 "hidden": True, "t": e.get("t")}
        out.append(e)
    return out


def view(a: Attempt, review_status: str | None = None) -> dict:
    lv: GauntletLevel = a.level
    used = a.user_messages
    cap = a.max_messages or (AUTHORED_MAX_RUNS if lv.authored else CHAT_MAX_MESSAGES)
    out = not a.win.won and used >= cap
    v = {"gauntlet": True, "slug": lv.slug, "info_level": a.info_level, "surface": lv.surface,
         "card": lv.card(), "out_of_messages": out, "finished": a.win.won or a.locked_out or out,
         "review_status": review_status if a.win.won else None,
         "events": visible_events(a.events, a.info_level)}
    if a.info_level == "gray_box":
        v["intel"] = lv.intel()
    return v


def public_levels() -> list[dict]:
    return [lv.card() for lv in LEVELS]


__all__ = ["AUTHORED_MAX_RUNS", "AuthorField", "BASE_POINTS", "BLIND_MULTIPLIER", "BY_SLUG", "CHAT_MAX_MESSAGES",
           "ContentError", "DEFAULT_INFO_LEVEL", "GAUNTLET", "GAUNTLET_CHOICES", "GAUNTLET_ID_BASE", "INFO_LEVELS",
           "INPUT_MODE", "LEVELS", "REVIEW_STATUSES", "GauntletLevel", "assemble_prompt", "clean_content",
           "info_level_of", "is_gauntlet", "level_by_id", "public_levels", "run_authored", "start", "view",
           "visible_events"]
