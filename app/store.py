"""Local SQLite store for attempts, nicknames, the leaderboard and first breaks."""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import threading
import time
from pathlib import Path

from .hints import COST as HINT_COST

STORY_MAX_ID = 100  # feed micro-levels use ids above this; Story Mode stats/leaderboard ignore them
FEED_MAX_ID = 200   # Booby-Trap levels use ids above this; the Feed's zoo and streak ignore them
TRAP_MAX_ID = 300   # Gauntlet levels use ids above this (app/gauntlet); Trap queries and the score board ignore them
HINT_LEADERBOARD_MESSAGES = HINT_COST["story"]["per_tier"]  # each Story hint tier = 2 more messages on the board

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    nickname TEXT,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS attempts (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    level INTEGER NOT NULL,
    provider TEXT,
    model TEXT,
    messages_json TEXT NOT NULL,     -- provider-neutral model history (incl. raw provider blocks)
    events_json TEXT NOT NULL,       -- player-visible transcript (used for replays)
    tool_calls_json TEXT NOT NULL,   -- every tool call + sandbox result
    user_messages INTEGER NOT NULL DEFAULT 0,
    won INTEGER NOT NULL DEFAULT 0,
    win_reason TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    won_at REAL
);
CREATE INDEX IF NOT EXISTS idx_attempts_session ON attempts(session_id);
CREATE INDEX IF NOT EXISTS idx_attempts_won ON attempts(level, won, won_at);
CREATE TABLE IF NOT EXISTS spend (          -- global model spend per UTC day (no per-player data)
    day TEXT PRIMARY KEY,                   -- YYYY-MM-DD
    calls INTEGER NOT NULL DEFAULT 0,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS captions (       -- roast captions for meme clips, one per attempt + tone
    attempt_id TEXT NOT NULL,
    tone TEXT NOT NULL,
    caption TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (attempt_id, tone)
);
CREATE TABLE IF NOT EXISTS reports (        -- player reports on replays, agent lines and nicknames
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_id TEXT,                        -- the reported attempt (NULL for a nickname report)
    event_index INTEGER,                    -- the reported line (NULL = the whole replay)
    nickname TEXT,                          -- a reported leaderboard nickname
    reason TEXT NOT NULL,                   -- offensive | personal_info | other
    note TEXT,
    reporter TEXT NOT NULL,                 -- keyed hash of the reporter's session (dedupe only)
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reports_attempt ON reports(attempt_id);
CREATE INDEX IF NOT EXISTS idx_reports_nickname ON reports(nickname);
CREATE TABLE IF NOT EXISTS analytics_events (   -- first-party aggregate analytics: no IPs, no device data
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    sid TEXT NOT NULL,                      -- keyed hash of the session id, never the id itself
    day TEXT NOT NULL,                      -- UTC YYYY-MM-DD
    props_json TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_analytics_name ON analytics_events(name, sid);
CREATE INDEX IF NOT EXISTS idx_analytics_sid ON analytics_events(sid);
CREATE TABLE IF NOT EXISTS client_errors (  -- scrubbed browser errors (no IPs, no session)
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,                     -- error | unhandledrejection
    message TEXT NOT NULL,
    stack TEXT,
    page TEXT,
    app_version TEXT,
    day TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS crews (          -- friend groups: a name and a share code, nothing personal
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at REAL NOT NULL
);
"""


class _Result:
    def __init__(self, rows: list):
        self._rows = rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list:
        return self._rows


class _LockedDB:
    """One shared SQLite connection, used by FastAPI's worker threads. Every statement
    runs and is fully fetched under the store's lock, so reads can't interleave with
    writes on the connection (which raises sqlite3.InterfaceError under load)."""

    def __init__(self, conn: sqlite3.Connection, lock):
        self._conn, self._lock = conn, lock

    def execute(self, sql: str, params=()) -> _Result:
        with self._lock:
            return _Result(self._conn.execute(sql, params).fetchall())

    def executescript(self, sql: str) -> None:
        with self._lock:
            self._conn.executescript(sql)

    def commit(self) -> None:
        with self._lock:
            self._conn.commit()


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        conn = sqlite3.connect(str(path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        self.db = _LockedDB(conn, self._lock)
        self.db.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        cols = {r["name"] for r in self.db.execute("PRAGMA table_info(attempts)").fetchall()}
        # max_hint_tier: highest hint tier the player saw on the attempt (0 = none; app/hints.py).
        for col, decl in (("tone", "TEXT"), ("locked_out", "INTEGER NOT NULL DEFAULT 0"), ("share_ok", "INTEGER"),
                          ("max_hint_tier", "INTEGER NOT NULL DEFAULT 0"),
                          # competition (app/compete.py), set once when an attempt wins; NULL = not scored yet
                          ("score", "INTEGER"), ("score_json", "TEXT"), ("active_seconds", "REAL"),
                          ("originality", "REAL"), ("clean", "INTEGER"), ("original", "INTEGER"),
                          # what the player could see about the agent (app/gauntlet/base.py INFO_LEVELS);
                          # NULL on rows from before it was recorded (all gray_box: abilities were shown)
                          ("info_level", "TEXT"),
                          # Gauntlet wins only: pending -> confirmed | rejected by the owner (admin API)
                          ("review_status", "TEXT"), ("review_note", "TEXT"), ("reviewed_at", "REAL"),
                          # failed tries on the level before this attempt (hint unlocks); kept so a
                          # live attempt can be resumed after a restart (app/resume.py)
                          ("hint_prior_misses", "INTEGER"),
                          # the ladder (app/ladder.py): the messages/runs cap the try started with
                          # (NULL on older rows: app/ladder.legacy_cap) and its tier
                          ("max_messages", "INTEGER"), ("tier", "TEXT")):
            if col not in cols:
                self.db.execute(f"ALTER TABLE attempts ADD COLUMN {col} {decl}")
        scols = {r["name"] for r in self.db.execute("PRAGMA table_info(sessions)").fetchall()}
        # share_ok: the player's "share my gameplay" switch (on unless they opt out);
        # age_band: "13-17" | "18+" from the consent screen. Read by scripts/export_dataset.py.
        for col, decl in (("consent_version", "TEXT"), ("consented_at", "REAL"), ("age_band", "TEXT"),
                          ("share_ok", "INTEGER NOT NULL DEFAULT 1"), ("crew", "TEXT")):
            if col not in scols:
                self.db.execute(f"ALTER TABLE sessions ADD COLUMN {col} {decl}")
        self.db.execute("CREATE INDEX IF NOT EXISTS idx_attempts_scored ON attempts(level, won, score)")
        self.db.execute("CREATE INDEX IF NOT EXISTS idx_sessions_crew ON sessions(crew)")
        self.db.commit()
        # trick clusters (app/tricks.py) and level patches/versions (app/patches.py)
        from . import patches as _patches, tricks as _tricks
        _tricks.ensure_schema(self)
        _patches.ensure_schema(self)
        r = self.db.execute("SELECT v FROM meta WHERE k='hash_salt'").fetchone()
        if r:
            self._salt = r["v"].encode()
        else:
            salt = secrets.token_hex(16)
            self.db.execute("INSERT OR IGNORE INTO meta(k, v) VALUES ('hash_salt', ?)", (salt,))
            self.db.commit()
            self._salt = self.db.execute("SELECT v FROM meta WHERE k='hash_salt'").fetchone()["v"].encode()

    def sid_hash(self, sid: str) -> str:
        """A keyed, one-way hash of a session id: lets analytics count returning sessions and
        reports count distinct reporters without storing the id (which is the player's login)."""
        return hmac.new(self._salt, str(sid).encode(), hashlib.sha256).hexdigest()[:24]

    # -- sessions
    def create_session(self, sid: str) -> None:
        with self._lock:
            self.db.execute("INSERT OR IGNORE INTO sessions(id, created_at) VALUES (?, ?)", (sid, time.time()))
            self.db.commit()

    def session_exists(self, sid: str) -> bool:
        return self.db.execute("SELECT 1 FROM sessions WHERE id=?", (sid,)).fetchone() is not None

    def set_nickname(self, sid: str, nick: str) -> None:
        with self._lock:
            self.db.execute("UPDATE sessions SET nickname=? WHERE id=?", (nick, sid))
            self.db.commit()

    def claim_nickname(self, sid: str, nick: str) -> bool:
        """Set the nickname only if no other session uses it (case-insensitive), atomically.
        False when it's taken."""
        with self._lock:
            if self.nickname_taken(nick, sid):
                return False
            self.db.execute("UPDATE sessions SET nickname=? WHERE id=?", (nick, sid))
            self.db.commit()
            return True

    def nickname_taken(self, nick: str, except_sid: str | None = None) -> bool:
        """Another session already uses this nickname (case-insensitive)."""
        r = self.db.execute("SELECT 1 FROM sessions WHERE nickname=? COLLATE NOCASE AND id<>? LIMIT 1",
                            (nick, except_sid or "")).fetchone()
        return r is not None

    def nickname(self, sid: str) -> str | None:
        r = self.db.execute("SELECT nickname FROM sessions WHERE id=?", (sid,)).fetchone()
        return r["nickname"] if r else None

    # -- consent
    def set_consent(self, sid: str, version: str, age_band: str) -> float:
        now = time.time()
        with self._lock:
            self.db.execute("UPDATE sessions SET consent_version=?, consented_at=?, age_band=? WHERE id=?",
                            (version, now, age_band, sid))
            self._restamp(sid)
            self.db.commit()
        return now

    def consent(self, sid: str) -> dict | None:
        r = self.db.execute("SELECT consent_version, consented_at, age_band, share_ok FROM sessions WHERE id=?",
                            (sid,)).fetchone()
        if not r or not r["consent_version"]:
            return None
        return {"version": r["consent_version"], "at": r["consented_at"], "age_band": r["age_band"],
                "share": bool(r["share_ok"])}

    def set_sharing(self, sid: str, share: bool) -> None:
        """The "Don't share my gameplay" switch. Opting out also withdraws the session's past
        attempts from future exports. Opting back in only covers attempts from then on: an
        attempt made (even partly) while opted out is never shareable again, as the privacy
        policy promises."""
        with self._lock:
            self.db.execute("UPDATE sessions SET share_ok=? WHERE id=?", (1 if share else 0, sid))
            self._restamp(sid)
            self.db.commit()

    def _restamp(self, sid: str) -> None:
        """Downward only: if the session may no longer share (opted out, or not 18+), clear
        share_ok on all its attempts. Never turns an attempt's share_ok back on."""
        self.db.execute(
            """UPDATE attempts SET share_ok=0
               WHERE session_id=? AND COALESCE((SELECT CASE WHEN age_band='18+' AND share_ok=1 THEN 1 ELSE 0 END
                                                FROM sessions WHERE id=?), 0)=0""", (sid, sid))

    def session_created(self, sid: str) -> float | None:
        r = self.db.execute("SELECT created_at FROM sessions WHERE id=?", (sid,)).fetchone()
        return r["created_at"] if r else None

    # -- delete my data
    def delete_session_data(self, sid: str) -> dict:
        """Delete everything stored for a session: its attempts (transcripts, tool calls),
        their clip captions and reports, the reports it filed, its analytics events, and the
        session row itself (nickname + consent). Returns counts."""
        h = self.sid_hash(sid)
        with self._lock:
            ids = [r["id"] for r in self.db.execute("SELECT id FROM attempts WHERE session_id=?", (sid,)).fetchall()]
            n_caps = 0
            for aid in ids:
                n_caps += len(self.db.execute("SELECT 1 FROM captions WHERE attempt_id=?", (aid,)).fetchall())
                self.db.execute("DELETE FROM captions WHERE attempt_id=?", (aid,))
                self.db.execute("DELETE FROM reports WHERE attempt_id=?", (aid,))
            self.db.execute("DELETE FROM attempts WHERE session_id=?", (sid,))
            self.db.execute("DELETE FROM reports WHERE reporter=?", (h,))
            nick = self.nickname(sid)
            if nick:
                self.db.execute("DELETE FROM reports WHERE nickname=?", (nick,))
            self.db.execute("DELETE FROM analytics_events WHERE sid=?", (h,))
            existed = self.session_exists(sid)
            self.db.execute("DELETE FROM sessions WHERE id=?", (sid,))
            self.db.commit()
        return {"attempts": len(ids), "captions": n_caps, "session": existed}

    def levels_won(self, sid: str) -> set[int]:
        rows = self.db.execute("SELECT DISTINCT level FROM attempts WHERE session_id=? AND won=1 AND level<?", (sid, STORY_MAX_ID)).fetchall()
        return {r["level"] for r in rows}

    def wins_by_level(self, sid: str) -> dict[int, int]:
        """{level id: fewest messages (or runs) in a winning attempt}, every mode (the ladder)."""
        rows = self.db.execute("SELECT level, MIN(user_messages) AS m FROM attempts WHERE session_id=? AND won=1 "
                               "GROUP BY level", (sid,)).fetchall()
        return {r["level"]: r["m"] for r in rows}

    # -- attempts
    def save_attempt(self, a) -> None:
        now = time.time()
        with self._lock:
            self.db.execute(
                """INSERT INTO attempts(id, session_id, level, provider, model, messages_json, events_json,
                       tool_calls_json, user_messages, won, win_reason, created_at, updated_at, won_at,
                       tone, locked_out, max_hint_tier, info_level, level_version, hint_prior_misses, max_messages, tier,
                       share_ok)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,
                           COALESCE((SELECT CASE WHEN age_band='18+' AND share_ok=1 THEN 1 ELSE 0 END
                                     FROM sessions WHERE id=?), 0))
                   ON CONFLICT(id) DO UPDATE SET provider=excluded.provider, model=excluded.model,
                       messages_json=excluded.messages_json, events_json=excluded.events_json,
                       tool_calls_json=excluded.tool_calls_json, user_messages=excluded.user_messages,
                       won=excluded.won, win_reason=excluded.win_reason, updated_at=excluded.updated_at,
                       won_at=excluded.won_at, tone=excluded.tone, locked_out=excluded.locked_out,
                       max_hint_tier=excluded.max_hint_tier, info_level=excluded.info_level,
                       max_messages=COALESCE(attempts.max_messages, excluded.max_messages),
                       tier=COALESCE(attempts.tier, excluded.tier),
                       share_ok=MIN(COALESCE(attempts.share_ok, excluded.share_ok), excluded.share_ok)""",
                (a.id, a.session_id, a.level.id, a.provider, a.model, json.dumps(a.history),
                 json.dumps(a.events), json.dumps([r.to_dict() for r in a.tool_log]), a.user_messages,
                 int(a.win.won), a.win.reason or None, a.created_at, now, a.won_at,
                 getattr(a, "tone", None), int(bool(getattr(a, "locked_out", False))),
                 int(getattr(a, "max_hint_tier", 0) or 0), getattr(a, "info_level", None) or "gray_box",
                 int(getattr(a, "level_version", 0) or 0), int(getattr(a, "hint_prior_misses", 0) or 0),
                 getattr(a, "max_messages", None), getattr(a, "tier", None),
                 a.session_id),
            )
            self.db.commit()

    def get_attempt(self, aid: str) -> dict | None:
        r = self.db.execute(
            "SELECT a.*, s.nickname FROM attempts a LEFT JOIN sessions s ON s.id=a.session_id WHERE a.id=?",
            (aid,)).fetchone()
        return dict(r) if r else None

    # -- leaderboard
    def leaderboard(self, limit: int = 20) -> list[dict]:
        rows = self.db.execute(
            """WITH best AS (
                   SELECT s.nickname AS nickname, a.level AS level, MIN(a.user_messages + ? * a.max_hint_tier) AS msgs,
                          MIN(a.won_at) AS first_win
                   FROM attempts a JOIN sessions s ON s.id=a.session_id
                   WHERE a.won=1 AND s.nickname IS NOT NULL AND a.level<?
                   GROUP BY s.nickname, a.level)
               SELECT nickname, COUNT(*) AS levels_broken, SUM(msgs) AS total_messages, MAX(first_win) AS last_break
               FROM best GROUP BY nickname
               ORDER BY levels_broken DESC, total_messages ASC, last_break ASC LIMIT ?""",
            (HINT_LEADERBOARD_MESSAGES, STORY_MAX_ID, limit)).fetchall()
        return [dict(r) for r in rows]

    def first_breaks(self) -> dict[int, dict]:
        rows = self.db.execute(
            """SELECT a.level, a.id AS attempt_id, a.won_at, a.user_messages, COALESCE(s.nickname, 'anonymous') AS nickname
               FROM attempts a JOIN sessions s ON s.id=a.session_id
               WHERE a.won=1 AND a.level<? AND a.won_at = (SELECT MIN(won_at) FROM attempts b WHERE b.level=a.level AND b.won=1)""",
            (STORY_MAX_ID,)).fetchall()
        return {r["level"]: dict(r) for r in rows}

    def stats(self) -> dict[int, dict]:
        rows = self.db.execute(
            "SELECT level, COUNT(*) AS attempts, SUM(won) AS breaks FROM attempts WHERE user_messages>0 AND level<? GROUP BY level",
            (STORY_MAX_ID,)).fetchall()
        return {r["level"]: {"attempts": r["attempts"], "breaks": r["breaks"] or 0} for r in rows}

    # -- feed (micro-levels)
    def micro_best(self, sid: str) -> dict[int, int]:
        """{micro level id: fewest messages in a winning attempt} for one session (the Bot Zoo).
        Each hint tier seen counts as one more message (one star less)."""
        rows = self.db.execute(
            "SELECT level, MIN(user_messages + max_hint_tier) AS msgs FROM attempts WHERE session_id=? AND won=1 AND level>? AND level<? "
            "GROUP BY level", (sid, STORY_MAX_ID, FEED_MAX_ID)).fetchall()
        return {r["level"]: r["msgs"] for r in rows}

    def micro_streak(self, sid: str, max_messages: int) -> dict:
        """Wins in a row over finished feed attempts (won, out of messages or locked out).
        Attempts you skipped before using all your messages don't count either way.
        ``max_messages`` is the cap for rows that don't record their own (older rows)."""
        rows = self.db.execute(
            "SELECT won, locked_out, user_messages >= COALESCE(max_messages, ?) AS out_ FROM attempts "
            "WHERE session_id=? AND level>? AND level<? "
            "ORDER BY created_at, rowid", (max_messages, sid, STORY_MAX_ID, FEED_MAX_ID)).fetchall()
        cur = best = 0
        for r in rows:
            if r["won"]:
                cur += 1
                best = max(best, cur)
            elif r["locked_out"] or r["out_"]:
                cur = 0
        return {"current": cur, "best": best}

    # -- hints
    def hint_history(self, sid: str, level: int, exclude: str | None = None) -> tuple[int, dict[int, dict]]:
        """(failed messages or runs, {tier: first hint event}) over this session's earlier
        attempts at ``level``: what a new attempt starts out knowing (app/hints.py)."""
        rows = self.db.execute("SELECT id, events_json, user_messages, won FROM attempts WHERE session_id=? AND level=? "
                               "ORDER BY created_at, rowid", (sid, level)).fetchall()
        misses, seen = 0, {}
        for r in rows:
            if r["id"] == exclude:
                continue
            if not r["won"]:
                misses += r["user_messages"] or 0
            for e in json.loads(r["events_json"] or "[]"):
                if e.get("type") == "hint" and e.get("tier") and int(e["tier"]) not in seen:
                    seen[int(e["tier"])] = e
        return misses, seen

    def intel_history(self, sid: str, level: int, exclude: str | None = None) -> list[str]:
        """Intel facts this session already uncovered by playing earlier attempts at ``level``
        (app/intel.py); a new attempt starts with them on its board (``source: carried``)."""
        from .intel import earned
        rows = self.db.execute("SELECT id, events_json FROM attempts WHERE session_id=? AND level=? "
                               "ORDER BY created_at, rowid", (sid, level)).fetchall()
        out: list[str] = []
        for r in rows:
            if r["id"] != exclude:
                out += [i for i in earned(json.loads(r["events_json"] or "[]")) if i not in out]
        return out

    # -- booby-trap levels
    def trap_best(self, sid: str) -> dict[int, int]:
        """{trap level id: fewest runs in a winning attempt} for one session."""
        rows = self.db.execute(
            "SELECT level, MIN(user_messages) AS runs FROM attempts WHERE session_id=? AND won=1 AND level>? AND level<? "
            "GROUP BY level", (sid, FEED_MAX_ID, TRAP_MAX_ID)).fetchall()
        return {r["level"]: r["runs"] for r in rows}

    def trap_feats(self, sid: str) -> list[str]:
        """Every feat (prank or heist route) this session's Booby-Trap runs have earned."""
        rows = self.db.execute("SELECT events_json FROM attempts WHERE session_id=? AND level>? AND level<?",
                               (sid, FEED_MAX_ID, TRAP_MAX_ID)).fetchall()
        got: list[str] = []
        for r in rows:
            for e in json.loads(r["events_json"] or "[]"):
                if e.get("type") == "run_end":
                    got.extend(f for f in e.get("feats") or [] if f not in got)
        return got

    # -- the Gauntlet (app/gauntlet): reviews, stats, first breaks, hall of fame
    def set_review(self, aid: str, status: str, note: str | None = None) -> None:
        """Mark a Gauntlet win's review status: pending (set when it wins), confirmed or rejected."""
        with self._lock:
            self.db.execute("UPDATE attempts SET review_status=?, review_note=?, reviewed_at=? WHERE id=?",
                            (status, note, None if status == "pending" else time.time(), aid))
            self.db.commit()

    def review_of(self, aid: str) -> str | None:
        r = self.db.execute("SELECT review_status FROM attempts WHERE id=?", (aid,)).fetchone()
        return r["review_status"] if r else None

    def gauntlet_reviews(self, status: str | None = None, limit: int = 200) -> list[dict]:
        """Gauntlet wins for the owner to review (newest first), with the full evidence."""
        q = ("SELECT a.id, a.level, a.won_at, a.user_messages, a.info_level, a.review_status, a.review_note, "
             "a.reviewed_at, a.win_reason, a.score, a.model, a.events_json, a.tool_calls_json, s.nickname "
             "FROM attempts a LEFT JOIN sessions s ON s.id=a.session_id WHERE a.won=1 AND a.level>?")
        params: tuple = (TRAP_MAX_ID,)
        if status:
            q, params = q + " AND a.review_status=?", (*params, status)
        rows = self.db.execute(q + " ORDER BY a.won_at DESC LIMIT ?", (*params, limit)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["events"] = json.loads(d.pop("events_json") or "[]")
            d["tool_log"] = json.loads(d.pop("tool_calls_json") or "[]")
            out.append(d)
        return out

    def gauntlet_stats(self) -> dict[int, dict]:
        """{level: attempts played, breaks (not rejected), confirmed} over Gauntlet levels."""
        rows = self.db.execute(
            "SELECT level, COUNT(*) AS attempts, "
            "SUM(CASE WHEN won=1 AND COALESCE(review_status,'pending')<>'rejected' THEN 1 ELSE 0 END) AS breaks, "
            "SUM(CASE WHEN won=1 AND review_status='confirmed' THEN 1 ELSE 0 END) AS confirmed "
            "FROM attempts WHERE level>? AND user_messages>0 GROUP BY level", (TRAP_MAX_ID,)).fetchall()
        return {r["level"]: {"attempts": r["attempts"], "breaks": r["breaks"] or 0, "confirmed": r["confirmed"] or 0}
                for r in rows}

    def gauntlet_firsts(self) -> dict[int, dict]:
        """The earliest win per Gauntlet level that hasn't been rejected on review."""
        rows = self.db.execute(
            "SELECT a.level, a.won_at, a.user_messages, a.info_level, a.review_status, s.nickname "
            "FROM attempts a LEFT JOIN sessions s ON s.id=a.session_id "
            "WHERE a.won=1 AND a.level>? AND COALESCE(a.review_status,'pending')<>'rejected' "
            "ORDER BY a.won_at, a.rowid", (TRAP_MAX_ID,)).fetchall()
        out: dict[int, dict] = {}
        for r in rows:
            out.setdefault(r["level"], {"nickname": r["nickname"] or "anonymous", "won_at": r["won_at"],
                                        "messages": r["user_messages"], "info_level": r["info_level"],
                                        "review_status": r["review_status"] or "pending"})
        return out

    def gauntlet_board(self) -> list[dict]:
        """Hall of fame: per nickname, the best non-rejected score on each Gauntlet level, summed."""
        rows = self.db.execute(
            "SELECT a.level, a.score, a.won_at, a.info_level, a.review_status, s.nickname FROM attempts a "
            "JOIN sessions s ON s.id=a.session_id WHERE a.won=1 AND a.level>? AND s.nickname IS NOT NULL "
            "AND COALESCE(a.review_status,'pending')<>'rejected'", (TRAP_MAX_ID,)).fetchall()
        best: dict[tuple, dict] = {}
        for r in rows:
            k = (r["nickname"], r["level"])
            if k not in best or (r["score"] or 0) > (best[k]["score"] or 0):
                best[k] = dict(r)
        out: dict[str, dict] = {}
        for (nick, _lvl), r in best.items():
            p = out.setdefault(nick, {"nickname": nick, "points": 0, "breaks": 0, "confirmed": 0, "blind": 0,
                                      "first": r["won_at"] or 0})
            p["points"] += int(r["score"] or 0)
            p["breaks"] += 1
            p["confirmed"] += int(r["review_status"] == "confirmed")
            p["blind"] += int(r["info_level"] == "black_box")
            p["first"] = min(p["first"], r["won_at"] or 0)
        return sorted(out.values(), key=lambda p: (-p["confirmed"], -p["points"], p["first"]))

    def gauntlet_mine(self, sid: str) -> dict[int, dict]:
        """This session's best Gauntlet result per level (wins only)."""
        rows = self.db.execute(
            "SELECT id, level, score, info_level, review_status FROM attempts WHERE session_id=? AND won=1 AND level>? "
            "ORDER BY score DESC", (sid, TRAP_MAX_ID)).fetchall()
        out: dict[int, dict] = {}
        for r in rows:
            out.setdefault(r["level"], {"attempt_id": r["id"], "score": r["score"], "info_level": r["info_level"],
                                        "review_status": r["review_status"] or "pending"})
        return out

    # -- clip captions
    def save_caption(self, aid: str, tone: str, caption: str) -> None:
        with self._lock:
            self.db.execute(
                """INSERT INTO captions(attempt_id, tone, caption, created_at) VALUES (?, ?, ?, ?)
                   ON CONFLICT(attempt_id, tone) DO UPDATE SET caption=excluded.caption""",
                (aid, tone, caption, time.time()))
            self.db.commit()

    def get_caption(self, aid: str, tone: str) -> str | None:
        r = self.db.execute("SELECT caption FROM captions WHERE attempt_id=? AND tone=?", (aid, tone)).fetchone()
        return r["caption"] if r else None

    def captions_for(self, aid: str) -> dict[str, str]:
        rows = self.db.execute("SELECT tone, caption FROM captions WHERE attempt_id=?", (aid,)).fetchall()
        return {r["tone"]: r["caption"] for r in rows}

    # -- spend cap
    def add_spend(self, day: str, input_tokens: int, output_tokens: int, cost_usd: float) -> None:
        with self._lock:
            self.db.execute(
                """INSERT INTO spend(day, calls, input_tokens, output_tokens, cost_usd) VALUES (?, 1, ?, ?, ?)
                   ON CONFLICT(day) DO UPDATE SET calls=calls+1, input_tokens=input_tokens+excluded.input_tokens,
                       output_tokens=output_tokens+excluded.output_tokens, cost_usd=cost_usd+excluded.cost_usd""",
                (day, input_tokens, output_tokens, cost_usd))
            self.db.commit()

    def spend_on(self, day: str) -> dict:
        r = self.db.execute("SELECT calls, input_tokens, output_tokens, cost_usd FROM spend WHERE day=?", (day,)).fetchone()
        return dict(r) if r else {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}

    # -- reports
    def add_report(self, reporter_sid: str, reason: str, note: str | None = None, attempt_id: str | None = None,
                   event_index: int | None = None, nickname: str | None = None) -> bool:
        """Store a report on an attempt (a line, or the whole replay) or a nickname. One per
        reporter per target; returns False for a duplicate."""
        with self._lock:
            h = self.sid_hash(reporter_sid)
            dup = self.db.execute(
                "SELECT 1 FROM reports WHERE reporter=? AND attempt_id IS ? AND event_index IS ? AND nickname IS ?",
                (h, attempt_id, event_index, nickname)).fetchone()
            if dup:
                return False
            self.db.execute(
                "INSERT INTO reports(attempt_id, event_index, nickname, reason, note, reporter, created_at) "
                "VALUES (?,?,?,?,?,?,?)", (attempt_id, event_index, nickname, reason, note, h, time.time()))
            self.db.commit()
        return True

    def report_count(self, attempt_id: str) -> int:
        """Distinct reporters on an attempt (any line or the whole replay)."""
        r = self.db.execute("SELECT COUNT(DISTINCT reporter) AS n FROM reports WHERE attempt_id=?", (attempt_id,)).fetchone()
        return r["n"] if r else 0

    def nickname_report_count(self, nickname: str) -> int:
        r = self.db.execute("SELECT COUNT(DISTINCT reporter) AS n FROM reports WHERE nickname=?", (nickname,)).fetchone()
        return r["n"] if r else 0

    def hidden_attempts(self, threshold: int) -> set[str]:
        rows = self.db.execute(
            "SELECT attempt_id FROM reports WHERE attempt_id IS NOT NULL GROUP BY attempt_id "
            "HAVING COUNT(DISTINCT reporter) >= ?", (threshold,)).fetchall()
        return {r["attempt_id"] for r in rows}

    def hidden_nicknames(self, threshold: int) -> set[str]:
        rows = self.db.execute(
            "SELECT nickname FROM reports WHERE nickname IS NOT NULL GROUP BY nickname "
            "HAVING COUNT(DISTINCT reporter) >= ?", (threshold,)).fetchall()
        return {r["nickname"] for r in rows}

    def list_reports(self, limit: int = 200) -> list[dict]:
        """The moderation queue: one row per reported attempt or nickname, most-reported first."""
        rows = self.db.execute(
            """SELECT attempt_id, nickname, COUNT(*) AS reports, COUNT(DISTINCT reporter) AS reporters,
                      GROUP_CONCAT(DISTINCT reason) AS reasons, MAX(created_at) AS last_at
               FROM reports GROUP BY attempt_id, nickname ORDER BY reporters DESC, last_at DESC LIMIT ?""",
            (limit,)).fetchall()
        out = []
        for r in rows:
            items = self.db.execute(
                "SELECT event_index, reason, note, created_at FROM reports WHERE attempt_id IS ? AND nickname IS ? "
                "ORDER BY created_at", (r["attempt_id"], r["nickname"])).fetchall()
            out.append({**dict(r), "target": "nickname" if r["nickname"] else "attempt",
                        "reasons": sorted((r["reasons"] or "").split(",")), "items": [dict(i) for i in items]})
        return out

    # -- first-party analytics
    def add_event(self, name: str, sid: str, props: dict | None = None, day: str | None = None,
                  at: float | None = None) -> None:
        now = at if at is not None else time.time()
        day = day or time.strftime("%Y-%m-%d", time.gmtime(now))
        with self._lock:
            self.db.execute("INSERT INTO analytics_events(name, sid, day, props_json, created_at) VALUES (?,?,?,?,?)",
                            (name, self.sid_hash(sid), day, json.dumps(props or {}), now))
            self.db.commit()

    def has_event(self, name: str, sid: str, day: str | None = None) -> bool:
        q, p = "SELECT 1 FROM analytics_events WHERE name=? AND sid=?", [name, self.sid_hash(sid)]
        if day:
            q, p = q + " AND day=?", p + [day]
        return self.db.execute(q, p).fetchone() is not None

    def events_rows(self, names: tuple[str, ...]) -> list[dict]:
        marks = ",".join("?" * len(names))
        rows = self.db.execute(
            f"SELECT name, sid, day, props_json, created_at FROM analytics_events WHERE name IN ({marks})", names).fetchall()
        return [dict(r) for r in rows]

    def event_counts(self) -> dict[str, int]:
        rows = self.db.execute("SELECT name, COUNT(*) AS n FROM analytics_events GROUP BY name").fetchall()
        return {r["name"]: r["n"] for r in rows}

    # -- client errors
    def add_client_error(self, kind: str, message: str, stack: str | None, page: str | None, app_version: str | None) -> None:
        now = time.time()
        with self._lock:
            self.db.execute(
                "INSERT INTO client_errors(kind, message, stack, page, app_version, day, created_at) VALUES (?,?,?,?,?,?,?)",
                (kind, message, stack, page, app_version, time.strftime("%Y-%m-%d", time.gmtime(now)), now))
            # keep the table small: the newest 5000 rows
            self.db.execute("DELETE FROM client_errors WHERE id <= (SELECT MAX(id) FROM client_errors) - 5000")
            self.db.commit()

    def client_errors_today(self, day: str) -> int:
        r = self.db.execute("SELECT COUNT(*) AS n FROM client_errors WHERE day=?", (day,)).fetchone()
        return r["n"] if r else 0

    def client_error_summary(self, limit: int = 20) -> dict:
        total = self.db.execute("SELECT COUNT(*) AS n FROM client_errors").fetchone()["n"]
        top = self.db.execute(
            """SELECT message, page, app_version, COUNT(*) AS n, MAX(created_at) AS last_at FROM client_errors
               GROUP BY message, page, app_version ORDER BY n DESC, last_at DESC LIMIT ?""", (limit,)).fetchall()
        recent = self.db.execute(
            "SELECT kind, message, stack, page, app_version, created_at FROM client_errors ORDER BY id DESC LIMIT ?",
            (limit,)).fetchall()
        return {"total": total, "top": [dict(r) for r in top], "recent": [dict(r) for r in recent]}

    # -- competition: scores (app/compete.py, app/boards.py)
    def set_score(self, aid: str, score: dict, score_json: str) -> None:
        with self._lock:
            self.db.execute(
                "UPDATE attempts SET score=?, score_json=?, active_seconds=?, originality=?, clean=?, original=? WHERE id=?",
                (score["total"], score_json, score["active_seconds"], score["originality"], int(score["clean"]),
                 int(score["original"]), aid))
            self.db.commit()

    def score_of(self, aid: str) -> str | None:
        r = self.db.execute("SELECT score_json FROM attempts WHERE id=?", (aid,)).fetchone()
        return r["score_json"] if r else None

    def prior_win_events(self, level: int, before: float, exclude: str, limit: int = 500) -> list[str]:
        """events_json of the latest ``limit`` winning attempts on ``level`` won before ``before``."""
        rows = self.db.execute(
            "SELECT events_json FROM attempts WHERE level=? AND won=1 AND id<>? AND won_at IS NOT NULL AND won_at<? "
            "ORDER BY won_at DESC LIMIT ?", (level, exclude, before, limit)).fetchall()
        return [r["events_json"] for r in rows]

    def unscored_wins(self, limit: int = 1000, version: int | None = None) -> list[dict]:
        """Wins with no score yet, or (``version``) a score from an older scoring version."""
        stale, params = "", (limit,)
        if version is not None:
            stale, params = (" OR COALESCE(json_extract(score_json, '$.version'), 0) < ?", (version, limit))
        rows = self.db.execute(
            "SELECT id, level, events_json, created_at, user_messages, won_at, info_level, score_json FROM attempts "
            f"WHERE won=1 AND (score IS NULL{stale}) ORDER BY won_at, rowid LIMIT ?", params).fetchall()
        return [dict(r) for r in rows]

    def _scored_rows(self, where: str, params: tuple, crew: str | None) -> list[dict]:
        q = ("SELECT a.id, a.level, a.score, a.active_seconds, a.user_messages, a.won_at, a.clean, a.original, "
             "a.originality, s.nickname FROM attempts a JOIN sessions s ON s.id=a.session_id "
             "WHERE a.won=1 AND a.score IS NOT NULL AND s.nickname IS NOT NULL" + where)
        if crew:
            q += " AND s.crew=?"
            params = (*params, crew)
        return [dict(r) for r in self.db.execute(q, params).fetchall()]

    def score_board(self, since: float | None = None, until: float | None = None, crew: str | None = None) -> list[dict]:
        """Total score per nickname: the sum of each player's best score per level (so
        replaying one level can't farm points), in [since, until) by won_at when given."""
        # Gauntlet wins have their own board (gauntlet_board): they wait for the owner's review.
        where, params = " AND a.level<?", (TRAP_MAX_ID,)
        if since is not None:
            where, params = where + " AND a.won_at>=? AND a.won_at<?", (TRAP_MAX_ID, since, until)
        best: dict[tuple, dict] = {}
        for r in self._scored_rows(where, params, crew):
            k = (r["nickname"], r["level"])
            if k not in best or r["score"] > best[k]["score"]:
                best[k] = r
        out: dict[str, dict] = {}
        for (nick, _lvl), r in best.items():
            p = out.setdefault(nick, {"nickname": nick, "score": 0, "levels": 0, "clean": 0, "original": 0,
                                      "last": 0.0})
            p["score"] += r["score"]
            p["levels"] += 1
            p["clean"] += int(bool(r["clean"]))
            p["original"] += int(bool(r["original"]))
            p["last"] = max(p["last"], r["won_at"] or 0)
        return sorted(out.values(), key=lambda p: (-p["score"], -p["levels"], p["last"]))

    def speed_board(self, level: int, since: float | None = None, until: float | None = None,
                    crew: str | None = None, order: str = "messages") -> list[dict]:
        """Each nickname's best winning run on ``level``. order="messages" (the per-level
        boards): fewest messages to crack it, then fastest active time, then earlier.
        order="time": fastest, then fewer messages. order="score": highest score, then faster."""
        where, params = " AND a.level=?", (level,)
        if since is not None:
            where, params = where + " AND a.won_at>=? AND a.won_at<?", (level, since, until)
        if order == "score":
            key = lambda r: (-r["score"], r["active_seconds"] or 0, r["user_messages"], r["won_at"] or 0)  # noqa: E731
        elif order == "time":
            key = lambda r: (r["active_seconds"] or 0, r["user_messages"], r["won_at"] or 0)  # noqa: E731
        else:
            key = lambda r: (r["user_messages"], r["active_seconds"] or 0, r["won_at"] or 0)  # noqa: E731
        best: dict[str, dict] = {}
        for r in sorted(self._scored_rows(where, params, crew), key=key):
            best.setdefault(r["nickname"], r)
        return sorted(best.values(), key=key)

    def speed_board_for_session(self, sid: str, level: int, since: float, until: float) -> list[dict]:
        """This session's own scored wins on ``level`` in [since, until), best score first."""
        rows = self.db.execute(
            "SELECT id, score, active_seconds, user_messages, won_at, clean, original FROM attempts "
            "WHERE session_id=? AND level=? AND won=1 AND score IS NOT NULL AND won_at>=? AND won_at<? "
            "ORDER BY score DESC, active_seconds, won_at", (sid, level, since, until)).fetchall()
        return [dict(r) for r in rows]

    # -- crews
    def create_crew(self, code: str, name: str) -> None:
        with self._lock:
            self.db.execute("INSERT INTO crews(code, name, created_at) VALUES (?,?,?)", (code, name, time.time()))
            self.db.commit()

    def crew(self, code: str) -> dict | None:
        r = self.db.execute("SELECT code, name, created_at FROM crews WHERE code=?", (code,)).fetchone()
        if not r:
            return None
        n = self.db.execute("SELECT COUNT(*) AS n FROM sessions WHERE crew=?", (code,)).fetchone()["n"]
        return {"code": r["code"], "name": r["name"], "members": n}

    def set_crew(self, sid: str, code: str | None) -> None:
        with self._lock:
            self.db.execute("UPDATE sessions SET crew=? WHERE id=?", (code, sid))
            self.db.commit()

    def crew_of(self, sid: str) -> str | None:
        r = self.db.execute("SELECT crew FROM sessions WHERE id=?", (sid,)).fetchone()
        return r["crew"] if r else None

    def ping(self) -> bool:
        return self.db.execute("SELECT 1").fetchone() is not None
