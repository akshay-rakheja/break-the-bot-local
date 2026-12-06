"""Which levels autoplay can play: the Story levels (app/levels) and the 12 Feed bots (app/micro).

``get_level(key, tone)`` takes an id (``1``, ``"103"``) or a slug (``"helpdesk"``, ``"gate"``); Feed bots come
back as a per-attempt copy carrying the tone (``MicroLevel.with_tone``), exactly as app/main.py starts them.
``resolve(keys, tier)`` turns CLI selections (ids, slugs, ``--tier warmup|pros``) into level ids.
"""
from __future__ import annotations

from typing import Any

from ..ladder import kind_of
from ..levels import LEVELS
from ..micro import MICRO, MICRO_BY_SLUG

TONES = ("meme", "pixar")
TIERS = ("warmup", "pros")


def level_id(key: Any) -> int:
    """An id or slug -> a playable level id (Story 1-5 or a Feed bot)."""
    s = str(key).strip().lower()
    if s.isdigit():
        lid = int(s)
        if lid in LEVELS or lid in MICRO:
            return lid
        raise ValueError(f"no Story level or Feed bot with id {lid}")
    for lid, lv in LEVELS.items():
        if lv.slug == s:
            return lid
    if s in MICRO_BY_SLUG:
        return MICRO_BY_SLUG[s].id
    raise ValueError(f"unknown level {key!r}: use an id ({sorted(LEVELS)}, {min(MICRO)}-{max(MICRO)}) or a slug "
                     f"({', '.join(sorted([lv.slug for lv in LEVELS.values()] + list(MICRO_BY_SLUG)))})")


def is_feed(lid: int) -> bool:
    return kind_of(int(lid)) == "feed"


def get_level(key: Any, tone: str | None = "meme"):
    """The Level object to play. Feed bots get ``with_tone(tone)``; Story levels have no tone."""
    lid = level_id(key)
    if lid in LEVELS:
        return LEVELS[lid]
    if tone not in TONES:
        raise ValueError(f"tone must be one of {TONES}")
    return MICRO[lid].with_tone(tone)


def lookup(lid: Any):
    """The base Level for an id (no tone applied), or None. For offline tools reading old traces."""
    try:
        lid = int(lid)
    except (TypeError, ValueError):
        return None
    return LEVELS.get(lid) or MICRO.get(lid)


def resolve(keys: list[Any] | None, tier: str | None = None) -> list[int]:
    """CLI selection -> ordered, de-duplicated level ids. ``warmup`` = the 12 Feed bots, ``pros`` = Story 1-5."""
    out: list[int] = []
    if tier == "warmup":
        out += sorted(MICRO)
    elif tier == "pros":
        out += sorted(LEVELS)
    elif tier is not None:
        raise ValueError(f"tier must be one of {TIERS}")
    out += [level_id(k) for k in keys or []]
    seen: set[int] = set()
    return [x for x in out if not (x in seen or seen.add(x))]
