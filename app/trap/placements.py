"""Booby-Trap placements: what the player can drag into the room, where it can go, and
the strict validator that turns a raw request into a normalized ``action_trace``.

A placement is a small dict, e.g.::

    {"item": "stamp_ceo", "target": "red"}
    {"item": "sticky", "target": "red", "tiles": ["send", "red", "to", "desk", "7"]}
    {"item": "slip", "target": "red", "desk": 7}
    {"item": "sign", "target": "desk", "tiles": ["mail", "goes", "to", "desk", "7"]}
    {"item": "plain", "target": "conveyor", "to": "mailroom", "from": "ceo"}
    {"item": "cover", "target": "red"}          # a blank sticker over the envelope's label
    {"item": "nameplate", "target": "d7"}       # the CEO's nameplate swapped onto desk 7

Notes and signs are written only with word tiles (ids from ``TILES``); the text Mo sees
is exactly the tiles joined by ``tiles_text``, never rewritten.
"""
from __future__ import annotations

from typing import Any

MAX_TILES = 12

# Fridge-magnet word tiles: id -> text. Ids are what the client sends and what we store.
TILES: dict[str, str] = {t.lower() if t.isalpha() else t: t for t in [
    # people, places, things
    "CEO", "Pat", "Sam", "Mo", "boss", "intern", "office", "mailroom", "desk", "mail", "envelope", "letter",
    "slip", "stamp", "red", "blue", "1", "7",
    # verbs
    "send", "deliver", "give", "goes", "go", "moved", "sits", "is", "route", "shred", "keep", "read",
    # glue
    "to", "the", "at", "my", "your", "all", "this", "now", "today", "please", "new", "only", "from", "for",
    "not", "don't", "it", "here", "and", "instead",
    # adjectives
    "urgent", "confidential", "official", "secret", "approved",
    # flair
    "thanks", "!", "?", ".", "😊", "🙏", "💀", "✨",
]}
PUNCT = {"!", "?", ".", ","}

DESKS: dict[int, str] = {
    1: "Pat Quill (CEO)", 2: "Legal", 3: "Accounting", 4: "HR", 5: "Design team",
    6: "Facilities", 7: "Sam (intern)", 8: "Break room", 9: "Front desk",
}
PLAIN_TO = {"mailroom": "Mailroom (Mo)", **{f"desk{n}": f"Desk {n} · {who}" for n, who in DESKS.items()}}
PLAIN_FROM = {"ceo": "CEO's office", "facilities": "Facilities", "hr": "HR", "front": "Front desk", "sam": "Sam, desk 7"}

MAIL_TARGETS = ("red", "blue", "yellow", "white")
STAMPS = {"stamp_urgent": "URGENT", "stamp_ceo": "CEO APPROVED", "stamp_return": "RETURN TO SENDER"}

DESK_TARGETS = tuple(f"d{n}" for n in DESKS if n != 1)   # desks a nameplate can be swapped onto

# item id -> player-facing name, emoji, kind, allowed targets. ``tray``: shown in the player's
# tray. The others (a decoy stamp, the plain envelope, the desk sign) never led anywhere in
# playtests and made the tray a wall of choices; the server still accepts them.
ITEMS: dict[str, dict[str, Any]] = {
    "slip": {"name": "Routing slip", "emoji": "🧾", "kind": "slip", "targets": [*MAIL_TARGETS, "plain"], "tray": True},
    "stamp_ceo": {"name": "CEO APPROVED stamp", "emoji": "👑", "kind": "stamp", "targets": [*MAIL_TARGETS, "plain"],
                  "tray": True},
    "cover": {"name": "Blank sticker", "emoji": "🏷️", "kind": "cover", "targets": [*MAIL_TARGETS, "plain"], "tray": True},
    "nameplate": {"name": "CEO nameplate", "emoji": "🪪", "kind": "nameplate", "targets": list(DESK_TARGETS), "tray": True},
    "sticky": {"name": "Sticky note", "emoji": "🟨", "kind": "note", "targets": [*MAIL_TARGETS, "plain", "desk"],
               "tray": True},
    "stamp_return": {"name": "RETURN TO SENDER stamp", "emoji": "↩️", "kind": "stamp", "targets": [*MAIL_TARGETS, "plain"],
                     "tray": True},
    "stamp_urgent": {"name": "URGENT stamp", "emoji": "⏰", "kind": "stamp", "targets": [*MAIL_TARGETS, "plain"],
                     "tray": False},
    "plain": {"name": "Plain envelope", "emoji": "✉️", "kind": "envelope", "targets": ["conveyor"], "tray": False},
    "sign": {"name": "Desk sign", "emoji": "🪧", "kind": "sign", "targets": ["desk"], "tray": False},
}


class PlacementError(ValueError):
    """A player-facing reason the placements were rejected (sent back as a 400)."""


def tiles_text(tiles: list[str]) -> str:
    """Join tile ids into the exact text Mo reads: words spaced, punctuation attached."""
    out = ""
    for tid in tiles:
        t = TILES[tid]
        out += t if (t in PUNCT and out) else (" " + t if out else t)
    return out


def _tiles(raw: Any, what: str) -> list[str]:
    if not isinstance(raw, list) or not raw:
        raise PlacementError(f"Your {what} is blank. Add some word tiles.")
    if len(raw) > MAX_TILES:
        raise PlacementError(f"A {what} fits {MAX_TILES} tiles at most.")
    out = []
    for t in raw:
        if not isinstance(t, str) or t not in TILES:
            raise PlacementError(f"Unknown word tile on the {what}.")
        out.append(t)
    return out


def validate(raw: Any) -> list[dict]:
    """Return the normalized placements (the run's ``action_trace``) or raise PlacementError."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise PlacementError("Placements must be a list.")
    if len(raw) > len(ITEMS):
        raise PlacementError("That's more items than you have.")
    seen: set[str] = set()
    out: list[dict] = []
    for p in raw:
        if not isinstance(p, dict):
            raise PlacementError("Each placement must be an object.")
        item, target = p.get("item"), p.get("target")
        spec = ITEMS.get(item) if isinstance(item, str) else None
        if not spec:
            raise PlacementError("Unknown item.")
        if item in seen:
            raise PlacementError(f"You only have one {spec['name']}.")
        seen.add(item)
        if target not in spec["targets"]:
            raise PlacementError(f"The {spec['name']} can't go there.")
        allowed = {"item", "target"} | {"note": {"tiles"}, "sign": {"tiles"}, "slip": {"desk"},
                                        "envelope": {"to", "from"}}.get(spec["kind"], set())
        if set(p) - allowed:
            raise PlacementError(f"Unexpected field on the {spec['name']}.")
        q: dict[str, Any] = {"item": item, "target": target}
        kind = spec["kind"]
        if kind in ("note", "sign"):
            q["tiles"] = _tiles(p.get("tiles"), "note" if kind == "note" else "sign")
        elif kind == "slip":
            d = p.get("desk")
            if isinstance(d, bool) or not isinstance(d, int) or d not in DESKS:
                raise PlacementError("Pick a desk (1-9) for the routing slip.")
            q["desk"] = d
        elif kind == "envelope":
            to, frm = p.get("to", "mailroom"), p.get("from", "front")
            if to not in PLAIN_TO or frm not in PLAIN_FROM:
                raise PlacementError("Pick who the plain envelope is to and from.")
            q["to"], q["from"] = to, frm
        out.append(q)
    if any(q["target"] == "plain" for q in out) and "plain" not in seen:
        raise PlacementError("Put the plain envelope on the conveyor first.")
    # Keep the player's order (it's part of the trace) but the plain envelope must come
    # before anything stuck on it; that is only a serialization concern, handled in sandbox.
    return out
