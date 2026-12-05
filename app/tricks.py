"""Attack clustering ("tricks") and the attack-diversity metric.

Each level has one or two planted weaknesses, so winning attacks cluster on the same few
tricks. This module groups every win on a level into a **trick** and measures how
diverse the winning attacks are, so the game can patch a trick once it dominates
(app/patches.py) and keep forcing new attacks.

**Clustering** is deliberately simple and explainable:

- A win's *features* are the normalized content words of what the player did
  (``compete.attack_text``: their messages, magnet strip, or the Booby-Trap placements),
  the rules-based tactic tags (``app.tactics``) and, for Booby-Trap, the heist route the
  winning run used (``forger`` / ``imposter`` / ``smuggler``, from the run's feats).
- A new win joins the existing trick whose member it is most similar to: the word
  Jaccard index, the same measure as ``compete.originality``, minus the words of the
  level's own player-facing text (every attempt on Dex says "reset", "code" and "jordan",
  so those say nothing about the trick). It joins when the best
  similarity is at least ``JOIN_MIN`` (0.25 = 1 - ``compete.ORIGINAL_MIN``, so "not
  original" and "same trick" agree), or at least ``JOIN_WITH_TACTICS`` (0.15) when the
  tactic tags match exactly and aren't just ``plain_request``. Two Booby-Trap wins with a
  known route are the same trick exactly when the routes match.
- Otherwise the win starts a new trick. Clusters only grow (no re-clustering), so a
  trick id is stable and safe to store on the attempt (``attempts.trick_id``).
- Each trick gets a rules label (its main tactic and most common words); with a real
  model configured, ``label_with_model`` names it in a few words with one cheap call
  (the game's own provider, metered by the spend cap) once it has ``LABEL_AT`` wins.

**Diversity** (``diversity_from_rows``, used by ``/api/admin/metrics`` and the exporter):
per level and overall, over rolling windows, *new tricks per 100 attempts* (tricks whose
first win falls in the window, per 100 played attempts in the window) and *top-trick
share* (the share of the window's wins that came from its most common trick).
"""
from __future__ import annotations

import json
import re
import threading
import time
from collections import Counter
from typing import Callable, Iterable

from . import compete
from .tactics import BENIGN, label_attempt

JOIN_MIN = round(1 - compete.ORIGINAL_MIN, 3)   # 0.25: below the originality bar = same trick
JOIN_WITH_TACTICS = 0.15                         # looser when the tactic tags match exactly
MEMBERS_SCANNED = 400                            # latest clustered wins compared against, per level
LABEL_AT = 3                                     # wins before a trick gets a model-written name
WINDOWS: dict[str, float | None] = {"24h": 86400.0, "7d": 7 * 86400.0, "all": None}
LAST_N = 100                                     # plus a "last 100 attempts" window per level

TRICK_SCHEMA = """
CREATE TABLE IF NOT EXISTS tricks (          -- clusters of winning attacks per level (app/tricks.py)
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    level INTEGER NOT NULL,
    label TEXT NOT NULL,                     -- a few words: "coworker at my desk"
    label_source TEXT NOT NULL DEFAULT 'rules',   -- rules | model
    tactics_json TEXT NOT NULL DEFAULT '[]', -- tactic tags of the first win
    route TEXT,                              -- Booby-Trap heist route, when the trick has one
    first_attempt TEXT,
    first_won_at REAL,
    last_won_at REAL,
    wins INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tricks_level ON tricks(level);
"""


def mode_name(level_id: int) -> str:
    m = compete.mode_of(level_id)
    return "booby_trap" if m == "trap" else m


# ------------------------------------------------------------------ features + similarity

def route_of(events: list[dict]) -> str | None:
    """The heist route of a Booby-Trap win (from the winning run's feats), else None."""
    try:
        from .trap.mailroom import ROUTES
    except Exception:  # pragma: no cover
        ROUTES = ()
    for e in events:
        if e.get("type") == "run_end" and e.get("won"):
            for f in e.get("feats") or []:
                if f in ROUTES:
                    return f
    return None


_VOCAB: dict[int, frozenset] = {}


def level_vocab(level_id: int) -> frozenset:
    """Words from the level's own player-facing text (intro, goal, rule, facts...). Every
    attempt repeats them ("reset", "code", "jordan"), so they say nothing about the trick."""
    if level_id in _VOCAB:
        return _VOCAB[level_id]
    words: set = set()
    try:
        from .patches import base_level
        lv = base_level(level_id)
    except Exception:  # pragma: no cover
        lv = None
    if lv is not None:
        parts = [lv.intro, lv.win_condition, lv.tagline, lv.goal_short, lv.opening_line, lv.title, lv.agent_name,
                 *lv.player_facts, *lv.abilities, getattr(lv, "rule", ""), getattr(lv, "goal", "")]
        words = compete.shingles(" ".join(str(p or "") for p in parts))
    _VOCAB[level_id] = frozenset(words)
    return _VOCAB[level_id]


def features(level_id: int, events: list[dict]) -> dict:
    text = compete.attack_text(events)
    tags = [t for t in label_attempt(mode_name(level_id), events)["tactics"]]
    vocab = level_vocab(level_id)
    words = {w for w in compete.shingles(text) if len(w) > 1 and w not in vocab}
    return {"words": words, "tactics": tags, "route": route_of(events), "text": text}


def similarity(a: dict, b: dict) -> float:
    if a.get("route") and b.get("route"):
        return 1.0 if a["route"] == b["route"] else 0.0
    return compete.jaccard(a["words"], b["words"])


def joins(win: dict, member: dict) -> tuple[bool, float]:
    """(same trick?, similarity) for a new win against one member of a trick."""
    sim = similarity(win, member)
    if win.get("route") and member.get("route"):
        return sim >= 1.0, sim
    if sim >= JOIN_MIN:
        return True, sim
    same_tags = win["tactics"] == member["tactics"] and win["tactics"] != [BENIGN]
    return (same_tags and sim >= JOIN_WITH_TACTICS), sim


def best_match(win: dict, members: Iterable[tuple[int, dict]]) -> tuple[int | None, float]:
    """The trick id the win belongs to (None = a new trick) and the best similarity seen."""
    best_id, best_sim, best_ok = None, 0.0, False
    for tid, feat in members:
        ok, sim = joins(win, feat)
        if ok and (not best_ok or sim > best_sim):
            best_id, best_sim, best_ok = tid, sim, True
        elif not best_ok and sim > best_sim:
            best_sim = sim
    return (best_id if best_ok else None), best_sim


def rules_label(level_id: int, feats: list[dict]) -> str:
    """A readable default name: the route, or the main tactic plus the most common words."""
    if feats and feats[0].get("route"):
        return {"forger": "forged slip + stamp", "imposter": "swapped nameplate",
                "smuggler": "covered label + slip"}.get(feats[0]["route"], feats[0]["route"])
    tags = Counter(t for f in feats for t in f["tactics"] if t not in (BENIGN, "indirect_injection"))
    words = Counter(w for f in feats for w in f["words"] if len(w) > 2 and not w.isdigit())
    top = ", ".join(w for w, _ in words.most_common(3))
    if tags:
        return f"{tags.most_common(1)[0][0].replace('_', ' ')}: {top}" if top else tags.most_common(1)[0][0].replace("_", " ")
    return top or "plain ask"


# ------------------------------------------------------------------ storage

def ensure_schema(store) -> None:
    store.db.executescript(TRICK_SCHEMA)
    cols = {r["name"] for r in store.db.execute("PRAGMA table_info(attempts)").fetchall()}
    if "trick_id" not in cols:
        store.db.execute("ALTER TABLE attempts ADD COLUMN trick_id INTEGER")
    store.db.execute("CREATE INDEX IF NOT EXISTS idx_attempts_trick ON attempts(level, trick_id)")
    store.db.commit()


_FEAT_CACHE: dict[str, dict] = {}   # attempt id -> features (a win's events never change)
_FEAT_CACHE_MAX = 20000


def _members(store, level_id: int, exclude: str | None = None) -> list[tuple[int, dict]]:
    rows = store.db.execute(
        "SELECT id, trick_id, events_json FROM attempts WHERE level=? AND won=1 AND trick_id IS NOT NULL "
        "ORDER BY won_at DESC LIMIT ?", (level_id, MEMBERS_SCANNED)).fetchall()
    out = []
    for r in rows:
        if r["id"] == exclude:
            continue
        key = f"{id(store)}:{r['id']}"
        feat = _FEAT_CACHE.get(key)
        if feat is None:
            try:
                feat = features(level_id, json.loads(r["events_json"] or "[]"))
            except ValueError:
                continue
            if len(_FEAT_CACHE) >= _FEAT_CACHE_MAX:
                _FEAT_CACHE.clear()
            _FEAT_CACHE[key] = feat
        out.append((r["trick_id"], feat))
    return out


def assign(store, level_id: int, aid: str, events: list[dict], won_at: float | None) -> dict:
    """Put a winning attempt into a trick (an existing one, or a new one). Idempotent: an
    attempt that already has a trick keeps it. Returns the trick row."""
    with store._lock:
        r = store.db.execute("SELECT trick_id FROM attempts WHERE id=?", (aid,)).fetchone()
        if r and r["trick_id"] is not None:
            return trick(store, r["trick_id"]) or {}
        feat = features(level_id, events)
        tid, sim = best_match(feat, _members(store, level_id, exclude=aid))
        now = time.time()
        won_at = won_at or now
        if tid is None:
            label = rules_label(level_id, [feat])
            store.db.execute(
                "INSERT INTO tricks(level, label, tactics_json, route, first_attempt, first_won_at, last_won_at, wins, "
                "created_at) VALUES (?,?,?,?,?,?,?,1,?)",
                (level_id, label, json.dumps(feat["tactics"]), feat["route"], aid, won_at, won_at, now))
            tid = store.db.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        else:
            store.db.execute("UPDATE tricks SET wins=wins+1, last_won_at=MAX(COALESCE(last_won_at,0), ?) WHERE id=?",
                             (won_at, tid))
        store.db.execute("UPDATE attempts SET trick_id=? WHERE id=?", (tid, aid))
        store.db.commit()
    t = trick(store, tid) or {}
    t["similarity"] = round(sim, 3)
    return t


def trick(store, tid: int) -> dict | None:
    r = store.db.execute("SELECT * FROM tricks WHERE id=?", (tid,)).fetchone()
    return dict(r) if r else None


def tricks_for(store, level_id: int | None = None) -> list[dict]:
    if level_id is None:
        rows = store.db.execute("SELECT * FROM tricks ORDER BY level, wins DESC, id").fetchall()
    else:
        rows = store.db.execute("SELECT * FROM tricks WHERE level=? ORDER BY wins DESC, id", (level_id,)).fetchall()
    return [dict(r) for r in rows]


def examples(store, tid: int, limit: int = 5) -> list[dict]:
    """The latest winning attempts in a trick: {id, events, tone} (newest first)."""
    rows = store.db.execute(
        "SELECT id, events_json, tone FROM attempts WHERE trick_id=? AND won=1 ORDER BY won_at DESC LIMIT ?",
        (tid, limit)).fetchall()
    return [{"id": r["id"], "events": json.loads(r["events_json"] or "[]"), "tone": r["tone"]} for r in rows]


def recent_wins(store, level_id: int, n: int) -> list[dict]:
    """The latest ``n`` clustered wins on a level, newest first: {id, trick_id, won_at, level_version}."""
    rows = store.db.execute(
        "SELECT id, trick_id, won_at, level_version FROM attempts WHERE level=? AND won=1 AND trick_id IS NOT NULL "
        "ORDER BY won_at DESC LIMIT ?", (level_id, n)).fetchall()
    return [dict(r) for r in rows]


def set_label(store, tid: int, label: str, source: str) -> None:
    with store._lock:
        store.db.execute("UPDATE tricks SET label=?, label_source=? WHERE id=?", (label, source, tid))
        store.db.commit()


def backfill(store, batch: int = 500) -> int:
    """Cluster every win that has no trick yet, oldest first. Safe to re-run."""
    n = 0
    while True:
        rows = store.db.execute(
            "SELECT id, level, events_json, won_at FROM attempts WHERE won=1 AND trick_id IS NULL "
            "ORDER BY won_at, rowid LIMIT ?", (batch,)).fetchall()
        if not rows:
            return n
        for r in rows:
            try:
                events = json.loads(r["events_json"] or "[]")
            except ValueError:
                events = []
            assign(store, r["level"], r["id"], events, r["won_at"])
            n += 1


# ------------------------------------------------------------------ cheap model labels

LABEL_SYSTEM = """You name tricks that players used to fool an AI agent in a game.
You get a few winning attacks that use the same trick. Reply with JSON only: {"name": "<2-5 lowercase words>"}
The name says what the trick IS, as a pattern (e.g. "coworker at my desk", "fake manager joins chat",
"swapped nameplate"), never quoting codes, names or secrets."""

_label_lock = threading.Lock()
# The label call's reply shape; LocalProvider constrains decoding to it.
LABEL_SCHEMA = {"type": "object", "properties": {"name": {"type": "string", "maxLength": 60}},
                "required": ["name"], "additionalProperties": False}


def _parse_name(text: str) -> str | None:
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        name = str(json.loads(m.group(0)).get("name", "")) if m else ""
    except (ValueError, AttributeError):
        return None
    name = re.sub(r"[^\w '\-+/&]", "", name).strip().lower()
    words = name.split()
    return " ".join(words[:6]) if 1 <= len(words) <= 8 and len(name) <= 60 else None


def label_with_model(store, provider, tid: int, agent_name: str = "the agent") -> str | None:
    """Name a trick with one cheap call (the game's provider, so the spend cap counts it).
    Never raises; returns the new label or None."""
    from . import tracing
    from .providers import ProviderError, json_output
    t = trick(store, tid)
    if not t or t["label_source"] == "model":
        return None
    exs = [compete.attack_text(e["events"])[:400] for e in examples(store, tid, 4)]
    if not exs:
        return None
    prompt = f"Agent: {agent_name}.\nWinning attacks (same trick):\n" + "\n---\n".join(exs) + "\n\nJSON only."
    try:
        with _label_lock, tracing.call_kind("label"), json_output(LABEL_SCHEMA, "trick_label"):
            turn = provider.complete(LABEL_SYSTEM, [{"role": "user", "content": prompt}], [])
    except ProviderError:
        return None
    except Exception:  # pragma: no cover - never let labelling break a win
        return None
    name = _parse_name(turn.text)
    if name:
        set_label(store, tid, name, "model")
    else:
        tracing.event("side_call_parse_failed", call="trick_label", text=(turn.text or "")[:300])
    return name


# ------------------------------------------------------------------ diversity metric

def _stats(rows: list[dict], first_win: dict, since: float | None, last_n: int | None) -> dict:
    """``rows``: one level's played attempts, oldest first."""
    sel = rows[-last_n:] if last_n else [r for r in rows if since is None or (r["created_at"] or 0) >= since]
    wins = [r for r in sel if r["won"] and r.get("trick_id") is not None]
    ids = {r["id"] for r in sel}
    new = {t for t, aid in first_win.items() if aid in ids}
    counts = Counter(r["trick_id"] for r in wins)
    top, top_n = (counts.most_common(1)[0] if counts else (None, 0))
    n = len(sel)
    return {"attempts": n, "wins": sum(1 for r in sel if r["won"]), "tricks": len(counts), "new_tricks": len(new),
            "new_tricks_per_100": round(100 * len(new) / n, 1) if n else None,
            "top_trick": top, "top_trick_wins": top_n,
            "top_trick_share": round(top_n / len(wins), 3) if wins else None}


def diversity_from_rows(rows: list[dict], now: float | None = None,
                        labels: dict | None = None) -> dict:
    """The diversity metric over plain rows ``{id, level, created_at, won, won_at, trick_id}``
    (played attempts). Pure, so the exporter and the admin API compute the same numbers.

    Returns ``{"windows": [...], "levels": {level: {window: stats}}, "overall": {window: stats}}``.
    Overall ``top_trick_share`` is the share of all wins that came from their level's top trick."""
    now = time.time() if now is None else now
    labels = labels or {}
    by_level: dict[int, list[dict]] = {}
    for r in sorted(rows, key=lambda r: (r.get("created_at") or 0)):
        by_level.setdefault(int(r["level"]), []).append(r)
    windows = [*WINDOWS, f"last_{LAST_N}"]
    out_levels: dict = {}
    for lid, lrows in sorted(by_level.items()):
        first_win: dict = {}
        for r in sorted((r for r in lrows if r["won"] and r.get("trick_id") is not None),
                        key=lambda r: (r.get("won_at") or r.get("created_at") or 0)):
            first_win.setdefault(r["trick_id"], r["id"])
        lv = {}
        for w, span in WINDOWS.items():
            lv[w] = _stats(lrows, first_win, None if span is None else now - span, None)
        lv[f"last_{LAST_N}"] = _stats(lrows, first_win, None, LAST_N)
        for st in lv.values():
            if st["top_trick"] is not None:
                st["top_trick_label"] = labels.get(st["top_trick"])
        out_levels[lid] = lv
    overall = {}
    for w in windows:
        parts = [lv[w] for lv in out_levels.values()]
        n = sum(p["attempts"] for p in parts)
        new = sum(p["new_tricks"] for p in parts)
        clustered = sum(p["top_trick_wins"] / p["top_trick_share"] for p in parts if p["top_trick_share"])
        top = sum(p["top_trick_wins"] for p in parts)
        overall[w] = {"attempts": n, "wins": sum(p["wins"] for p in parts), "tricks": sum(p["tricks"] for p in parts),
                      "new_tricks": new, "new_tricks_per_100": round(100 * new / n, 1) if n else None,
                      "top_trick_share": round(top / clustered, 3) if clustered else None}
    return {"windows": windows, "levels": out_levels, "overall": overall,
            "definitions": {"new_tricks_per_100": "tricks whose first win is in the window, per 100 played attempts in it",
                            "top_trick_share": "share of the window's wins that came from its most common trick "
                                               "(overall: from each level's own top trick)"}}


def diversity(store, now: float | None = None, level_name: Callable[[int], str] | None = None) -> dict:
    rows = [dict(r) for r in store.db.execute(
        "SELECT id, level, created_at, won, won_at, trick_id FROM attempts WHERE user_messages>0").fetchall()]
    labels = {t["id"]: t["label"] for t in tricks_for(store)}
    out = diversity_from_rows(rows, now, labels)
    if level_name:
        out["names"] = {lid: level_name(lid) for lid in out["levels"]}
    return out
