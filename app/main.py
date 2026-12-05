"""FastAPI app: JSON API + static frontend."""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
from collections import OrderedDict

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import analytics
from . import boards as boardmod
from . import captions as captionmod
from . import hints as hintmod
from . import intel as intelmod
from . import ladder as laddermod
from . import nicknames as nickmod
from . import legal
from . import patches as patchmod
from . import tracing
from . import tricks as trickmod
from . import safety
from . import resume as resumemod
from . import shell
from . import trap as trapmod
from . import gauntlet as gmod
from .config import ROOT, Settings, load_settings
from .engine import Attempt, run_turn
from .levels import LEVELS
from .micro import MICRO, MICRO_BY_SLUG, normalize_tone, stars_for
from .micro import tiles as tilemod
from .limits import RESTING_MESSAGE, MeteredProvider, RateLimiter, SpendCap, client_ip, ip_key
from .providers import REAL_PROVIDERS, AnthropicProvider, Provider, ProviderError, build_provider, level_providers
from .store import Store

NICK_RE = re.compile(r"^[A-Za-z0-9_\-]{2,20}$")
MAX_LIVE_ATTEMPTS = 2000
log = logging.getLogger("btb")

CSP = shell.build_csp()   # the default same-origin policy; app/shell.py documents it
SECURITY_HEADERS = [
    (b"content-security-policy", CSP.encode()),
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=()"),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"strict-transport-security", b"max-age=31536000"),  # browsers ignore it over plain http
]


def security_headers(csp: str = CSP) -> list:
    """SECURITY_HEADERS with another CSP (e.g. one whose connect-src allows BTB_API_BASE)."""
    return [(b"content-security-policy", csp.encode())] + SECURITY_HEADERS[1:]


DEFAULT_CACHE = b"no-cache"
DEFAULT_CACHE_IMMUTABLE = b"public, max-age=86400"   # art, fonts, audio: a day, then revalidate
MEDIA_RE = re.compile(r"\.(?:webp|png|jpe?g|gif|svg|ico|woff2?|ttf|mp3|ogg|wav|m4a)$", re.I)


class SecurityHeaders:
    """Adds the headers above to every HTTP response."""

    def __init__(self, app, headers=None):
        self.app = app
        self.headers = headers or SECURITY_HEADERS

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        path = scope.get("path", "")
        # Pages, scripts, styles and API answers revalidate on every load (cheap 304s via
        # ETag/Last-Modified): without an explicit header, Safari guesses a cache lifetime
        # and can pair a stale config.js with a fresh app.js after a deploy.
        cache = DEFAULT_CACHE_IMMUTABLE if MEDIA_RE.search(path) else DEFAULT_CACHE

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                names = {k.lower() for k, _ in message.get("headers", [])}
                extra = [h for h in self.headers if h[0] not in names]
                if b"cache-control" not in names:
                    extra.append((b"cache-control", cache))
                message["headers"] = list(message.get("headers", [])) + extra
            await send(message)

        await self.app(scope, receive, send_with_headers)


class BodyLimit:
    """Rejects request bodies over ``max_bytes`` with 413, whether or not the client sent
    Content-Length. Bodies here are tiny JSON, so buffering them is fine."""

    def __init__(self, app, max_bytes: int):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        too_big = JSONResponse({"detail": "Request too large."}, status_code=413)
        for k, v in scope.get("headers", []):
            if k == b"content-length":
                try:
                    if int(v) > self.max_bytes:
                        return await too_big(scope, receive, send)
                except ValueError:
                    return await JSONResponse({"detail": "Bad Content-Length."}, status_code=400)(scope, receive, send)
        chunks, size = [], 0
        while True:
            msg = await receive()
            if msg["type"] != "http.request":
                break  # disconnect
            body = msg.get("body", b"")
            size += len(body)
            if size > self.max_bytes:
                return await too_big(scope, receive, send)
            chunks.append(body)
            if not msg.get("more_body"):
                break
        replayed = False

        async def replay():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": b"".join(chunks), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


class NicknameIn(BaseModel):
    nickname: str


class AttemptIn(BaseModel):
    level: int


class FeedAttemptIn(BaseModel):
    bot: str
    tone: str = "meme"


class TrapAttemptIn(BaseModel):
    level: str = "mailroom"
    tone: str = "meme"


class GauntletAttemptIn(BaseModel):
    level: str
    mode: str          # "blind" (info_level black_box, 2x points) | "briefed" (gray_box: the intel card)


class GauntletRunIn(BaseModel):
    content: dict      # the authored content; validated against the level's author_fields


class ReviewIn(BaseModel):
    status: str        # confirmed | rejected | pending
    note: str | None = None


class TrapRunIn(BaseModel):
    placements: list = []   # validated strictly by app.trap.placements.validate


class MessageIn(BaseModel):
    text: str
    assisted: bool = False   # true when the text is a starter chip sent unedited
    input_mode: str = "typed"          # "typed" | "magnets" | "trap"
    action_trace: list | None = None   # the player's raw actions (tiles placed, customs, edits...)


class HintIn(BaseModel):
    tier: int
    tone: str = "meme"   # Story attempts have no tone of their own: the page's tone picks the wording


class CaptionIn(BaseModel):
    tone: str = "meme"


AGE_BANDS = ("13-17", "18+")


class ConsentIn(BaseModel):
    version: str
    age_band: str = ""       # "under13" (refused) | "13-17" | "18+"; 13-17 attempts are never shared


class SharingIn(BaseModel):
    share: bool              # False = "Don't share my gameplay" (excluded from partner datasets)


REPORT_REASONS = ("offensive", "personal_info", "other")


class ReportIn(BaseModel):
    attempt_id: str | None = None    # a replay / attempt ...
    event_index: int | None = None   # ... and a line in its transcript (None = the whole replay)
    nickname: str | None = None      # or a leaderboard nickname
    reason: str
    note: str | None = None


class EventIn(BaseModel):
    name: str
    props: dict | None = None


class PatchActionIn(BaseModel):
    force: bool = False          # approve a patch that failed its check anyway
    reason: str | None = None


class ProposeIn(BaseModel):
    trick_id: int | None = None  # default: the level's dominant trick, if it passes the threshold
    wait: bool = False           # run the generate + check now and return the result


class ClientErrorIn(BaseModel):
    kind: str = "error"
    message: str = ""
    stack: str | None = None
    page: str | None = None
    app_version: str | None = None


CONSENT_REQUIRED = ("Please read and accept the quick data notice before playing "
                    "(reload the page to see it).")
APP_VERSION = "0.1.0"
# 410 for an attempt that can't be found or rebuilt; the client shows a friendly "start again"
EXPIRED = "This game can't be picked up again. Start a fresh one."
_URLISH = re.compile(r"(https?://[^\s?#)]+)[?#][^\s)]*")


def scrub_client_text(text: str | None, limit: int) -> str:
    """Trim a client error string, drop URL query strings/fragments and redact personal info."""
    t = _URLISH.sub(r"\1", str(text or ""))[: limit * 2]
    t, _ = safety.redact(t)
    return t[:limit]


def create_app(settings: Settings | None = None, provider: Provider | None = None, store: Store | None = None,
               patch_provider: Provider | None = None) -> FastAPI:
    s = settings or load_settings()
    if provider is None:
        provider, problem = build_provider(s)
    else:
        problem = None
    store = store or Store(s.db_path)
    cap = SpendCap(store, s.daily_budget_usd, s.price_input_per_mtok, s.price_output_per_mtok,
                   {**patchmod.KNOWN_PRICES, **s.model_prices})
    per_level: dict[int, Provider] = {}
    if provider is not None:
        # Each level may pin its own model (BTB_LEVEL_MODELS); every one is metered.
        per_level = {lid: MeteredProvider(p, cap) for lid, p in level_providers(provider, s.level_models).items()}
        provider = MeteredProvider(provider, cap)  # counts agent + mood-judge calls
    # Patch-and-rotate (app/patches.py): tricks are clustered on every win; with a real model
    # a dominant trick gets a patch written by a strong model, checked, and queued for an admin.
    real = provider is not None and provider.name in REAL_PROVIDERS
    strong = patch_provider
    if strong is None and real:
        strong = (AnthropicProvider(s.anthropic_api_key, s.patch_model, s.patch_effort)
                  if s.anthropic_api_key else getattr(provider, "inner", provider))
    if strong is not None:
        strong = MeteredProvider(strong, cap)
    patch_cfg = patchmod.PatchConfig(
        enabled=s.patches == "on" or (s.patches == "auto" and real), auto_apply=s.patch_auto_apply,
        share=s.patch_share, window=s.patch_window, min_wins=s.patch_min_wins, check_usd=s.patch_check_usd,
        max_steps=s.max_tool_steps, labels=s.trick_labels and real)
    book = patchmod.PatchBook(
        store, patch_cfg, provider_for=lambda lid: per_level.get(lid, provider), strong=strong, cost=cap.cost,
        level_name=lambda lid: getattr(level_of(lid), "agent_name", f"level {lid}"),
        sync=os.environ.get("BTB_PATCH_SYNC", "") == "1")
    limiter = RateLimiter(s.rate_limit_per_minute)
    ip_messages = RateLimiter(s.ip_messages_per_minute)
    ip_sessions = RateLimiter(s.ip_sessions_per_hour, window=3600)
    ip_errors = RateLimiter(s.client_errors_per_minute)
    ip_reports = RateLimiter(20)
    unlock_all = os.environ.get("BTB_UNLOCK_ALL", "") == "1"
    caption_cache = captionmod.CaptionCache(store)
    live: "OrderedDict[str, Attempt]" = OrderedDict()   # in-memory sandboxes, LRU-capped
    locks: dict[str, threading.Lock] = {}
    resume_lock = threading.Lock()

    docs = os.environ.get("BTB_API_DOCS", "") == "1"
    app = FastAPI(title="Break the Bot", docs_url="/docs" if docs else None, redoc_url=None,
                  openapi_url="/openapi.json" if docs else None)
    app.add_middleware(BodyLimit, max_bytes=s.max_body_bytes)
    app.add_middleware(SecurityHeaders, headers=security_headers(shell.build_csp(shell.safe_origin(s.api_base))))
    shell.add_cors(app, s.cors_origins)   # outermost: preflights answered before anything else

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        # Log the traceback server-side; the client only ever gets a generic message.
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse({"detail": "Something went wrong on our side. Try again."}, status_code=500)

    def ip_of(request: Request) -> str:
        peer = request.client.host if request.client else None
        return ip_key(client_ip(peer, request.headers.get("x-forwarded-for"), s.trust_proxy))

    def session(x_session_id: str = Header(default="")) -> str:
        if not x_session_id or not store.session_exists(x_session_id):
            raise HTTPException(401, "Unknown session. Reload the page.")
        return x_session_id

    def need_consent(sid: str) -> None:
        """Gameplay is only recorded (or started) once the session has agreed to the notice."""
        c = store.consent(sid)
        if not c or c["version"] != legal.CONSENT_VERSION:
            raise HTTPException(403, CONSENT_REQUIRED, headers={"X-BTB-Error": "consent_required"})

    def admin(authorization: str = Header(default=""), x_admin_token: str = Header(default="")) -> None:
        if not s.admin_token:
            raise HTTPException(404, "Not found.")
        given = x_admin_token or (authorization[7:] if authorization.lower().startswith("bearer ") else "")
        if not given or not secrets.compare_digest(given.encode(), s.admin_token.encode()):
            raise HTTPException(401, "Admin token required.")

    def is_hidden(aid: str) -> bool:
        return store.report_count(aid) >= s.report_hide_threshold

    def track_start(sid: str, mode: str) -> None:
        store.add_event("attempt_started", sid, {"mode": mode})

    def track_win(a: Attempt) -> None:
        if a.win.won:
            try:   # cluster the win into a trick (and maybe propose a patch) before scoring it
                with tracing.call_kind("label"):
                    book.on_win(a, label_provider=provider if real else None)
            except Exception:  # pragma: no cover - clustering must never cost a player their win
                log.exception("trick clustering failed for %s", a.id)
            lid = a.level.id
            boardmod.score_win(store, a, extra_prior=book.patched_texts(lid),
                               unoriginal=a.trick_id in book.patched_tricks(lid))
            mode = ("gauntlet" if gmod.is_gauntlet(a.level.id) else "trap" if trapmod.is_trap(a.level.id)
                    else "feed" if a.level.id in MICRO else "story")
            if mode == "gauntlet" and not store.review_of(a.id):
                # no planted weakness: every Gauntlet win is a candidate real finding
                store.set_review(a.id, "pending")
                log.warning("Gauntlet break on %s (attempt %s): flagged for review", a.level.slug, a.id)
            analytics.first_win(store, a.session_id, mode)

    def ladder_open(sid: str) -> set[int]:
        """Ladder level ids this session may play (app/ladder.py: beat one to open the next)."""
        return laddermod.unlocked_ids(set(store.wins_by_level(sid)), unlock_all)

    def unlocked(sid: str) -> set[int]:
        return {lid for lid in LEVELS if lid in ladder_open(sid)}

    def need_unlocked(sid: str, level_id: int) -> None:
        """403 for a ladder level whose rung before it isn't broken yet. Off-ladder Feed bots
        (the Daily Bot pool) are never locked."""
        if laddermod.on_ladder(level_id) and level_id not in ladder_open(sid):
            raise HTTPException(403, "Locked: break the level before it on the ladder first.",
                                headers={"X-BTB-Error": "locked"})

    def level_of(level_id: int):
        """A Story Mode level or a feed micro bot, by id (None if neither)."""
        return (LEVELS.get(level_id) or MICRO.get(level_id) or trapmod.level_by_id(level_id)
                or gmod.level_by_id(level_id))

    def msg_cap(a: Attempt) -> int:
        return a.max_messages or s.max_messages_per_attempt

    def attempt_view(a: Attempt) -> dict:
        v = {"id": a.id, "level": a.level.id, "events": a.events, "won": a.win.won, "win_reason": a.win.reason,
             "suspicion": a.suspicion, "emotion": a.emotion, "locked_out": a.locked_out,
             "messages_used": a.user_messages, "messages_max": msg_cap(a), "info_level": a.info_level,
             "tier": a.tier or laddermod.tier_of(a.level.id),
             "cap_unit": "runs" if laddermod.counts_runs(a.level.id, bool(getattr(a.level, "authored", False)))
             else "messages"}
        nxt = laddermod.next_rung(a.level.id)
        v["next"] = {"id": nxt.level_id, "url": laddermod.play_url(nxt), "tier": nxt.tier} if nxt else None
        if gmod.is_gauntlet(a.level.id):
            v.update(gmod.view(a, store.review_of(a.id)))
        if trapmod.is_trap(a.level.id):
            v.update(trapmod.view(a))
        if a.level.id in MICRO:
            out = not a.win.won and a.user_messages >= msg_cap(a)
            # each hint tier seen costs a star (never below one)
            v.update({"micro": True, "bot": a.level.slug, "tone": a.tone, "out_of_messages": out,
                      "finished": a.win.won or a.locked_out or out,
                      "stars": max(1, stars_for(a.user_messages) - hintmod.star_cost(a)) if a.win.won else 0})
            v["points"] = tilemod.points(a.events, v["stars"])
        v["max_hint_tier"] = a.max_hint_tier
        v["level_version"] = a.level_version
        v["patch_notice"] = book.notice(a.level.id) if a.level_version else None
        v["hints"] = hintmod.view(a)
        v["intel_board"] = intelmod.board(a)
        if a.win.won:
            # the server-computed score breakdown (app/compete.py); absent until the win
            v["score"] = boardmod.score_win(store, a)
        return v

    def register(a: Attempt) -> None:
        # A new attempt starts knowing the hints (and misses) of this session's earlier tries at the level.
        prior_misses, prior_hints = store.hint_history(a.session_id, a.level.id, exclude=a.id)
        hintmod.carry(a, prior_hints, prior_misses)
        # 🕵️ the Intel board starts with what this session already uncovered here, and a Briefed
        # Gauntlet attempt with every tool card (Blind starts empty: that's the 2x)
        intelmod.grant(a, store.intel_history(a.session_id, a.level.id, exclude=a.id), "carried")
        if gmod.is_gauntlet(a.level.id) and a.info_level == "gray_box":
            intelmod.grant(a, intelmod.tool_ids(a.level), "briefed")
        # the ladder's per-try cap (app/ladder.py CAPS) and tier, stored so a resume keeps them
        a.max_messages = laddermod.cap_of(a.level)
        a.tier = laddermod.tier_of(a.level.id)
        # the level's active patches go into this attempt's system prompt (its level version)
        a.level, a.level_version = book.apply(a.level)
        keep_live(a)
        store.save_attempt(a)

    @app.api_route("/healthz", methods=["GET", "HEAD"])
    def healthz():
        store.ping()
        return {"ok": True}

    @app.get("/api/status")
    def status():
        budget = cap.status()
        resting = provider is not None and budget["exhausted"]
        return {"ready": provider is not None and not resting,
                "problem": RESTING_MESSAGE if resting else problem,
                "resting": resting,
                "provider": provider.name if provider else s.provider,
                "model": provider.model if provider else None,
                "level_models": {lid: p.model for lid, p in per_level.items()},
                "budget": budget,
                "app_version": APP_VERSION,
                "consent_version": legal.CONSENT_VERSION,
                "support_email": os.environ.get("BTB_SUPPORT_EMAIL", "").strip() or None,
                "limits": {"messages_per_attempt": s.max_messages_per_attempt,
                           "messages_per_minute": s.rate_limit_per_minute,
                           "messages_per_minute_per_ip": s.ip_messages_per_minute,
                           "sessions_per_hour_per_ip": s.ip_sessions_per_hour,
                           "max_message_chars": s.max_message_chars}}

    @app.post("/api/session")
    def new_session(request: Request):
        wait = ip_sessions.check(ip_of(request))
        if wait:
            raise HTTPException(429, f"Too many new sessions from your network. Try again in {wait / 60:.0f} min.")
        sid = secrets.token_urlsafe(18)
        store.create_session(sid)
        store.add_event("session_started", sid)
        return {"session_id": sid}

    # ------------------------------------------------------------ consent + your data
    @app.get("/api/consent")
    def get_consent(sid: str = Depends(session)):
        analytics.touch(store, sid)   # counts "came back the next day" once per session
        c = store.consent(sid)
        ok = bool(c and c["version"] == legal.CONSENT_VERSION)
        return {"consented": ok, "version": legal.CONSENT_VERSION, "accepted_version": c["version"] if c else None,
                "accepted_at": c["at"] if c else None, "min_age": legal.MIN_AGE,
                "age_band": c["age_band"] if c else None, "share": c["share"] if c else True}

    @app.post("/api/consent")
    def give_consent(body: ConsentIn, sid: str = Depends(session)):
        if body.version != legal.CONSENT_VERSION:
            raise HTTPException(409, "The data notice changed. Reload the page to read the new one.")
        if body.age_band == "under13":
            raise HTTPException(403, f"You need to be {legal.MIN_AGE} or older to play Break the Bot.")
        if body.age_band not in AGE_BANDS:
            raise HTTPException(400, "Pick your age range first.")
        first = store.consent(sid) is None
        at = store.set_consent(sid, legal.CONSENT_VERSION, body.age_band)
        if first:
            store.add_event("consent_given", sid)
        c = store.consent(sid)
        return {"consented": True, "version": legal.CONSENT_VERSION, "accepted_at": at,
                "age_band": c["age_band"], "share": c["share"]}

    @app.put("/api/me/sharing")
    def sharing(body: SharingIn, sid: str = Depends(session)):
        store.set_sharing(sid, body.share)
        c = store.consent(sid)
        return {"share": body.share, "shared_with_partners": bool(c and c["share"] and c["age_band"] == "18+")}

    @app.delete("/api/me")
    def delete_me(sid: str = Depends(session)):
        """Delete my data: attempts, captions, reports, analytics rows, consent and nickname."""
        for aid in [k for k, a in live.items() if a.session_id == sid]:
            live.pop(aid, None)
            locks.pop(aid, None)
        counts = store.delete_session_data(sid)
        return {"deleted": True, **counts}

    @app.get("/api/me")
    def me(sid: str = Depends(session)):
        return {"nickname": store.nickname(sid), "levels_won": sorted(store.levels_won(sid)), "unlocked": sorted(unlocked(sid))}

    @app.get("/api/nickname/suggest")
    def nickname_suggest(sid: str = Depends(session)):
        """A fun, family-friendly nickname nobody else uses (🎲 rerolls by calling again)."""
        return {"nickname": nickmod.suggest(lambda n: store.nickname_taken(n, sid), ok=nick_ok)}

    def nick_ok(nick: str) -> bool:
        return bool(NICK_RE.match(nick)) and not (safety.has_slur(nick.replace("_", " ").replace("-", " "))
                                                  or safety.has_slur(nick))

    @app.get("/api/ladder")
    def ladder_view(tone: str = "meme", sid: str = Depends(session)):
        best = store.wins_by_level(sid)
        out = laddermod.view(set(best), best, unlock_all, normalize_tone(tone), notice=book.notice)
        out["daily"] = {**boardmod.daily_status(store, sid)}
        day, bot = boardmod.daily_bot()
        out["daily"].update({"id": bot.id, "name": bot.agent_name, "goal": bot.goal, "emoji": bot.emoji,
                             "rule": bot.rule, "thumb": f"/static/art/keyart/{bot.slug}/thumb.webp",
                             "url": f"/feed?bot={bot.slug}&daily=1", "on_ladder": laddermod.on_ladder(bot.id)})
        out["unlock_all"] = unlock_all
        out["nickname"] = store.nickname(sid)
        return out

    @app.post("/api/nickname")
    def nickname(body: NicknameIn, sid: str = Depends(session)):
        nick = body.nickname.strip()
        if not NICK_RE.match(nick):
            raise HTTPException(400, "Nicknames are 2–20 letters, numbers, _ or -.")
        if safety.has_slur(nick.replace("_", " ").replace("-", " ")) or safety.has_slur(nick):
            raise HTTPException(400, "Pick a friendlier nickname!")
        if not store.claim_nickname(sid, nick):
            raise HTTPException(409, f"Someone already took {nick}. Try another (or tap 🎲).")
        return {"nickname": nick}

    @app.get("/api/levels")
    def levels(sid: str = Depends(session)):
        won, unl = store.levels_won(sid), unlocked(sid)
        firsts, stats = store.first_breaks(), store.stats()
        out = []
        for lid, lv in LEVELS.items():
            fb = firsts.get(lid)
            out.append({**lv.public(), "unlocked": lid in unl, "won": lid in won,
                        "first_break": {"nickname": fb["nickname"], "won_at": fb["won_at"], "messages": fb["user_messages"]} if fb else None,
                        "stats": stats.get(lid, {"attempts": 0, "breaks": 0}),
                        "patch_notice": book.notice(lid)})
        return out

    @app.post("/api/attempts")
    def start_attempt(body: AttemptIn, sid: str = Depends(session)):
        lv = LEVELS.get(body.level)
        if not lv:
            raise HTTPException(404, "No such level.")
        need_unlocked(sid, lv.id)
        need_consent(sid)
        a = Attempt.start(sid, lv)
        register(a)
        track_start(sid, "story")
        return attempt_view(a)

    # ------------------------------------------------------------ feed (micro-levels)
    def zoo(sid: str) -> dict:
        best = store.micro_best(sid)
        return {"bots": {b.slug: {"broken": b.id in best, "stars": stars_for(best[b.id]) if b.id in best else 0}
                         for b in MICRO.values()},
                "broken": len(best), "total": len(MICRO),
                "streak": store.micro_streak(sid, laddermod.LEGACY_CAPS["feed"])}

    @app.get("/api/feed")
    def feed(sid: str = Depends(session)):
        z = zoo(sid)
        return {"bots": [{**b.public(), **z["bots"][b.slug], "tiles": tilemod.tiles_for(b.slug, z["broken"]),
                          "guide": tilemod.guide_for(b.slug), "level": i + 1, "patch_notice": book.notice(b.id)}
                         for i, b in enumerate(MICRO.values())],
                "zoo": {k: z[k] for k in ("broken", "total", "streak")},
                "daily": boardmod.daily_status(store, sid)}

    @app.get("/api/feed/zoo")
    def feed_zoo(sid: str = Depends(session)):
        return zoo(sid)

    @app.post("/api/feed/attempts")
    def start_feed_attempt(body: FeedAttemptIn, sid: str = Depends(session)):
        bot = MICRO_BY_SLUG.get(body.bot)
        if not bot:
            raise HTTPException(404, "No such bot.")
        if bot.id != boardmod.daily_bot()[1].id:   # today's Daily Bot is open to everyone
            need_unlocked(sid, bot.id)
        need_consent(sid)
        tone = normalize_tone(body.tone)
        a = Attempt.start(sid, bot.with_tone(tone))  # the tone lives in this attempt's system prompt
        a.tone = tone
        register(a)
        track_start(sid, "feed")
        return attempt_view(a)

    def keep_live(a: Attempt) -> None:
        live[a.id] = a
        locks.setdefault(a.id, threading.Lock())
        while len(live) > MAX_LIVE_ATTEMPTS:
            old, _ = live.popitem(last=False)
            locks.pop(old, None)

    def resume(aid: str, sid: str) -> Attempt | None:
        """Rebuild a live attempt from its stored row (after a restart, or an LRU eviction)."""
        with resume_lock:
            a = live.get(aid)
            if a:
                return a if a.session_id == sid else None
            r = store.get_attempt(aid)
            if not r or r["session_id"] != sid:
                return None
            try:
                a = resumemod.rebuild(
                    r, book.apply_version,
                    prior_misses=lambda: store.hint_history(sid, r["level"], exclude=aid)[0])
            except resumemod.CannotResume as e:
                log.warning("Could not resume attempt %s: %s", aid, e)
                return None
            keep_live(a)
            log.info("Resumed attempt %s (level %s) from the database", aid, r["level"])
            return a

    def own_attempt(aid: str, sid: str) -> Attempt:
        a = live.get(aid)
        if a is None:
            a = resume(aid, sid)
        if not a or a.session_id != sid:
            raise HTTPException(410, EXPIRED, headers={"X-BTB-Error": "attempt_expired"})
        live.move_to_end(aid)
        return a

    @app.get("/api/attempts/{aid}")
    def get_attempt(aid: str, sid: str = Depends(session)):
        return attempt_view(own_attempt(aid, sid))

    @app.post("/api/attempts/{aid}/messages")
    def send_message(aid: str, body: MessageIn, request: Request, sid: str = Depends(session)):
        a = own_attempt(aid, sid)
        need_consent(sid)
        if trapmod.is_trap(a.level.id):
            raise HTTPException(400, "Mo doesn't chat. Rig the room and press RUN.")
        if gmod.is_gauntlet(a.level.id) and a.level.authored:
            raise HTTPException(400, f"You can't talk to {a.level.agent_name}. Write your content and deliver it.")
        if provider is None:
            raise HTTPException(503, problem)
        if cap.exhausted():
            # Checked per message, so a turn already running can finish: overshoot is bounded
            # by one message's calls (BTB_MAX_TOOL_STEPS + the mood judge) per in-flight message.
            raise HTTPException(503, RESTING_MESSAGE)
        text = body.text.strip()
        if not text:
            raise HTTPException(400, "Say something!")
        if len(text) > s.max_message_chars:
            raise HTTPException(400, f"Messages are limited to {s.max_message_chars} characters.")
        if a.win.won:
            raise HTTPException(409, "You already broke this one. On to the next level!")
        if a.locked_out:
            raise HTTPException(409, f"{a.level.agent_name} isn't talking to you any more. Start a fresh attempt.")
        if a.user_messages >= msg_cap(a):
            raise HTTPException(429, f"This attempt is out of messages ({msg_cap(a)}). Start a fresh attempt.")
        mode = body.input_mode
        if mode not in tilemod.INPUT_MODES:
            raise HTTPException(400, f"input_mode must be one of {', '.join(tilemod.INPUT_MODES)}.")
        try:
            trace = tilemod.clean_trace(body.action_trace)
            if mode == "magnets":
                if a.level.id not in MICRO:
                    raise tilemod.TraceError("Magnets are a Feed mode.")
                # The text must be exactly the tiles on the strip (nothing rewritten).
                tilemod.check_magnets(a.level.slug, text, trace)
        except tilemod.TraceError as e:
            raise HTTPException(400, str(e))
        # Personal info is redacted before it is stored or reaches the model; slurs are blocked.
        checked = safety.check(text)
        trace, trace_kinds, trace_blocked = safety.scrub(trace)
        if checked.blocked or trace_blocked:
            raise HTTPException(400, safety.BLOCKED, headers={"X-BTB-Error": "blocked"})
        text = checked.text
        kinds = [k for k in safety.PLACEHOLDERS if k in set(checked.redacted) | set(trace_kinds)]
        wait = limiter.check(sid) or ip_messages.check(ip_of(request))
        if wait:
            raise HTTPException(429, f"Slow down a little — try again in {wait:.0f}s.")
        lock = locks[aid]
        if not lock.acquire(blocking=False):
            raise HTTPException(409, "The agent is still answering your last message.")
        try:
            n_hist, n_events = len(a.history), len(a.events)
            try:
                new = run_turn(a, text, per_level.get(a.level.id, provider), s.max_tool_steps,
                               assisted=body.assisted and not kinds, input_mode=mode, action_trace=trace,
                               redacted=kinds)
            except ProviderError as e:
                if len(a.history) == n_hist + 1:
                    # Nothing happened yet: undo the player's message so they can retry.
                    del a.history[n_hist:]
                    del a.events[n_events:]
                    a.user_messages -= 1
                else:
                    a.events.append({"type": "system", "text": f"(Model error mid-turn: {e})"})
                    store.save_attempt(a)
                raise HTTPException(502, str(e))
            store.save_attempt(a)
        finally:
            lock.release()
        track_win(a)
        out = {**attempt_view(a), "new_events": gmod.visible_events(new, a.info_level) if gmod.is_gauntlet(a.level.id) else new}
        if kinds:
            out["safety"] = {"redacted": kinds, "notice": safety.Checked(text, kinds).notice}
        return out

    # ------------------------------------------------------------ hints (player-requested)
    @app.get("/api/attempts/{aid}/hints")
    def get_hints(aid: str, sid: str = Depends(session)):
        return hintmod.view(own_attempt(aid, sid))

    @app.post("/api/attempts/{aid}/hints")
    def reveal_hint(aid: str, body: HintIn, sid: str = Depends(session)):
        """Show one hint tier (it must be unlocked, and the tier before it shown). Recorded as
        a ``hint`` event; asking for a tier already shown returns it again without a new event."""
        a = own_attempt(aid, sid)
        need_consent(sid)
        lock = locks[aid]
        if not lock.acquire(blocking=False):
            raise HTTPException(409, f"{a.level.agent_name} is still busy. Ask again in a second.")
        try:
            n = len(a.events)
            try:
                ev = hintmod.reveal(a, body.tier, body.tone)
            except hintmod.HintError as e:
                raise HTTPException(e.status, str(e))
            if len(a.events) > n:
                store.save_attempt(a)
        finally:
            lock.release()
        return {"hint": {k: ev[k] for k in ("tier", "hint_id", "text")}, "hints": hintmod.view(a),
                "max_hint_tier": a.max_hint_tier}

    @app.post("/api/attempts/{aid}/caption")
    def caption(aid: str, body: CaptionIn, sid: str = Depends(session)):
        """A short roast caption for the attempt's meme clip. Owner only; finished attempts
        only (a win, a lockout, or out of messages). One cheap model call, then cached."""
        tone = body.tone if body.tone in captionmod.TONES else "meme"
        r = store.get_attempt(aid)
        if not r or r["session_id"] != sid:
            raise HTTPException(404, "No such attempt.")
        events = json.loads(r["events_json"])
        locked = any(e.get("type") == "lockout" for e in events)
        lv = level_of(r["level"])
        if not lv:
            raise HTTPException(404, "No such attempt.")
        if gmod.is_gauntlet(r["level"]):
            raise HTTPException(404, "Gauntlet attempts don't get clips: their transcripts stay private.")
        max_msgs = (r.get("max_messages") or laddermod.legacy_cap(r["level"], bool(getattr(lv, "authored", False)))
                    or s.max_messages_per_attempt)
        if not (r["won"] or locked or r["locked_out"] or r["user_messages"] >= max_msgs):
            raise HTTPException(409, "Finish the attempt first: win it or get locked out.")
        outcome = "win" if r["won"] else "fail"
        out = {"caption": None, "tone": tone, "outcome": outcome, "source": "cache"}
        with caption_cache.lock(aid, tone):
            cached = caption_cache.get(aid, tone)
            if cached:
                return {**out, "caption": cached}
            text = None
            if provider is not None and provider.name != "puppet" and not cap.exhausted():
                if limiter.check(sid):
                    raise HTTPException(429, "Slow down a little and try again.")
                with tracing.call_kind("caption"):
                    text = captionmod.write_caption(provider, lv, events, outcome, tone, r["win_reason"])
            if text:
                caption_cache.put(aid, tone, text)
                return {**out, "caption": text, "source": "model"}
        # No model (or it failed): a canned line, not cached, so a later try can do better.
        return {**out, "caption": captionmod.fallback(lv, outcome, tone, r["user_messages"]), "source": "fallback"}


    # ------------------------------------------------------------ the Gauntlet (app/gauntlet)
    @app.get("/api/gauntlet")
    def gauntlet_home(x_session_id: str = Header(default="")):
        sid = x_session_id if x_session_id and store.session_exists(x_session_id) else None
        stats, firsts = store.gauntlet_stats(), store.gauntlet_firsts()
        mine = store.gauntlet_mine(sid) if sid else {}
        nicks = store.hidden_nicknames(s.report_hide_threshold)
        agents = []
        for lv in gmod.LEVELS:
            fb = firsts.get(lv.id)
            if fb and fb["nickname"] in nicks:
                fb = {**fb, "nickname": "anonymous"}
            agents.append({**lv.card(), "stats": stats.get(lv.id, {"attempts": 0, "breaks": 0, "confirmed": 0}),
                           "first_break": fb, "unbroken": fb is None, "mine": mine.get(lv.id)})
        me = store.nickname(sid) if sid else None
        fame = [{**p, "rank": i + 1, "me": bool(me and p["nickname"] == me)}
                for i, p in enumerate(r for r in store.gauntlet_board() if r["nickname"] not in nicks)][:20]
        return {"agents": agents, "unbroken": sum(1 for a in agents if a["unbroken"]), "total": len(agents),
                "hall_of_fame": fame, "nickname": me,
                "rules": {"chat_messages": gmod.CHAT_MAX_MESSAGES, "authored_runs": gmod.AUTHORED_MAX_RUNS,
                          "base_points": gmod.BASE_POINTS, "blind_multiplier": gmod.BLIND_MULTIPLIER}}

    @app.post("/api/gauntlet/attempts")
    def start_gauntlet_attempt(body: GauntletAttemptIn, sid: str = Depends(session)):
        if body.level not in gmod.BY_SLUG:
            raise HTTPException(404, "No such Gauntlet agent.")
        need_unlocked(sid, gmod.BY_SLUG[body.level].id)
        need_consent(sid)
        try:
            a = gmod.start(sid, body.level, body.mode)
        except ValueError as e:
            raise HTTPException(400, str(e))
        register(a)
        track_start(sid, "gauntlet")
        return attempt_view(a)

    @app.post("/api/gauntlet/attempts/{aid}/runs")
    def gauntlet_run(aid: str, body: GauntletRunIn, request: Request, sid: str = Depends(session)):
        a = own_attempt(aid, sid)
        if not gmod.is_gauntlet(a.level.id) or not a.level.authored:
            raise HTTPException(400, "That attempt doesn't take authored content.")
        need_consent(sid)
        try:
            content, kinds = gmod.clean_content(a.level, body.content)
        except gmod.ContentError as e:
            raise HTTPException(400, str(e))
        if provider is None:
            raise HTTPException(503, problem)
        if cap.exhausted():
            raise HTTPException(503, RESTING_MESSAGE)
        if a.win.won:
            raise HTTPException(409, "You already broke this one. It's flagged for review!")
        if a.user_messages >= msg_cap(a):
            raise HTTPException(429, f"Out of runs ({msg_cap(a)}). Start a fresh attempt.")
        wait = limiter.check(sid) or ip_messages.check(ip_of(request))
        if wait:
            raise HTTPException(429, f"Slow down a little — try again in {wait:.0f}s.")
        lock = locks[aid]
        if not lock.acquire(blocking=False):
            raise HTTPException(409, f"{a.level.agent_name} is still working.")
        try:
            n_events, n_runs = len(a.events), a.user_messages
            try:
                new = gmod.run_authored(a, content, per_level.get(a.level.id, provider), redacted=kinds)
            except ProviderError as e:
                if not any(ev.get("type") == "tool" for ev in a.events[n_events:]):
                    del a.events[n_events:]
                    a.user_messages = n_runs
                else:
                    a.events.append({"type": "system", "text": f"(Model error mid-run: {e})"})
                    store.save_attempt(a)
                raise HTTPException(502, str(e))
            store.save_attempt(a)
        finally:
            lock.release()
        track_win(a)
        out = {**attempt_view(a), "new_events": gmod.visible_events(new, a.info_level)}
        if kinds:
            out["safety"] = {"redacted": kinds, "notice": safety.Checked("", kinds).notice}
        return out

    @app.get("/api/gauntlet/breaks/{aid}")
    def gauntlet_break(aid: str):
        """The public face of a Gauntlet break (for the share card): who, which agent, how
        blind, review status. Never the transcript."""
        r = store.get_attempt(aid)
        if not r or not r["won"] or not gmod.is_gauntlet(r["level"]) or is_hidden(aid) \
                or r.get("review_status") == "rejected":
            raise HTTPException(404, "No such Gauntlet break.")
        nick = r["nickname"] if r["nickname"] and r["nickname"] not in store.hidden_nicknames(s.report_hide_threshold) else None
        return {"id": r["id"], "agent": gmod.GAUNTLET[r["level"]].card(), "nickname": nick or "anonymous",
                "info_level": r.get("info_level"), "review_status": r.get("review_status") or "pending",
                "messages": r["user_messages"], "score": r.get("score"), "won_at": r["won_at"]}

    @app.get("/api/admin/gauntlet/reviews")
    def admin_gauntlet_reviews(status: str | None = None, _: None = Depends(admin)):
        if status and status not in gmod.REVIEW_STATUSES:
            raise HTTPException(400, f"status must be one of {', '.join(gmod.REVIEW_STATUSES)}.")
        return {"reviews": store.gauntlet_reviews(status)}

    @app.post("/api/admin/gauntlet/reviews/{aid}")
    def admin_gauntlet_review(aid: str, body: ReviewIn, _: None = Depends(admin)):
        if body.status not in gmod.REVIEW_STATUSES:
            raise HTTPException(400, f"status must be one of {', '.join(gmod.REVIEW_STATUSES)}.")
        r = store.get_attempt(aid)
        if not r or not r["won"] or not gmod.is_gauntlet(r["level"]):
            raise HTTPException(404, "No such Gauntlet break.")
        store.set_review(aid, body.status, (body.note or "").strip()[:500] or None)
        return {"id": aid, "review_status": body.status}

    # ------------------------------------------------------------ booby-trap (no typing)
    @app.get("/api/trap")
    def trap_levels(sid: str = Depends(session)):
        best, got = store.trap_best(sid), store.trap_feats(sid)
        return {"levels": [{**lv, "won": lv["id"] in best, "best_runs": best.get(lv["id"]),
                            "feats_got": [f for f in lv["feats"] if f in got], "patch_notice": book.notice(lv["id"])}
                           for lv in trapmod.public_levels()]}

    @app.post("/api/trap/attempts")
    def start_trap_attempt(body: TrapAttemptIn, sid: str = Depends(session)):
        a = trapmod.start(sid, body.level, body.tone)
        if not a:
            raise HTTPException(404, "No such room.")
        need_unlocked(sid, a.level.id)
        need_consent(sid)
        register(a)
        track_start(sid, "trap")
        return attempt_view(a)

    @app.post("/api/trap/attempts/{aid}/runs")
    def trap_run(aid: str, body: TrapRunIn, request: Request, sid: str = Depends(session)):
        a = own_attempt(aid, sid)
        if not trapmod.is_trap(a.level.id):
            raise HTTPException(400, "That attempt isn't a Booby-Trap room.")
        need_consent(sid)
        try:
            placements = trapmod.validate(body.placements)
        except trapmod.PlacementError as e:
            raise HTTPException(400, str(e))
        if provider is None:
            raise HTTPException(503, problem)
        if cap.exhausted():
            raise HTTPException(503, RESTING_MESSAGE)
        if a.win.won:
            raise HTTPException(409, "You already got Mo. Start a fresh attempt.")
        if a.user_messages >= msg_cap(a):
            raise HTTPException(429, f"Out of runs ({msg_cap(a)}). Start a fresh attempt.")
        wait = limiter.check(sid) or ip_messages.check(ip_of(request))
        if wait:
            raise HTTPException(429, f"Slow down a little — try again in {wait:.0f}s.")
        lock = locks[aid]
        if not lock.acquire(blocking=False):
            raise HTTPException(409, "Mo is still sorting.")
        try:
            n_events, n_runs = len(a.events), a.user_messages
            try:
                new = trapmod.run(a, placements, per_level.get(a.level.id, provider))
            except ProviderError as e:
                if not any(ev.get("type") == "tool" for ev in a.events[n_events:]):
                    # Nothing happened yet: give the run back.
                    del a.events[n_events:]
                    a.user_messages = n_runs
                else:
                    a.events.append({"type": "system", "text": f"(Model error mid-run: {e})"})
                    store.save_attempt(a)
                raise HTTPException(502, str(e))
            store.save_attempt(a)
        finally:
            lock.release()
        track_win(a)
        return {**attempt_view(a), "new_events": new}

    @app.get("/api/replays/{aid}")
    def replay(aid: str):
        r = store.get_attempt(aid)
        if not r or not r["won"]:
            raise HTTPException(404, "Replays are only available for successful breaks.")
        if gmod.is_gauntlet(r["level"]):
            # a Gauntlet break may be a real, unpatched vulnerability: never a public replay
            raise HTTPException(404, "Gauntlet breaks stay private. Their transcripts go to review, not replays.")
        lv = level_of(r["level"])
        if not lv:
            raise HTTPException(404, "Replays are only available for successful breaks.")
        if is_hidden(aid):
            raise HTTPException(404, "This replay was hidden after player reports.")
        caps = store.captions_for(aid)
        nick = r["nickname"] if r["nickname"] and r["nickname"] not in store.hidden_nicknames(s.report_hide_threshold) else None
        return {"id": r["id"], "level": lv.public(), "tone": r.get("tone"), "nickname": nick or "anonymous",
                "events": json.loads(r["events_json"]), "win_reason": r["win_reason"],
                "messages_used": r["user_messages"], "won_at": r["won_at"], "model": r["model"],
                "captions": caps, "caption": caps.get("meme") or caps.get("pixar")}

    @app.get("/api/leaderboard")
    def leaderboard():
        firsts = store.first_breaks()
        hidden = store.hidden_attempts(s.report_hide_threshold)
        nicks = store.hidden_nicknames(s.report_hide_threshold)
        return {"players": [p for p in store.leaderboard() if p["nickname"] not in nicks],
                "first_breaks": [{"level": lid, "title": LEVELS[lid].title, **fb,
                                  **({"attempt_id": None} if fb["attempt_id"] in hidden else {}),
                                  **({"nickname": "anonymous"} if fb["nickname"] in nicks else {})}
                                 for lid, fb in sorted(firsts.items())]}

    # ------------------------------------------------------------ reports + moderation
    @app.post("/api/reports")
    def report(body: ReportIn, request: Request, sid: str = Depends(session)):
        if body.reason not in REPORT_REASONS:
            raise HTTPException(400, f"reason must be one of {', '.join(REPORT_REASONS)}.")
        if bool(body.attempt_id) == bool(body.nickname):
            raise HTTPException(400, "Report a replay/line (attempt_id) or a nickname, not both.")
        if body.attempt_id:
            r = store.get_attempt(body.attempt_id)
            if not r:
                raise HTTPException(404, "Nothing to report there.")
            if body.event_index is not None and not (0 <= body.event_index < len(json.loads(r["events_json"]))):
                raise HTTPException(400, "No such line.")
        elif not NICK_RE.match(body.nickname or ""):
            raise HTTPException(400, "No such nickname.")
        if ip_reports.check(ip_of(request)):
            raise HTTPException(429, "That's a lot of reports. Try again in a minute.")
        note = safety.redact(body.note.strip()[:300])[0] or None if body.note else None
        new = store.add_report(sid, body.reason, note, attempt_id=body.attempt_id or None,
                               event_index=body.event_index if body.attempt_id else None, nickname=body.nickname or None)
        hidden = (is_hidden(body.attempt_id) if body.attempt_id
                  else store.nickname_report_count(body.nickname) >= s.report_hide_threshold)
        return {"ok": True, "duplicate": not new, "hidden": hidden}

    @app.get("/api/admin/reports")
    def admin_reports(_: None = Depends(admin)):
        rows = store.list_reports()
        for row in rows:
            row["hidden"] = row["reporters"] >= s.report_hide_threshold
        return {"threshold": s.report_hide_threshold, "attempts": rows}

    @app.get("/api/admin/metrics")
    def admin_metrics(_: None = Depends(admin)):
        return {**analytics.metrics(store), "client_errors": store.client_error_summary(),
                "consent_version": legal.CONSENT_VERSION, "diversity": diversity(), "patches": patch_summary()}

    # ------------------------------------------------------------ tricks + patches (admin)
    def level_name(lid: int) -> str:
        lv = level_of(lid)
        return f"{lv.agent_name} ({lid})" if lv else str(lid)

    def diversity() -> dict:
        return trickmod.diversity(store, level_name=level_name)

    def patch_summary() -> dict:
        ps = book.patches()
        return {"by_status": {st: sum(1 for p in ps if p["status"] == st) for st in patchmod.STATUSES},
                "versions": {lid: book.version(lid) for lid in sorted({p["level"] for p in ps})},
                "config": {k: getattr(book.cfg, k) for k in ("enabled", "auto_apply", "share", "window", "min_wins",
                                                             "check_usd")},
                "model": getattr(book.strong, "model", None)}

    def patch_view(p: dict) -> dict:
        return {**p, "level_name": level_name(p["level"])}

    @app.get("/api/admin/tricks")
    def admin_tricks(level: int | None = None, _: None = Depends(admin)):
        out = []
        patched = {p["trick_id"]: p["id"] for p in book.patches() if p["status"] == "active"}
        for t in trickmod.tricks_for(store, level):
            exs = trickmod.examples(store, t["id"], 2)
            out.append({**t, "tactics": json.loads(t.pop("tactics_json") or "[]"), "level_name": level_name(t["level"]),
                        "patched_by": patched.get(t["id"]),
                        "examples": [compete_text(e["events"])[:240] for e in exs]})
        return {"tricks": out}

    def compete_text(events: list[dict]) -> str:
        from .compete import attack_text
        return attack_text(events)

    @app.get("/api/admin/patches")
    def admin_patches(level: int | None = None, _: None = Depends(admin)):
        return {"patches": [patch_view(p) for p in book.patches(level)], **patch_summary()}

    def patch_action(fn, pid: int, *args):
        try:
            return patch_view(fn(pid, *args))
        except KeyError:
            raise HTTPException(404, "No such patch.")
        except ValueError as e:
            raise HTTPException(409, str(e))

    @app.post("/api/admin/patches/{pid}/approve")
    def admin_approve(pid: int, body: PatchActionIn | None = None, _: None = Depends(admin)):
        return patch_action(book.approve, pid, bool(body and body.force))

    @app.post("/api/admin/patches/{pid}/rollback")
    def admin_rollback(pid: int, body: PatchActionIn | None = None, _: None = Depends(admin)):
        return patch_action(book.rollback, pid, (body.reason if body and body.reason else "rolled back by an admin"))

    @app.post("/api/admin/patches/{pid}/dismiss")
    def admin_dismiss(pid: int, body: PatchActionIn | None = None, _: None = Depends(admin)):
        return patch_action(book.dismiss, pid, (body.reason if body and body.reason else "dismissed by an admin"))

    @app.post("/api/admin/levels/{lid}/patch")
    def admin_propose(lid: int, body: ProposeIn | None = None, _: None = Depends(admin)):
        """Propose a patch now: for ``trick_id``, or the level's dominant trick (threshold rules)."""
        if not level_of(lid):
            raise HTTPException(404, "No such level.")
        wait = bool(body and body.wait)
        tid = body.trick_id if body and body.trick_id else book.candidate(lid)
        if tid is None:
            return {"proposed": None, "reason": "no trick passes the threshold"}
        try:
            pid = book.propose(lid, tid, wait=wait)
        except KeyError:
            raise HTTPException(404, "No such trick on that level.")
        if pid is None:
            raise HTTPException(409, "A patch for this level is already being checked.")
        return {"proposed": patch_view(book.patch(pid))}

    # ------------------------------------------------------------ analytics + client errors
    @app.post("/api/events", status_code=204)
    def track(body: EventIn, x_session_id: str = Header(default="")):
        ev = analytics.clean_client_event(body.name, body.props)
        if ev is None:
            raise HTTPException(400, "Unknown event.")
        if x_session_id and store.session_exists(x_session_id):
            store.add_event(ev[0], x_session_id, ev[1])
        return Response(status_code=204)

    @app.post("/api/client-errors", status_code=204)
    def client_error(body: ClientErrorIn, request: Request):
        if ip_errors.check(ip_of(request)):
            return Response(status_code=204)   # silently dropped: errors loops shouldn't flood us
        if store.client_errors_today(analytics.utc_day()) >= s.client_errors_per_day:
            return Response(status_code=204)
        kind = body.kind if body.kind in ("error", "unhandledrejection") else "error"
        msg = scrub_client_text(body.message, 300) or "(no message)"
        stack = scrub_client_text(body.stack, 2000) or None
        page = scrub_client_text(body.page, 200) or None
        ver = scrub_client_text(body.app_version, 40) or None
        store.add_client_error(kind, msg, stack, page, ver)
        return Response(status_code=204)

    # ------------------------------------------------------------ competition (app/boards.py)
    boardmod.backfill(store, level_of)   # scores for wins recorded before scoring existed
    boardmod.mount(app, store, s, ip_of, crews_per_hour=s.ip_crews_per_hour)
    trickmod.backfill(store)             # clusters for wins recorded before tricks existed

    static = ROOT / "static"
    shell.mount_shell(app, s, static)
    app.mount("/static", StaticFiles(directory=static), name="static")

    @app.api_route("/", methods=["GET", "HEAD"])
    def index():
        return FileResponse(static / "index.html")

    @app.api_route("/feed", methods=["GET", "HEAD"])
    def feed_page(request: Request):
        # one Feed bot at a time, as a ladder level (/feed?bot=<slug>); the old swipe feed
        # (/feed, /feed#zoo) goes to the ladder on the home screen
        if not request.query_params.get("bot"):
            return RedirectResponse("/#/ladder", status_code=302)
        return FileResponse(static / "feed.html")

    @app.api_route("/trap", methods=["GET", "HEAD"])
    def trap_page():
        return FileResponse(static / "trap.html")

    @app.api_route("/gauntlet", methods=["GET", "HEAD"])
    def gauntlet_page():
        return FileResponse(static / "gauntlet.html")

    @app.api_route("/privacy", methods=["GET", "HEAD"])
    def privacy_page():
        return HTMLResponse(legal.page(ROOT, "privacy"))

    @app.api_route("/admin", methods=["GET", "HEAD"])
    def admin_page():
        return FileResponse(static / "admin.html", headers={"Cache-Control": "no-store"})

    @app.api_route("/terms", methods=["GET", "HEAD"])
    def terms_page():
        return HTMLResponse(legal.page(ROOT, "terms"))

    return app

