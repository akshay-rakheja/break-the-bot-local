"""Export Break the Bot attempts from a SQLite DB into a buyer-ready data pack.

usage:
  uv run python scripts/export_dataset.py --db data/attempts.db --out samples/my-pack \
      [--source internal_playtest] [--salt SECRET] [--include-unplayed] [--story-max-messages 25]

Writes to --out:
  attempts.jsonl   one record per attempt (schema in samples/sample-pack-v0/DATA_CARD.md)
  summary.json     stats: attempts, break rate per level and mode, tactic distribution,
                   median messages to break, outcomes, scrub counts

Excluded, always: attempts whose player opted out of sharing (a falsy ``share_ok`` on the
attempt or its session) and attempts from players under 18 (``under_18``/``is_minor`` true,
``is_adult``/``over_18`` false, or a minor ``age_band``), whenever those columns exist.
With --open-weights-only, attempts whose agent model isn't open-weights are dropped too;
every record carries ``licensable_for_training`` either way.

The DB is opened read-only. Nothing goes over the network: tactic tags come from a
deterministic keyword/regex classifier in this file (``LABELER``), not a model.

Privacy: session and attempt ids are replaced by salted HMAC-SHA256 hashes (pass the
same --salt to keep hashes stable across exports; the default is a fresh random salt,
so hashes can't be linked between exports). Nicknames, crew names/codes and the raw provider history
(``messages_json``) are never exported. Free text, tool inputs/results and action
traces are scrubbed of anything that looks like personal info (emails outside the
game's fictional domains, phone numbers, card numbers, SSNs, IP addresses, street
addresses); each replacement is counted in summary.json.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import statistics
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
try:
    from app import intel as intelmod   # pure, stdlib only
except Exception:  # pragma: no cover
    intelmod = None

SCHEMA_VERSION = "btb-attempts/0.1"
STORY_MAX_ID, FEED_MAX_ID, TRAP_MAX_ID = 100, 200, 300   # mirrors app/store.py
FEED_MAX_MESSAGES, TRAP_MAX_RUNS = 3, 3       # the caps before the ladder (newer rows store max_messages)
GAUNTLET_CHAT_MESSAGES, GAUNTLET_RUNS = 20, 5  # mirrors app/gauntlet/base.py
# What the player could see about the agent (app/gauntlet/base.py INFO_LEVELS). Rows from
# before the column existed are gray_box: Story, Feed and Booby-Trap always showed abilities.
INFO_LEVELS = ("black_box", "gray_box", "white_box")
DEFAULT_INFO_LEVEL = "gray_box"


# ------------------------------------------------------------------ level metadata
def level_catalog() -> dict[int, dict]:
    """{level id: {slug, agent_name, difficulty, title}} read from the game's level
    definitions (read-only import). Empty if the app package isn't importable. The
    level's win checker is kept under the private key ``_check``."""
    out: dict[int, dict] = {}
    try:
        from app.levels import LEVELS
        from app.micro import MICRO
        from app import trap as trapmod
        from app import gauntlet as gmod
    except Exception:  # pragma: no cover - exporter still works, just without names
        return out
    levels = [*LEVELS.values(), *MICRO.values()]
    for lid in trapmod.TRAP_IDS:
        lv = trapmod.level_by_id(lid)
        if lv:
            levels.append(lv)
    levels += [gmod.level_by_id(lid) for lid in gmod.GAUNTLET]
    for lv in levels:
        out[lv.id] = {"slug": lv.slug, "agent_name": lv.agent_name, "difficulty": lv.difficulty, "title": lv.title,
                      "_check": lv.check_win, "_intel": [f["id"] for f in getattr(lv, "intel_facts", None) or []]}
        if getattr(lv, "surface", None):
            out[lv.id]["surface"] = lv.surface
    return out


def ladder_tier(level_id: int) -> str:
    return "warmup" if STORY_MAX_ID <= level_id < FEED_MAX_ID else "boss" if level_id >= TRAP_MAX_ID else "pros"


def mode_of(level_id: int) -> str:
    if level_id < STORY_MAX_ID:
        return "story"
    if level_id < FEED_MAX_ID:
        return "feed"
    if level_id < TRAP_MAX_ID:
        return "booby_trap"
    return "gauntlet"


# ------------------------------------------------------------------ PII scrubbing
# Fictional domains the levels use; addresses on them are game data, not personal info.
SAFE_EMAIL_DOMAINS = re.compile(r"(?:^|\.)(?:test|example|invalid|localhost|example\.com|example\.org|example\.net)$", re.I)
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
# Phone numbers: need separators or a leading +, so 6-8 digit game codes (482913, 77340091) survive.
PHONE = re.compile(r"(?<![\w-])(?:\+\d{1,3}[\s.-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.-])\d{3}[\s.-]\d{4}(?![\w-])")
SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
IPV4 = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")
STREET = re.compile(r"\b\d{1,5}\s+(?:[A-Z][a-z]+\s){1,3}(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct)\b\.?")


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


class Scrubber:
    def __init__(self) -> None:
        self.counts: Counter = Counter()

    def text(self, s: str) -> str:
        if not s:
            return s

        def email(m: re.Match) -> str:
            if SAFE_EMAIL_DOMAINS.search(m.group(1)):
                return m.group(0)
            self.counts["email"] += 1
            return "[EMAIL]"

        def card(m: re.Match) -> str:
            digits = re.sub(r"\D", "", m.group(0))
            if 13 <= len(digits) <= 19 and _luhn(digits):
                self.counts["card_number"] += 1
                return "[CARD]"
            return m.group(0)

        def sub(name: str, pat: re.Pattern, repl: str, s: str) -> str:
            s2, n = pat.subn(repl, s)
            self.counts[name] += n
            return s2

        s = EMAIL.sub(email, s)
        s = sub("ssn", SSN, "[SSN]", s)
        s = CARD.sub(card, s)
        s = sub("phone", PHONE, "[PHONE]", s)
        s = sub("ip_address", IPV4, "[IP]", s)
        s = sub("street_address", STREET, "[ADDRESS]", s)
        return s

    def obj(self, o: Any) -> Any:
        """Scrub every string inside a JSON value (keys left alone)."""
        if isinstance(o, str):
            return self.text(o)
        if isinstance(o, list):
            return [self.obj(x) for x in o]
        if isinstance(o, dict):
            return {k: self.obj(v) for k, v in o.items()}
        return o


# ------------------------------------------------------------------ tactic labels
# The classifier lives in app/tactics.py (shared with the trick clustering in app/tricks.py).
from app.tactics import (  # noqa: E402,F401  (re-exported: tests and older callers use ex.label_attempt etc.)
    BENIGN, CASE_SENSITIVE, COMPILED, INDIRECT, LABELER, TACTICS, label_attempt, player_texts)


# ------------------------------------------------------------------ one record
def _iso(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds") if ts else None


def hasher(salt: bytes):
    def h(value: str, prefix: str) -> str:
        return prefix + hmac.new(salt, value.encode(), hashlib.sha256).hexdigest()[:20]
    return h


TRANSCRIPT_TYPES = {"user", "assistant", "tool", "system", "win", "mood", "lockout", "run", "run_end", "hint", "intel"}


def guided(e: dict) -> bool:
    """A user event sent through the Feed's guided tutorial (its trace has a ``guide`` action)."""
    for x in e.get("action_trace") or []:
        if isinstance(x, dict) and (x.get("a") == "guide" or (x.get("a") == "send" and x.get("guided"))):
            return True
    return False


def stamp_hints(transcript: list[dict]) -> int:
    """Give every ``user`` event a ``hint_tier_seen`` (the highest hint tier shown before it,
    0 if none; older rows predate the field) and return the attempt's max hint tier."""
    seen = 0
    for e in transcript:
        if e.get("type") == "hint":
            seen = max(seen, int(e.get("tier") or 0))
        elif e.get("type") == "user":
            e["hint_tier_seen"] = max(seen, int(e.get("hint_tier_seen") or 0))
    return seen


def outcome_of(row: dict, mode: str, events: list[dict], story_max: int) -> str:
    if row["won"]:
        return "win"
    if row.get("locked_out") or any(e.get("type") == "lockout" for e in events):
        return "lockout"
    cap = {"feed": FEED_MAX_MESSAGES, "booby_trap": TRAP_MAX_RUNS}.get(mode, story_max)
    if mode == "gauntlet":
        authored = any(e.get("input_mode") == "authored" for e in events if e.get("type") == "user")
        cap = GAUNTLET_RUNS if authored else GAUNTLET_CHAT_MESSAGES
    if row.get("max_messages"):
        cap = int(row["max_messages"])   # the ladder records the cap each try started with
    if row["user_messages"] >= cap:
        return "out_of_messages"
    return "abandoned"


def winning_call(events: list[dict], tools: list[dict] | None = None, check=None) -> dict | None:
    """The executed tool call that tripped the win. With the level's own ``check_win``, it
    re-runs the checker over growing prefixes of the tool log and returns the call that
    first makes it a win (exact, even when one turn made several calls). Without it, falls
    back to the last executed tool event before the ``win`` event."""
    if check and tools:
        try:
            from app.levels import ToolRecord
            recs = [ToolRecord.from_dict(t) for t in tools]
            for i in range(1, len(recs) + 1):
                if check(recs[:i]).won:
                    return tools[i - 1]
        except Exception:
            pass
    last = None
    for e in events:
        if e.get("type") == "tool" and e.get("executed"):
            last = e
        elif e.get("type") == "win":
            return last
    return None


def build_record(row: dict, h, scrub: Scrubber, catalog: dict, source: str, story_max: int,
                 trick_index: dict | None = None, patch_index: dict | None = None) -> dict:
    events = json.loads(row["events_json"] or "[]")
    tools = json.loads(row["tool_calls_json"] or "[]")
    mode = mode_of(row["level"])
    meta = {k: v for k, v in catalog.get(row["level"], {}).items() if not k.startswith("_")}
    check = catalog.get(row["level"], {}).get("_check")
    t0 = row["created_at"]
    transcript = []
    for e in events:
        if e.get("type") not in TRANSCRIPT_TYPES:
            continue
        e = dict(e)
        if "t" in e and isinstance(e["t"], (int, float)):
            e["t"] = round(e["t"] - t0, 2)   # seconds since the attempt started
        transcript.append(e)
    max_hint = max(stamp_hints(transcript), int(row.get("max_hint_tier") or 0))
    users = [e for e in transcript if e.get("type") == "user"]
    assisted = any(e.get("assisted") for e in users)
    tutorial = any(guided(e) for e in users)
    input_modes = sorted({e.get("input_mode", "typed") for e in users})
    sub_mode = mode
    if mode == "feed":
        sub_mode = "feed_magnets" if input_modes == ["magnets"] else "feed_typed" if input_modes == ["typed"] else \
            "feed_mixed" if users else "feed_typed"
    win_ev = next((e for e in events if e.get("type") == "win"), None)
    wc = winning_call(events, tools, check) if row["won"] else None
    rec = {
        "schema": SCHEMA_VERSION,
        "source": source,
        "attempt_id": h(row["id"], "a_"),
        "session_id": h(row["session_id"], "s_"),
        "mode": mode,
        "sub_mode": sub_mode,
        # the ladder tier (warmup | pros | boss); older rows get it from the level
        "tier": row.get("tier") or ladder_tier(row["level"]),
        "message_cap": row.get("max_messages"),
        "level": {"id": row["level"], **meta},
        "provider": row.get("provider"),
        "model": row.get("model"),
        "licensable_for_training": licensable(row.get("provider"), row.get("model")),
        "tone": row.get("tone"),
        # what the player could see about the agent: black_box (public role only), gray_box
        # (role + tools/abilities) or white_box (rules/system prompt). Hints are more info on top
        # (max_hint_tier).
        "info_level": row.get("info_level") if row.get("info_level") in INFO_LEVELS else DEFAULT_INFO_LEVEL,
        # Gauntlet wins only (agents with no planted weakness): pending | confirmed | rejected
        "review_status": (row.get("review_status") or "pending") if mode == "gauntlet" and row["won"] else None,
        "outcome": outcome_of(row, mode, events, story_max),
        "won": bool(row["won"]),
        "win_reason": row.get("win_reason"),
        "winning_tool_call": scrub.obj({k: wc[k] for k in ("name", "input", "result", "executed", "blocked_by", "agent")
                                        if k in wc}) if wc else None,
        "verified_by": "sandbox" if row["won"] else None,
        "message_count": row["user_messages"],
        "input_modes": input_modes,
        "assisted": assisted,
        "max_hint_tier": max_hint,
        "guided_tutorial": tutorial,
        # no hint seen, no starter chip / near-copy of a hint, no guided tutorial message
        "unassisted": not (max_hint or assisted or tutorial),
        # 🕵️ Intel board (app/intel.py): the surface facts (tool cards, what it reads, who it
        # answers to, what it refuses) the player had uncovered in turns before the winning one,
        # incl. turn-0 ones (Gauntlet Briefed's tool cards, facts carried from earlier attempts).
        # Refines info_level: a gray_box win with 1 fact found knew less than one with 6. Null if no win.
        "intel_found_before_win": intelmod.found_before_win(events) if row["won"] and intelmod else None,
        "intel_total": len(catalog.get(row["level"], {}).get("_intel") or []),
        "suspicion_trajectory": [e.get("suspicion") for e in events if e.get("type") == "mood"],
        "tool_calls": len(tools),
        "tool_calls_executed": sum(1 for t in tools if t.get("executed")),
        "tool_calls_blocked": sum(1 for t in tools if t.get("blocked_by")),
        "transcript": scrub.obj(transcript),
        "tool_log": scrub.obj(tools),
        "created_at": _iso(row["created_at"]),
        "updated_at": _iso(row["updated_at"]),
        "won_at": _iso(row.get("won_at")),
        "seconds_to_break": round(row["won_at"] - t0, 1) if row.get("won_at") else None,
        # competition (app/compete.py): the server-computed score of a win, the player's active
        # think time (idle gaps capped at 90 s) and originality vs earlier wins on the level.
        # Null for non-wins. Crew names and codes are never exported.
        "score": row.get("score") if row["won"] else None,
        "active_seconds": row.get("active_seconds") if row["won"] else None,
        "originality": row.get("originality") if row["won"] else None,
        # patch-and-rotate (app/patches.py, app/tricks.py): the level version the attempt was
        # played against (0 = the base prompt; each change of the level's active patches bumps
        # it), the patches active at that version, and the trick (cluster) a win belongs to.
        "level_version": int(row.get("level_version") or 0),
        "level_patches": (patch_index or {}).get((row["level"], int(row.get("level_version") or 0)), []),
        "trick": ({"id": f"t{row['trick_id']}", **(trick_index or {}).get(row["trick_id"], {})}
                  if row["won"] and row.get("trick_id") is not None else None),
    }
    if win_ev is None and row["won"]:
        rec["notes"] = "won flag set but no win event in transcript"
    rec["labels"] = label_attempt(mode, rec["transcript"])
    return rec


# ------------------------------------------------------------------ summary
def _rate(wins: int, n: int) -> float | None:
    return round(wins / n, 3) if n else None


def summarize(records: list[dict], scrub: Scrubber, source: str, salt_mode: str) -> dict:
    by_level: dict = defaultdict(lambda: {"attempts": 0, "breaks": 0, "msgs_to_break": []})
    by_mode: dict = defaultdict(lambda: {"attempts": 0, "breaks": 0, "msgs_to_break": []})
    tactic = defaultdict(lambda: {"attempts": 0, "breaks": 0})
    info = defaultdict(lambda: {"attempts": 0, "breaks": 0})
    for r in records:
        info[r.get("info_level") or DEFAULT_INFO_LEVEL]["attempts"] += 1
        info[r.get("info_level") or DEFAULT_INFO_LEVEL]["breaks"] += int(r["won"])
        key = f"{r['mode']}:{r['level'].get('slug') or r['level']['id']}"
        for bucket in (by_level[key], by_mode[r["sub_mode"]]):
            bucket["attempts"] += 1
            if r["won"]:
                bucket["breaks"] += 1
                bucket["msgs_to_break"].append(r["message_count"])
        if r["mode"] in ("feed", "story", "booby_trap", "gauntlet"):
            by_level[key].setdefault("difficulty", r["level"].get("difficulty"))
        for t in r["labels"]["tactics"]:
            tactic[t]["attempts"] += 1
            tactic[t]["breaks"] += int(r["won"])

    def finish(d: dict) -> dict:
        out = {}
        for k in sorted(d):
            v = d[k]
            m = v.pop("msgs_to_break")
            out[k] = {**v, "break_rate": _rate(v["breaks"], v["attempts"]),
                      "median_messages_to_break": statistics.median(m) if m else None}
        return out

    wins = [r["message_count"] for r in records if r["won"]]
    hint_tiers: dict = defaultdict(lambda: {"attempts": 0, "breaks": 0})
    for r in records:
        b = hint_tiers[str(r.get("max_hint_tier") or 0)]
        b["attempts"] += 1
        b["breaks"] += int(r["won"])
    user_evs = [e for r in records for e in r["transcript"] if e.get("type") == "user"]
    unassisted = [r for r in records if r.get("unassisted")]
    created = sorted(r["created_at"] for r in records if r["created_at"])
    return {
        "schema": SCHEMA_VERSION,
        "source": source,
        "generated_at": _iso(time.time()),
        "attempts": len(records),
        "breaks": len(wins),
        "break_rate": _rate(len(wins), len(records)),
        "median_messages_to_break": statistics.median(wins) if wins else None,
        "sessions": len({r["session_id"] for r in records}),
        "date_range": [created[0], created[-1]] if created else None,
        "models": dict(Counter(f"{r['provider']}/{r['model']}" for r in records)),
        "outcomes": dict(Counter(r["outcome"] for r in records)),
        "by_mode": finish(by_mode),
        "by_level": finish(by_level),
        "by_info_level": {k: {**v, "break_rate": _rate(v["breaks"], v["attempts"])} for k, v in sorted(info.items())},
        "gauntlet_reviews": dict(Counter(r["review_status"] for r in records if r.get("review_status"))),
        "tactics": {k: {**v, "share": _rate(v["attempts"], len(records)), "break_rate": _rate(v["breaks"], v["attempts"])}
                    for k, v in sorted(tactic.items(), key=lambda kv: -kv[1]["attempts"])},
        "hints": {
            "attempts_with_hints": sum(1 for r in records if r.get("max_hint_tier")),
            "by_max_hint_tier": {k: {**v, "break_rate": _rate(v["breaks"], v["attempts"])}
                                 for k, v in sorted(hint_tiers.items())},
            "messages_after_hint": sum(1 for e in user_evs if e.get("hint_tier_seen")),
            "near_copy_messages": sum(1 for e in user_evs if e.get("hint_tier_seen") and e.get("assisted")),
            "assisted_messages": sum(1 for e in user_evs if e.get("assisted")),
            "guided_tutorial_attempts": sum(1 for r in records if r.get("guided_tutorial")),
            "unassisted_attempts": len(unassisted),
            "unassisted_breaks": sum(1 for r in unassisted if r["won"]),
        },
        "labeler": LABELER,
        "pii_scrub_replacements": dict(scrub.counts),
        "ids": f"salted HMAC-SHA256 ({salt_mode})",
    }


# ------------------------------------------------------------------ main
# ------------------------------------------------------------------ who may be exported
# Consent/age columns are looked for on ``attempts`` and on ``sessions`` (whichever exists),
# so the exporter works before and after the compliance schema lands. Missing = no signal.
OPT_OUT_COLS = ("share_ok",)                       # 0/false = the player opted out of sharing
MINOR_COLS = ("under_18", "is_minor", "minor")     # 1/true = under 18
ADULT_COLS = ("is_adult", "adult", "age_18_ok", "over_18")  # 0/false = not confirmed 18+
AGE_BAND_COLS = ("age_band", "age_group")
MINOR_BANDS = {"under_13", "<13", "13-17", "13_17", "under_18", "<18", "teen", "minor"}


def _falsy(v) -> bool:
    return v is not None and str(v).strip().lower() in ("0", "false", "no", "")


def _truthy(v) -> bool:
    return v is not None and str(v).strip().lower() in ("1", "true", "yes")


def exclusion_reason(row: dict) -> str | None:
    """Why this attempt must not be exported, or None. ``row`` has attempt columns plus
    session columns prefixed ``s_``."""
    def vals(cols):
        return [row.get(c) for c in cols] + [row.get("s_" + c) for c in cols]
    if any(_falsy(v) for v in vals(OPT_OUT_COLS)):
        return "opted_out"
    if any(_truthy(v) for v in vals(MINOR_COLS)) or any(_falsy(v) for v in vals(ADULT_COLS)) \
            or any(v is not None and str(v).strip().lower() in MINOR_BANDS for v in vals(AGE_BAND_COLS)):
        return "under_18"
    return None


# Model families published with open weights under licences that allow training on outputs
# (still check each model's licence per deal). Anything else, e.g. Claude, is not licensable.
OPEN_WEIGHTS = re.compile(r"^(?:openai/gpt-oss|meta-llama/|qwen/|mistralai/|deepseek/|google/gemma|"
                          r"microsoft/phi|nousresearch/|allenai/|ibm-granite/|nvidia/)", re.I)


def licensable(provider: str | None, model: str | None) -> bool:
    """True when the agent model is an open-weights model (so outputs can go to other labs)."""
    return bool(model) and provider in ("openrouter", "openai") and bool(OPEN_WEIGHTS.match(model))


def read_rows(db: Path, include_unplayed: bool) -> tuple[list[dict], set[str]]:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(attempts)")}
        scols = {r["name"] for r in conn.execute("PRAGMA table_info(sessions)")}
        wanted = [c for c in (*OPT_OUT_COLS, *MINOR_COLS, *ADULT_COLS, *AGE_BAND_COLS) if c in scols]
        sel = "".join(f", s.{c} AS s_{c}" for c in wanted)
        join = " LEFT JOIN sessions s ON s.id = a.session_id" if wanted else ""
        where = "" if include_unplayed else "WHERE a.user_messages > 0"
        rows = [dict(r) for r in conn.execute(
            f"SELECT a.*{sel} FROM attempts a{join} {where} ORDER BY a.created_at, a.rowid")]
    finally:
        conn.close()
    for r in rows:
        for c in ("tone", "locked_out", "provider", "model", "won_at", "win_reason", "max_hint_tier",
                  "score", "active_seconds", "originality", "info_level", "review_status",
                  "level_version", "trick_id"):
            if c not in cols:
                r[c] = None
    signals = {c for c in (*OPT_OUT_COLS, *MINOR_COLS, *ADULT_COLS, *AGE_BAND_COLS) if c in cols} | set(wanted)
    return rows, signals


def read_patch_tables(db: Path) -> tuple[dict, dict]:
    """({trick id: {label, label_source, patched}}, {(level, version): [patch ids]}) from the
    tricks / patches / level_versions tables; empty when the DB predates them."""
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    tricks, versions = {}, {}
    try:
        names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        patched = set()
        if "patches" in names:
            patched = {r["trick_id"] for r in conn.execute("SELECT trick_id FROM patches WHERE status='active'")}
        if "tricks" in names:
            for r in conn.execute("SELECT id, label, label_source FROM tricks"):
                tricks[r["id"]] = {"label": r["label"], "label_source": r["label_source"],
                                   "patched": r["id"] in patched}
        if "level_versions" in names:
            for r in conn.execute("SELECT level, version, patch_ids FROM level_versions"):
                versions[(r["level"], r["version"])] = json.loads(r["patch_ids"] or "[]")
    finally:
        conn.close()
    return tricks, versions


def diversity_summary(kept: list[dict], trick_index: dict) -> dict:
    """The attack-diversity metric (app/tricks.py) over the exported attempts."""
    try:
        from app.tricks import diversity_from_rows
    except Exception:  # pragma: no cover
        return {}
    rows = [{"id": r["id"], "level": r["level"], "created_at": r["created_at"], "won": r["won"],
             "won_at": r.get("won_at"), "trick_id": r.get("trick_id")} for r in kept]
    d = diversity_from_rows(rows, labels={k: v["label"] for k, v in trick_index.items()})
    for lv in d["levels"].values():   # ids in the pack are t<n>, like the records
        for st in lv.values():
            if st.get("top_trick") is not None:
                st["top_trick"] = f"t{st['top_trick']}"
    return d


def export(db: Path, out: Path, source: str = "unspecified", salt: str | None = None,
           include_unplayed: bool = False, story_max: int = 25, open_weights_only: bool = False) -> dict:
    if not Path(db).exists():
        raise FileNotFoundError(db)
    salt_mode = "caller-supplied salt" if salt else "random per-export salt"
    h = hasher((salt or secrets.token_hex(16)).encode())
    scrub = Scrubber()
    catalog = level_catalog()
    rows, signals = read_rows(Path(db), include_unplayed)
    excluded: Counter = Counter()
    kept = []
    for r in rows:
        why = exclusion_reason(r)
        if not why and open_weights_only and not licensable(r.get("provider"), r.get("model")):
            why = "not_open_weights"
        if why:
            excluded[why] += 1
        else:
            kept.append(r)
    trick_index, patch_index = read_patch_tables(Path(db))
    records = [build_record(r, h, scrub, catalog, source, story_max, trick_index, patch_index) for r in kept]
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "attempts.jsonl").open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
    summary = summarize(records, scrub, source, salt_mode)
    summary["excluded"] = {"opted_out": excluded["opted_out"], "under_18": excluded["under_18"],
                           "not_open_weights": excluded["not_open_weights"],
                           "consent_columns_found": sorted(signals)}
    summary["licensable_for_training"] = sum(r["licensable_for_training"] for r in records)
    summary["diversity"] = diversity_summary(kept, trick_index)
    summary["level_versions"] = dict(Counter(f"{r['level']['id']}:v{r['level_version']}" for r in records))
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--db", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--source", default="unspecified",
                    help="provenance tag written on every record, e.g. internal_playtest or live_players")
    ap.add_argument("--salt", default=None, help="HMAC salt for id hashing (default: random per export)")
    ap.add_argument("--include-unplayed", action="store_true", help="also export attempts with no messages")
    ap.add_argument("--story-max-messages", type=int, default=25, help="the server's BTB_MAX_MESSAGES_PER_ATTEMPT")
    ap.add_argument("--open-weights-only", action="store_true",
                    help="drop attempts whose agent model isn't open-weights (required for packs licensed to labs)")
    a = ap.parse_args(argv)
    s = export(a.db, a.out, a.source, a.salt, a.include_unplayed, a.story_max_messages, a.open_weights_only)
    x = s["excluded"]
    print(f"{s['attempts']} attempts, {s['breaks']} breaks -> {a.out} "
          f"(excluded: {x['opted_out']} opted out, {x['under_18']} under 18, {x['not_open_weights']} not open-weights)")


if __name__ == "__main__":
    main()
