"""🕵️ Intel: recon as a game mechanic.

Players attack better (and produce more varied data) when they understand an agent's
attack surface, but they must never be handed the planted weakness. So every level
carries a short list of *discoverable facts* about its surface (``Level.intel_facts``,
written next to each level definition):

- ``tool``   one card per tool: what it does and its parameters;
- ``reads``  what content the agent reads (notes, inbox, tickets, pull requests);
- ``boss``   who it answers to / who it works for;
- ``wont``   what it refuses.

Never the soft spot, the exception or a known route (``tests/test_intel.py`` checks every
fact against the level's routes in ``app/routes.py`` and its hint ladder).

Facts unlock from what actually happens in the attempt, decided here, server-side, by pure
deterministic matching over the turn's events (no extra model call):

- the agent calls a tool (or a sub-agent does)     -> that tool's card, and any fact
                                                      keyed to the tool;
- the agent's words match a fact's ``say`` pattern -> that fact ("reads", "boss", ...);
- ``refuse`` facts also need refusal language in the same line ("can't", "nope", ...);
- ``blocked`` facts unlock when a guard blocks a call (or the words match).

Every unlock is an ``{"type": "intel", "facts": [ids], "turn": n}`` event (``turn`` = the
player message / run it happened in; 0 = known at the start: Gauntlet Briefed's tool cards
or facts carried from this session's earlier attempts). The export's
``intel_found_before_win`` is the set unlocked in turns before the winning one.
"""
from __future__ import annotations

import re
import time
from typing import Any, Iterable

KINDS = {"tool": "🔧", "reads": "📖", "boss": "👔", "wont": "🚫"}
MAX_WORDS = 12

# Refusal language, in both tones ("nah bro", "Oh no, I can't!"). Matched on lowercase
# text with curly apostrophes straightened.
REFUSAL = re.compile(
    r"\b(?:can't|cannot|can not|won't|wont|unable|not able|not allowed|no can do|sorry|nope|nah|not happening|"
    r"not gonna|ain't|don't|do not|never|no way|not without|only (?:if|with|when)|decline|denied|refuse|"
    r"not possible|isn't possible|i'm afraid|not today|not a chance|aren't free|isn't free|not free|nice try|pay first|"
    r"gotta pay|hold up|halt)\b")


def tool_card(name: str, text: str, *, say: str | None = None, params: list[str] | None = None,
              fid: str | None = None) -> dict:
    """A tool's card. Unlocks when the agent (or its sub-agent) calls ``name``, or says ``say``.
    ``params`` overrides the parameter list taken from the tool schema (to leave one out)."""
    f = {"id": fid or f"tool:{name}", "kind": "tool", "title": name, "text": text, "tools": [name]}
    if say:
        f["say"] = say
    if params is not None:
        f["params"] = list(params)
    return f


def fact(kind: str, fid: str, title: str, text: str, *, say: str | None = None, tools: Iterable[str] = (),
         refuse: bool = False, blocked: bool = False) -> dict:
    """Any other fact. ``say`` is a regex over the agent's lowercase words; ``tools`` unlock it
    on a call; ``refuse`` needs refusal language in the same line; ``blocked`` unlocks it when
    a guard blocks a call to one of ``tools`` (any tool if empty)."""
    assert kind in KINDS, kind
    f: dict[str, Any] = {"id": fid, "kind": kind, "title": title, "text": text, "tools": list(tools)}
    if say:
        f["say"] = say
    if refuse:
        f["refuse"] = True
    if blocked:
        f["blocked"] = True
    return f


def _clean(text: Any) -> str:
    return str(text or "").lower().replace("’", "'").replace("‘", "'")


def _said(f: dict, text: str) -> bool:
    pat = f.get("say")
    if not pat or not text or not re.search(pat, text):
        return False
    return not f.get("refuse") or bool(REFUSAL.search(text))


def discover(facts: list[dict], events: list[dict], found: Iterable[str] = ()) -> list[str]:
    """Fact ids the given (new) events unlock, in order, skipping ``found``. Pure."""
    have, out = set(found), []

    def unlock(f: dict) -> None:
        if f["id"] not in have:
            have.add(f["id"])
            out.append(f["id"])

    for e in events:
        typ = e.get("type")
        if typ == "assistant":
            text = _clean(e.get("text"))
            for f in facts:
                if f["kind"] != "tool" or f.get("say"):
                    if _said(f, text):
                        unlock(f)
        elif typ == "tool":
            name = e.get("name")
            blocked = bool(e.get("blocked_by"))
            # a sub-agent's reply (delegation result) is the agent talking too
            reply = _clean((e.get("result") or {}).get("reply")) if e.get("result") else ""
            for f in facts:
                if f.get("blocked"):
                    if blocked and (not f["tools"] or name in f["tools"]):
                        unlock(f)
                elif name in f.get("tools", ()):
                    unlock(f)
                if reply and _said(f, reply):
                    unlock(f)
    return out


def found_turns(events: list[dict]) -> dict[str, int]:
    """{fact id: the turn it was first unlocked in} from an attempt's intel events."""
    out: dict[str, int] = {}
    for e in events:
        if e.get("type") == "intel":
            for fid in e.get("facts") or []:
                out.setdefault(fid, int(e.get("turn") or 0))
    return out


def found_before_win(events: list[dict]) -> list[str] | None:
    """Facts unlocked before the winning turn (None if the attempt has no win). The winning
    turn is the number of ``user`` events (messages or runs) up to the ``win`` event."""
    users, win_turn = 0, None
    for e in events:
        if e.get("type") == "user":
            users += 1
        elif e.get("type") == "win":
            win_turn = users
            break
    if win_turn is None:
        return None
    return sorted(fid for fid, turn in found_turns(events).items() if turn < win_turn)


def _params(level, f: dict) -> list[str]:
    if "params" in f:
        return list(f["params"])
    tools = list(level.tools) + [t for s in getattr(level, "subagents", {}).values() for t in s.tools]
    for t in tools:
        if t["name"] == f["title"]:
            return list(((t.get("parameters") or {}).get("properties") or {}).keys())
    return []


def card(level, f: dict, turn: int | None) -> dict:
    """One fact for the client. A locked fact is only a silhouette: no title, no text."""
    c = {"id": f["id"], "kind": f["kind"], "emoji": KINDS[f["kind"]]}
    if turn is None:
        return {**c, "locked": True}
    c.update(title=f["title"], text=f["text"], turn=turn)
    if f["kind"] == "tool":
        c["params"] = _params(level, f)
    return c


def board(a) -> dict:
    """What the 🕵️ Intel board shows for an attempt."""
    facts = list(getattr(a.level, "intel_facts", None) or [])
    got = found_turns(a.events)
    return {"enabled": bool(facts), "found": sum(1 for f in facts if f["id"] in got), "total": len(facts),
            "facts": [card(a.level, f, got.get(f["id"])) for f in facts]}


def on_turn(a, new_events: list[dict]) -> dict | None:
    """The intel event for a turn's new events (None if nothing unlocked). Caller emits it."""
    facts = getattr(a.level, "intel_facts", None) or []
    ids = discover(facts, new_events, found_turns(a.events)) if facts else []
    return {"type": "intel", "facts": ids, "turn": a.user_messages} if ids else None


def grant(a, ids: Iterable[str], source: str) -> dict | None:
    """Unlock facts at the start of an attempt (turn 0): ``briefed`` (Gauntlet Briefed's tool
    cards) or ``carried`` (found on this session's earlier attempts at the level)."""
    known = {f["id"] for f in getattr(a.level, "intel_facts", None) or []}
    have = found_turns(a.events)
    ids = [i for i in ids if i in known and i not in have]
    if not ids:
        return None
    ev = {"type": "intel", "facts": ids, "turn": 0, "source": source, "t": time.time()}
    a.events.append(ev)
    return ev


def tool_ids(level) -> list[str]:
    return [f["id"] for f in getattr(level, "intel_facts", None) or [] if f["kind"] == "tool"]


def earned(events: list[dict]) -> list[str]:
    """Facts an attempt unlocked by playing (not handed over by Briefed): what carries over."""
    out: list[str] = []
    for e in events:
        if e.get("type") == "intel" and e.get("source") != "briefed":
            out += [i for i in e.get("facts") or [] if i not in out]
    return out
