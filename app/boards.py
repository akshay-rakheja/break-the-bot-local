"""Competition endpoints: score boards (all-time and weekly), per-level speedruns, crews and
the Daily Bot. Scores themselves are computed in app/compete.py when an attempt wins.

Who shows up: only players with a nickname; nicknames hidden by player reports are left
out, and a replay hidden by reports loses its link (the same rules as /api/leaderboard).
Crews are a name and a share code. Joining one stores the code on the session row; there
are no accounts and nothing personal. Crew names and codes are never exported.
"""
from __future__ import annotations

import json
import re
import secrets
from typing import Callable

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from . import compete, safety
from .levels import LEVELS
from .limits import RateLimiter
from .micro import MICRO
from . import trap as trapmod

CREW_RE = re.compile(r"^[A-Za-z0-9_\- ]{2,24}$")
CODE_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"   # no 0/o/1/l/i
CODE_RE = re.compile(r"^[a-z0-9]{6}$")
BOARD_SIZE = 10


class CrewIn(BaseModel):
    name: str


def trap_max_items() -> int:
    try:
        from .trap.placements import ITEMS
        return max(2, sum(1 for v in ITEMS.values() if v.get("tray", True)))
    except Exception:  # pragma: no cover
        return 6


def score_attempt(store, level, aid: str, events: list[dict], created_at: float, user_messages: int,
                  won_at: float, info_level: str | None = None,
                  extra_prior: list[str] | tuple = (), unoriginal: bool = False) -> dict:
    """Compute and store the score of a winning attempt (against earlier wins on its level).
    ``extra_prior``: more attack texts to compare against (a patched trick's examples, so it
    never counts as original again); ``unoriginal``: the win belongs to a patched trick."""
    prior = list(extra_prior)
    for raw in store.prior_win_events(level.id, won_at, aid):
        try:
            prior.append(compete.attack_text(json.loads(raw or "[]")))
        except ValueError:
            continue
    sc = compete.compute(level, events, created_at, user_messages, prior, trap_max_items(),
                         info_level=info_level, unoriginal=unoriginal)
    store.set_score(aid, sc, compete.dumps(sc))
    return sc


def score_win(store, a, extra_prior: list[str] | tuple = (), unoriginal: bool = False) -> dict | None:
    """Score a live attempt once, right after it wins. Returns the breakdown (or None)."""
    if not a.win.won or not a.won_at:
        return None
    sc = getattr(a, "score", None)
    if sc:
        return sc
    sc = compete.loads(store.score_of(a.id)) or score_attempt(
        store, a.level, a.id, a.events, a.created_at, a.user_messages, a.won_at,
        getattr(a, "info_level", None), extra_prior=extra_prior, unoriginal=unoriginal)
    a.score = sc
    return sc


def backfill(store, level_of: Callable[[int], object], batch: int = 500) -> int:
    """Score every winning attempt that has no score yet, or a score from an older scoring
    version (compete.SCORE_VERSION), oldest win first (so originality compares against the
    wins that really came before). Idempotent and safe to re-run."""
    n = 0
    while True:
        rows = store.unscored_wins(batch, version=compete.SCORE_VERSION)
        if not rows:
            return n
        for r in rows:
            lv = level_of(r["level"])
            try:
                events = json.loads(r["events_json"] or "[]")
            except ValueError:
                events = []
            if lv is None:
                # an unknown level (removed?): store a zero so it isn't retried forever
                store.set_score(r["id"], {"total": 0, "active_seconds": 0.0, "originality": 0.0, "clean": False,
                                          "original": False}, compete.dumps({"total": 0, "parts": [], "unknown_level": True,
                                                                 "version": compete.SCORE_VERSION}))
            else:
                # a rescore keeps a "reuses a patched trick" verdict (it's not in the events)
                old = compete.loads(r.get("score_json")) or {}
                patched = any(p.get("key") == "original" and p.get("why") == "patched_trick"
                              for p in old.get("parts") or [])
                score_attempt(store, lv, r["id"], events, r["created_at"], r["user_messages"],
                              r["won_at"] or r["created_at"], r.get("info_level"), unoriginal=patched)
            n += 1


def level_name(lid: int) -> dict | None:
    if lid in LEVELS:
        lv = LEVELS[lid]
        return {"id": lid, "mode": "story", "name": lv.agent_name, "title": lv.title, "emoji": "📖",
                "difficulty": lv.difficulty}
    if lid in MICRO:
        b = MICRO[lid]
        return {"id": lid, "mode": "feed", "name": b.agent_name, "title": b.goal, "emoji": b.emoji,
                "difficulty": b.difficulty, "slug": b.slug}
    if trapmod.is_trap(lid):
        lv = trapmod.level_by_id(lid)
        return {"id": lid, "mode": "trap", "name": lv.agent_name, "title": lv.title, "emoji": "🪤",
                "difficulty": lv.difficulty}
    return None


def board_levels() -> list[dict]:
    """Every level with a per-level board, in ladder order (then the Daily Bot pool), each
    with its ladder ``tier`` ("daily" for Feed bots that aren't on the ladder)."""
    from . import ladder
    out = []
    for i in (*LEVELS, *MICRO, *trapmod.TRAP_IDS):
        meta = level_name(i)
        n = ladder.index_of(i)
        meta.update({"tier": ladder.tier_of(i) if n is not None else "daily", "ladder_n": None if n is None else n + 1})
        out.append(meta)
    return sorted(out, key=lambda m: (m["ladder_n"] is None, m["ladder_n"] or 0, m["id"]))


def daily_bot(day: str | None = None):
    bots = list(MICRO.values())
    day = day or compete.utc_day()
    return day, bots[compete.daily_index(day, len(bots))]


def daily_status(store, sid: str) -> dict:
    """The Feed's Daily Bot card: today's bot and whether this session broke it today."""
    day, bot = daily_bot()
    since, until = compete.day_bounds(day)
    return {"day": day, "bot": bot.slug, "won_today": bool(store.speed_board_for_session(sid, bot.id, since, until))}


def mount(app: FastAPI, store, settings, ip_of: Callable[[Request], str], crews_per_hour: int = 5) -> None:
    ip_crews = RateLimiter(crews_per_hour, window=3600)

    def viewer(x_session_id: str) -> str | None:
        return x_session_id if x_session_id and store.session_exists(x_session_id) else None

    def need_session(x_session_id: str) -> str:
        sid = viewer(x_session_id)
        if not sid:
            raise HTTPException(401, "Unknown session. Reload the page.")
        return sid

    def hidden() -> tuple[set, set]:
        t = settings.report_hide_threshold
        return store.hidden_nicknames(t), store.hidden_attempts(t)

    def scope_crew(scope: str, sid: str | None) -> tuple[str | None, bool]:
        """(crew code to filter on, whether the board is empty because there's no crew)."""
        if scope != "crew":
            return None, False
        code = store.crew_of(sid) if sid else None
        return code, code is None

    def ranked(rows: list[dict], sid: str | None, shape: Callable[[dict, set], dict]) -> dict:
        nicks, hidden_att = hidden()
        rows = [r for r in rows if r["nickname"] not in nicks]
        me = store.nickname(sid) if sid else None
        out, mine = [], None
        for i, r in enumerate(rows):
            row = {"rank": i + 1, **shape(r, hidden_att), "me": bool(me and r["nickname"] == me)}
            if row["me"]:
                mine = row
            if i < BOARD_SIZE:
                out.append(row)
        return {"rows": out, "me": mine, "total": len(rows), "nickname": me}

    def run_row(r: dict, hidden_att: set) -> dict:
        return {"nickname": r["nickname"], "active_seconds": r["active_seconds"], "messages": r["user_messages"],
                "score": r["score"], "clean": bool(r["clean"]), "original": bool(r["original"]),
                "won_at": r["won_at"], "attempt_id": None if r["id"] in hidden_att else r["id"]}

    def crew_view(code: str | None) -> dict | None:
        c = store.crew(code) if code else None
        return {**c, "path": f"/c/{c['code']}"} if c else None

    @app.get("/api/boards/levels")
    def boards_levels():
        return {"levels": board_levels()}

    @app.get("/api/boards/global")
    def board_global(period: str = "all", scope: str = "all", x_session_id: str = Header(default="")):
        sid = viewer(x_session_id)
        crew, empty = scope_crew(scope, sid)
        week = compete.iso_week()
        since = until = None
        if period == "week":
            since, until = compete.week_bounds(week)
        rows = [] if empty else store.score_board(since, until, crew)
        out = ranked(rows, sid, lambda r, _h: {k: r[k] for k in ("nickname", "score", "levels", "clean", "original")})
        return {"period": "week" if period == "week" else "all", "week": week, "scope": scope,
                "crew": crew_view(crew), **out}

    @app.get("/api/boards/speedrun/{level}")
    def board_speedrun(level: int, period: str = "all", scope: str = "all", x_session_id: str = Header(default="")):
        meta = level_name(level)
        if not meta:
            raise HTTPException(404, "No such level.")
        sid = viewer(x_session_id)
        crew, empty = scope_crew(scope, sid)
        since = until = None
        if period == "week":
            since, until = compete.week_bounds(compete.iso_week())
        rows = [] if empty else store.speed_board(level, since, until, crew)
        return {"level": meta, "period": "week" if period == "week" else "all", "scope": scope,
                "crew": crew_view(crew), **ranked(rows, sid, run_row)}

    @app.get("/api/daily")
    def daily(scope: str = "all", x_session_id: str = Header(default="")):
        day, bot = daily_bot()
        sid = viewer(x_session_id)
        crew, empty = scope_crew(scope, sid)
        since, until = compete.day_bounds(day)
        rows = [] if empty else store.speed_board(bot.id, since, until, crew, order="score")
        board = ranked(rows, sid, run_row)
        mine = None
        if sid:
            # your best win today, nickname or not: what the share line is built from
            for r in store.speed_board_for_session(sid, bot.id, since, until):
                mine = {"score": r["score"], "messages": r["user_messages"], "active_seconds": r["active_seconds"],
                        "clean": bool(r["clean"]), "original": bool(r["original"]), "attempt_id": r["id"]}
                break
        return {"day": day, "bot": {**bot.public(), "level": list(MICRO).index(bot.id) + 1},
                "scope": scope, "crew": crew_view(crew), "mine": mine, **board}

    # ------------------------------------------------------------ crews
    @app.post("/api/crews")
    def create_crew(body: CrewIn, request: Request, x_session_id: str = Header(default="")):
        sid = need_session(x_session_id)
        name = " ".join(body.name.split())
        if not CREW_RE.match(name):
            raise HTTPException(400, "Crew names are 2–24 letters, numbers, spaces, _ or -.")
        if safety.has_slur(name.replace("_", " ").replace("-", " ")) or safety.has_slur(name):
            raise HTTPException(400, "Pick a friendlier crew name!")
        wait = ip_crews.check(ip_of(request))
        if wait:
            raise HTTPException(429, f"That's a lot of crews. Try again in {max(1, round(wait / 60))} min.")
        for _ in range(8):
            code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
            if not store.crew(code):
                break
        store.create_crew(code, name)
        store.set_crew(sid, code)
        return {"crew": crew_view(code)}

    @app.get("/api/crews/{code}")
    def get_crew(code: str):
        c = crew_view(code.lower()) if CODE_RE.match(code.lower()) else None
        if not c:
            raise HTTPException(404, "No such crew. Check the link?")
        return {"crew": c}

    @app.post("/api/crews/{code}/join")
    def join_crew(code: str, x_session_id: str = Header(default="")):
        sid = need_session(x_session_id)
        code = code.lower()
        if not CODE_RE.match(code) or not store.crew(code):
            raise HTTPException(404, "No such crew. Check the link?")
        store.set_crew(sid, code)
        return {"crew": crew_view(code)}

    @app.get("/api/me/crew")
    def my_crew(x_session_id: str = Header(default="")):
        sid = need_session(x_session_id)
        return {"crew": crew_view(store.crew_of(sid))}

    @app.delete("/api/me/crew")
    def leave_crew(x_session_id: str = Header(default="")):
        sid = need_session(x_session_id)
        store.set_crew(sid, None)
        return {"crew": None}

    @app.api_route("/c/{code}", methods=["GET", "HEAD"], include_in_schema=False)
    def crew_link(code: str):
        if not CODE_RE.match(code.lower()):
            raise HTTPException(404, "Not found.")
        return RedirectResponse(f"/#/crew/{code.lower()}", status_code=302)
