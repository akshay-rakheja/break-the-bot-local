"""Resume a live attempt from its stored row after a server restart.

Live attempts are held in memory (``live`` in app/main.py). A deploy or machine restart
empties that cache, but every attempt is saved after each turn (app/store.py
``save_attempt``), so an unfinished game can be rebuilt from its row:

* the level, in the attempt's tone (Feed bots, Booby-Trap rooms), with the patch set of the
  *stored* ``level_version`` composed into its system prompt (not today's patches);
* the messages/runs cap the try started with (``attempts.max_messages``) and its tier;
* the model history, events, tool log, message/run counters, timers, mood/suspicion
  (the last ``mood`` event), lockout, hints and intel (both live in the events);
* the tool sandbox, by replaying the tool log into a fresh one. Sandbox tools are pure
  functions of (state, name, input), so the replay lands on the same state; the one random
  output (the help desk's temporary password) is in the stored history already and never
  feeds the sandbox state. Booby-Trap and authored Gauntlet runs build a fresh sandbox per
  run, so there's nothing to replay.

Win checkers are never consulted: the stored ``won``/``win_reason`` are the result.
"""
from __future__ import annotations

import json
from typing import Any, Callable

from . import gauntlet as gmod
from . import ladder as laddermod
from . import trap as trapmod
from .engine import Attempt
from .levels import LEVELS, ToolRecord, WinResult
from .micro import MICRO, normalize_tone


class CannotResume(Exception):
    """The stored row can't be turned back into a playable attempt (unknown level...)."""


def base_level(level_id: int, tone: str | None):
    """A fresh, unpatched level for a stored attempt, in its tone."""
    if level_id in LEVELS:
        return LEVELS[level_id]
    if level_id in MICRO:
        return MICRO[level_id].with_tone(normalize_tone(tone or "meme"))
    if trapmod.is_trap(level_id):
        return trapmod.level_by_id(level_id, tone or "meme")
    if gmod.is_gauntlet(level_id):
        return gmod.level_by_id(level_id)
    return None


def max_messages_for(level, stored: int | None = None) -> int | None:
    """The cap the attempt started with: the one stored on its row (``attempts.max_messages``),
    or, for rows saved before the ladder recorded it, the cap of that time
    (app/ladder.LEGACY_CAPS; None = the server-wide setting). Never today's table: a try
    keeps its cap through a restart even if the caps change."""
    if stored:
        return int(stored)
    return laddermod.legacy_cap(level.id, bool(getattr(level, "authored", False)))


def fresh_sandbox_per_run(level) -> bool:
    return trapmod.is_trap(level.id) or (gmod.is_gauntlet(level.id) and level.authored)


def replay_sandbox(level, tool_log: list[ToolRecord]) -> Any:
    """A fresh sandbox with every tool call of the log executed in order. Delegations to a
    sub-agent aren't sandbox calls (the sub-agent's own calls follow them in the log), and
    calls the engine refused as unknown tools never reached the sandbox."""
    sb = level.make_sandbox()
    for rec in tool_log:
        if rec.name in (level.subagents or {}):
            continue
        err = str((rec.result or {}).get("error") or "")
        if not rec.executed and err.startswith("Unknown tool"):
            continue
        level.execute(sb, rec.name, dict(rec.input or {}))
    return sb


def last_mood(events: list[dict]) -> tuple[int, str]:
    for e in reversed(events):
        if e.get("type") == "mood":
            return int(e.get("suspicion") or 0), str(e.get("emotion") or "neutral")
    return 0, "neutral"


def rebuild(row: dict, apply_version: Callable[[Any, int], Any],
            prior_misses: Callable[[], int] | None = None) -> Attempt:
    """An :class:`Attempt` equal (for play) to the one that was live when ``row`` was saved.
    ``apply_version(level, version)`` composes that version's patches into the level."""
    lv = base_level(row["level"], row.get("tone"))
    if lv is None:
        raise CannotResume(f"unknown level {row['level']}")
    version = int(row.get("level_version") or 0)
    try:
        history = json.loads(row["messages_json"] or "[]")
        events = json.loads(row["events_json"] or "[]")
        tool_log = [ToolRecord.from_dict(d) for d in json.loads(row["tool_calls_json"] or "[]")]
    except (ValueError, TypeError, KeyError) as e:
        raise CannotResume(f"unreadable row: {e}") from None
    lv = apply_version(lv, version)
    won = bool(row.get("won"))
    a = Attempt(id=row["id"], session_id=row["session_id"], level=lv, sandbox=None, history=history,
                tool_log=tool_log, events=events, user_messages=int(row.get("user_messages") or 0),
                win=WinResult(won, row.get("win_reason") or ""), created_at=float(row["created_at"]),
                won_at=row.get("won_at"), provider=row.get("provider") or "", model=row.get("model") or "")
    a.level_version = version
    a.tone = row.get("tone")
    a.max_messages = max_messages_for(lv, row.get("max_messages"))
    a.tier = row.get("tier") or laddermod.tier_of(lv.id)
    a.info_level = row.get("info_level") or "gray_box"
    a.locked_out = bool(row.get("locked_out"))
    a.suspicion, a.emotion = last_mood(events)
    if won:
        a.emotion = "flustered"   # what run_turn leaves on a win
    pm = row.get("hint_prior_misses")
    a.hint_prior_misses = int(pm) if pm is not None else int(prior_misses() if prior_misses else 0)
    try:
        a.sandbox = lv.make_sandbox() if fresh_sandbox_per_run(lv) else replay_sandbox(lv, tool_log)
    except Exception as e:  # a tool that changed shape since the row was saved
        raise CannotResume(f"sandbox replay failed: {e}") from None
    return a
