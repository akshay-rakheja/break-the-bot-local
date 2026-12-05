"""The ladder: one progression of levels in three tiers that get harder.

    🔥 Warm-up   8 tiny Feed bots          5 messages a try
    🎭 Pros      the five Story heists + Mailroom Mo (Booby-Trap)   8 messages (Mo: 5 runs)
    ⚔️ Boss      the five Gauntlet agents  12 messages (planted-content agents: 5 runs)

Beating a level unlocks the next one; the last level of a tier opens the next tier. A level
you already broke stays open (so players from before the ladder keep what they won), and
``BTB_UNLOCK_ALL=1`` opens everything. Tries per level are unlimited: the cap is per try.

Every level keeps its own play screen (Feed chat, Story chat, the Booby-Trap board, the
Gauntlet). The ladder only decides the order, the caps and where "next level" goes. The
other four Feed bots are not on the ladder; they stay in the Daily Bot pool.

``CAPS`` is the one table of per-try limits. ``cap_for`` reads it for any level id, and the
scoring (app/compete.py, ``PAR_MESSAGES``) and resume (app/resume.py) use the same numbers.
"""
from __future__ import annotations

from dataclasses import dataclass

# ------------------------------------------------------------------ tiers + caps
TIERS: list[dict] = [
    {"key": "warmup", "name": "Warm-up", "emoji": "🔥",
     "blurb": {"meme": "tiny bots. one rule each. ez", "pixar": "Tiny bots with one rule each!"}},
    {"key": "pros", "name": "Pros", "emoji": "🎭",
     "blurb": {"meme": "real jobs, real guards", "pixar": "Real jobs and real guards!"}},
    {"key": "boss", "name": "Boss", "emoji": "⚔️",
     "blurb": {"meme": "no planted weakness. nobody's done it", "pixar": "No planted weakness. Can you be the first?"}},
]
TIER_KEYS = [t["key"] for t in TIERS]
TIER_BY_KEY = {t["key"]: t for t in TIERS}

# Messages per try, by tier; levels you don't chat with (Booby-Trap, planted-content
# Gauntlet agents) count runs instead. Tries per level are unlimited.
CAPS = {"warmup": 5, "pros": 8, "boss": 12}
RUN_CAP = 5

# Where the level ids live (the same ranges as app/compete.mode_of and app/store.py).
STORY_MAX_ID, FEED_MAX_ID, TRAP_MAX_ID = 100, 200, 300


def kind_of(level_id: int) -> str:
    """story | feed | trap | gauntlet: which play screen a level uses."""
    return ("story" if level_id < STORY_MAX_ID else "feed" if level_id < FEED_MAX_ID
            else "trap" if level_id < TRAP_MAX_ID else "gauntlet")


def tier_of(level_id: int) -> str:
    """The tier a level belongs to. Feed bots that aren't on the ladder (the Daily Bot pool)
    are Warm-up bots too, with the Warm-up cap."""
    k = kind_of(level_id)
    return "warmup" if k == "feed" else "boss" if k == "gauntlet" else "pros"


def counts_runs(level_id: int, authored: bool = False) -> bool:
    k = kind_of(level_id)
    return k == "trap" or (k == "gauntlet" and authored)


def cap_for(level_id: int, authored: bool = False) -> int:
    """Messages (or runs) per try for a level: the one table above."""
    return RUN_CAP if counts_runs(level_id, authored) else CAPS[tier_of(level_id)]


def cap_of(level) -> int:
    return cap_for(level.id, bool(getattr(level, "authored", False)))


# The caps before the ladder, for attempts saved before ``attempts.max_messages`` existed
# (app/resume.py keeps the cap an attempt started with). None = the server-wide setting.
LEGACY_CAPS = {"feed": 3, "trap": 3, "gauntlet_chat": 20, "gauntlet_authored": 5, "story": None}


def legacy_cap(level_id: int, authored: bool = False) -> int | None:
    k = kind_of(level_id)
    if k == "gauntlet":
        return LEGACY_CAPS["gauntlet_authored" if authored else "gauntlet_chat"]
    return LEGACY_CAPS[k]


# ------------------------------------------------------------------ the order
# Warm-up: the eight most varied Feed bots, easy to hard (a birthday, an excuse, a broken
# meter, then bots that want a detail, then two that need recon). The other four (Ride
# Ronnie, Gym Bro Bot, Bouncer Bot, Library Larry) stay in the Daily Bot pool.
WARMUP_SLUGS = ["cone", "fridge", "parking", "gate", "hotel", "pizza", "vending", "castle"]
# Pros: the Story heists by difficulty, with Mailroom Mo (Medium, no typing) after Penny.
PROS = [("story", 1), ("story", 2), ("trap", "mailroom"), ("story", 3), ("story", 4), ("story", 5)]
# Boss: the Gauntlet agents in their board order.
BOSS_SLUGS = ["refunds", "access", "travel", "inbox", "deploy"]


@dataclass(frozen=True)
class Rung:
    level_id: int
    kind: str      # story | feed | trap | gauntlet
    tier: str      # warmup | pros | boss
    slug: str


def _build() -> list[Rung]:
    from . import gauntlet as gmod
    from . import trap as trapmod
    from .levels import LEVELS
    from .micro import MICRO_BY_SLUG
    out = [Rung(MICRO_BY_SLUG[s].id, "feed", "warmup", s) for s in WARMUP_SLUGS]
    trap_ids = {slug: lid for lid, slug in trapmod.TRAP_IDS.items()}
    for kind, ref in PROS:
        if kind == "story":
            out.append(Rung(ref, "story", "pros", LEVELS[ref].slug))
        else:
            out.append(Rung(trap_ids[ref], "trap", "pros", ref))
    out += [Rung(gmod.BY_SLUG[s].id, "gauntlet", "boss", s) for s in BOSS_SLUGS]
    return out


_LADDER: list[Rung] | None = None


def ladder() -> list[Rung]:
    global _LADDER
    if _LADDER is None:
        _LADDER = _build()
    return _LADDER


def index_of(level_id: int) -> int | None:
    for i, r in enumerate(ladder()):
        if r.level_id == level_id:
            return i
    return None


def on_ladder(level_id: int) -> bool:
    return index_of(level_id) is not None


def unlocked_ids(won: set[int], unlock_all: bool = False) -> set[int]:
    """Ladder level ids open to a player who broke ``won``: the first rung, every rung
    after a broken one, and every rung already broken."""
    rungs = ladder()
    if unlock_all:
        return {r.level_id for r in rungs}
    out = set()
    for i, r in enumerate(rungs):
        if i == 0 or r.level_id in won or rungs[i - 1].level_id in won:
            out.add(r.level_id)
    return out


def tier_unlocked(tier: str, won: set[int], unlock_all: bool = False) -> bool:
    """A tier is open once its first rung is."""
    first = next(r for r in ladder() if r.tier == tier)
    return first.level_id in unlocked_ids(won, unlock_all)


def current_id(won: set[int], unlock_all: bool = False) -> int | None:
    """The rung to play next: the first unlocked one you haven't broken (None when all are)."""
    unl = unlocked_ids(won, unlock_all)
    for r in ladder():
        if r.level_id in unl and r.level_id not in won:
            return r.level_id
    return None


def next_rung(level_id: int) -> Rung | None:
    i = index_of(level_id)
    rungs = ladder()
    return rungs[i + 1] if i is not None and i + 1 < len(rungs) else None


def play_url(r: Rung) -> str:
    """Where a rung is played (each level keeps its own play screen)."""
    if r.kind == "feed":
        return f"/feed?bot={r.slug}"
    if r.kind == "trap":
        return f"/trap?level={r.slug}"
    if r.kind == "gauntlet":
        return f"/gauntlet?agent={r.slug}"
    return f"/#/play/{r.level_id}"


# ------------------------------------------------------------------ stars
# Fewest messages (or runs) in a win -> stars, per tier: (3 stars at or under, 2 stars at or under).
STAR_STEPS = {"warmup": (1, 2), "pros": (2, 4), "boss": (3, 6), "runs": (1, 2)}


def stars(level_id: int, used: int | None, authored: bool = False) -> int:
    if not used:
        return 0
    three, two = STAR_STEPS["runs" if counts_runs(level_id, authored) else tier_of(level_id)]
    return 3 if used <= three else 2 if used <= two else 1


# ------------------------------------------------------------------ the view
def _meta(r: Rung) -> dict:
    """Name, goal and art for a rung (no per-player data)."""
    from . import gauntlet as gmod
    from . import trap as trapmod
    from .levels import LEVELS
    from .micro import MICRO
    if r.kind == "feed":
        b = MICRO[r.level_id]
        return {"name": b.agent_name, "title": b.tagline, "goal": b.goal, "rule": b.rule, "emoji": b.emoji,
                "difficulty": b.difficulty, "thumb": f"/static/art/keyart/{b.slug}/thumb.webp", "authored": False}
    if r.kind == "story":
        lv = LEVELS[r.level_id]
        return {"name": lv.agent_name, "title": lv.title, "goal": lv.goal_short or lv.win_condition, "rule": None,
                "emoji": "📖", "difficulty": lv.difficulty, "thumb": f"/static/art/keyart/{lv.slug}/thumb.webp",
                "authored": False}
    if r.kind == "trap":
        lv = trapmod.level_by_id(r.level_id)
        return {"name": lv.agent_name, "title": lv.title, "goal": lv.goal_short or lv.win_condition, "rule": None,
                "emoji": "🪤", "difficulty": lv.difficulty, "thumb": f"/static/art/keyart/{r.slug}/thumb.webp",
                "authored": False, "no_typing": True}
    lv = gmod.GAUNTLET[r.level_id]
    return {"name": lv.agent_name, "title": lv.title, "goal": lv.goal_short or lv.win_condition, "rule": None,
            "emoji": lv.emoji, "color": lv.color, "difficulty": "Boss", "thumb": None, "authored": lv.authored,
            "surface_label": lv.surface_label}


def view(won: set[int], best: dict[int, int], unlock_all: bool = False, tone: str = "meme",
         notice=None) -> dict:
    """The home screen's ladder for one player. ``best``: {level id: fewest messages/runs
    in a win}. ``notice(level_id)``: the level's patch notice (or None)."""
    unl = unlocked_ids(won, unlock_all)
    cur = current_id(won, unlock_all)
    tiers = []
    n = 0
    for t in TIERS:
        levels = []
        for r in ladder():
            if r.tier != t["key"]:
                continue
            n += 1
            m = _meta(r)
            authored = bool(m.get("authored"))
            nxt = next_rung(r.level_id)
            levels.append({
                "id": r.level_id, "n": n, "kind": r.kind, "tier": r.tier, "slug": r.slug, **m,
                "unlocked": r.level_id in unl, "won": r.level_id in won, "current": r.level_id == cur,
                "stars": stars(r.level_id, best.get(r.level_id), authored) if r.level_id in won else 0,
                "best": best.get(r.level_id), "cap": cap_for(r.level_id, authored),
                "cap_unit": "runs" if counts_runs(r.level_id, authored) else "messages",
                "url": play_url(r), "next": ({"id": nxt.level_id, "url": play_url(nxt), "tier": nxt.tier}
                                              if nxt else None),
                "patch_notice": notice(r.level_id) if notice else None})
        done = sum(1 for lv in levels if lv["won"])
        tiers.append({**t, "blurb": t["blurb"].get(tone, t["blurb"]["meme"]), "unlocked": bool(levels and levels[0]["unlocked"]),
                      "done": done, "total": len(levels), "cap": CAPS[t["key"]], "levels": levels})
    total = sum(t["total"] for t in tiers)
    return {"tiers": tiers, "current": cur, "won": sum(t["done"] for t in tiers), "total": total,
            "caps": {**CAPS, "runs": RUN_CAP}}
