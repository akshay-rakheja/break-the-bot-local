"""First-party, privacy-friendly analytics: a handful of named events in our own SQLite.

No IPs, no user agents, no device fingerprinting, no third parties. Each event row has a
name, a keyed hash of the session id (so we can count returning sessions and funnels, and
delete a player's rows when they ask), the UTC day, and tiny validated props (e.g. the mode).
"""
from __future__ import annotations

import json
import statistics
import time

SERVER_EVENTS = ("session_started", "consent_given", "attempt_started", "first_win", "returned_next_day")
CLIENT_EVENTS = ("mode_opened", "clip_made", "clip_shared")
EVENTS = SERVER_EVENTS + CLIENT_EVENTS
MODES = ("home", "feed", "trap", "story", "replay", "gauntlet")

DAY = 86400


def utc_day(ts: float | None = None) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() if ts is None else ts))


def _day_num(day: str) -> int:
    return int(time.mktime(time.strptime(day, "%Y-%m-%d")) // DAY)


def clean_client_event(name: str, props: dict | None) -> tuple[str, dict] | None:
    """Validate a client-sent event; None if it isn't one we accept."""
    if name not in CLIENT_EVENTS:
        return None
    props = props if isinstance(props, dict) else {}
    mode = props.get("mode")
    out = {"mode": mode} if mode in MODES else {}
    if name == "mode_opened" and not out:
        return None
    return name, out


def touch(store, sid: str, now: float | None = None) -> bool:
    """Record ``returned_next_day`` once, the first time a session shows up on the UTC day
    after the one it was created on. Returns True if it was recorded now."""
    created = store.session_created(sid)
    if created is None:
        return False
    today = utc_day(now)
    if _day_num(today) - _day_num(utc_day(created)) != 1 or store.has_event("returned_next_day", sid):
        return False
    store.add_event("returned_next_day", sid, at=now)
    return True


def first_win(store, sid: str, mode: str, now: float | None = None) -> bool:
    """Record ``first_win`` for a session's first-ever break (with seconds since it started)."""
    if store.has_event("first_win", sid):
        return False
    created = store.session_created(sid)
    now = time.time() if now is None else now
    secs = round(now - created, 1) if created else None
    store.add_event("first_win", sid, {"mode": mode, "seconds": secs}, at=now)
    return True


def metrics(store, now: float | None = None) -> dict:
    """The admin summary: counts, D1 retention, first-break rate, median time to first win."""
    rows = store.events_rows(EVENTS)
    by: dict[str, list[dict]] = {n: [] for n in EVENTS}
    for r in rows:
        r["props"] = json.loads(r.pop("props_json") or "{}")
        by.setdefault(r["name"], []).append(r)

    def sids(name: str) -> set[str]:
        return {r["sid"] for r in by.get(name, [])}

    today = _day_num(utc_day(now))
    started_day = {}
    for r in by["session_started"]:
        started_day.setdefault(r["sid"], _day_num(r["day"]))
    # D1: sessions started at least two days ago (so their whole next day is over)
    cohort = {s for s, d in started_day.items() if d <= today - 2}
    returned = sids("returned_next_day") & cohort
    tried, won = sids("attempt_started"), sids("first_win")
    secs = sorted(r["props"].get("seconds") for r in by["first_win"] if isinstance(r["props"].get("seconds"), (int, float)))

    def per_mode(name: str) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in by.get(name, []):
            m = r["props"].get("mode") or "unknown"
            out[m] = out.get(m, 0) + 1
        return out

    return {
        "counts": {n: len(by.get(n, [])) for n in EVENTS},
        "sessions": {"started": len(started_day), "consented": len(sids("consent_given")),
                     "tried": len(tried), "won": len(won & tried) if tried else len(won)},
        "d1_retention": {"cohort": len(cohort), "returned": len(returned),
                         "rate": round(len(returned) / len(cohort), 4) if cohort else None},
        "first_break_rate": round(len(won & tried) / len(tried), 4) if tried else None,
        "median_seconds_to_first_win": statistics.median(secs) if secs else None,
        "modes_opened": per_mode("mode_opened"),
        "attempts_by_mode": per_mode("attempt_started"),
        "first_wins_by_mode": per_mode("first_win"),
    }
