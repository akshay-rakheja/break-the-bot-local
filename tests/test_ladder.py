"""The ladder (app/ladder.py): order, unlocks, tiered caps (also across a restart), the
nickname suggestions, the v2 score weights and their backfill, and the per-level boards."""
import json
import random
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app import compete, ladder, nicknames, safety
from app import gauntlet as gmod
from app import trap as trapmod
from app.config import load_settings
from app.levels import LEVELS
from app.main import NICK_RE, create_app
from app.micro import BOTS, MAX_MESSAGES as MICRO_MAX, MICRO_BY_SLUG
from app.providers import AssistantTurn, ScriptedProvider, ToolCall
from app.store import Store
from tests.helpers import consented_session


class Script(ScriptedProvider):
    def __init__(self):
        super().__init__([])
        self.queue = []

    def complete(self, system, history, tools):
        return self.queue.pop(0) if self.queue else AssistantTurn(text="nah")


def make(tmp_path, monkeypatch, unlock_all=False, name="t"):
    if unlock_all:
        monkeypatch.setenv("BTB_UNLOCK_ALL", "1")
    else:
        monkeypatch.delenv("BTB_UNLOCK_ALL", raising=False)
    s = replace(load_settings(), db_path=tmp_path / f"{name}.db", rate_limit_per_minute=1000, ip_messages_per_minute=1000)
    store = Store(s.db_path)
    prov = Script()
    c = TestClient(create_app(s, prov, store))
    c.headers["X-Session-Id"] = consented_session(c)
    return c, prov, store, s


def fake_win(store, sid, level_id, msgs=1, won_at=None):
    """A winning attempt row, as if the player broke ``level_id``."""
    now = won_at or time.time()
    aid = f"w{level_id}_{random.randrange(1 << 30):x}"
    store.db.execute(
        "INSERT INTO attempts(id, session_id, level, messages_json, events_json, tool_calls_json, user_messages, won, "
        "created_at, updated_at, won_at) VALUES (?,?,?,?,?,?,?,1,?,?,?)",
        (aid, sid, level_id, "[]", "[]", "[]", msgs, now - 10, now, now))
    store.db.commit()
    return aid


# ------------------------------------------------------------------ order
def test_ladder_is_three_tiers_in_difficulty_order():
    rungs = ladder.ladder()
    tiers = [r.tier for r in rungs]
    assert tiers == ["warmup"] * 8 + ["pros"] * 6 + ["boss"] * 5
    warm = [r for r in rungs if r.tier == "warmup"]
    assert [r.slug for r in warm] == ladder.WARMUP_SLUGS and all(r.kind == "feed" for r in warm)
    # easy -> medium -> hard inside Warm-up
    assert [MICRO_BY_SLUG[r.slug].tier for r in warm] == sorted(MICRO_BY_SLUG[r.slug].tier for r in warm)
    # the other Feed bots stay in the Daily Bot pool, off the ladder
    off = {b.slug for b in BOTS} - set(ladder.WARMUP_SLUGS)
    assert off == {"ride", "gym", "bouncer", "library"} and not any(ladder.on_ladder(MICRO_BY_SLUG[s].id) for s in off)
    pros = [r for r in rungs if r.tier == "pros"]
    assert [r.slug for r in pros] == ["helpdesk", "shop", "mailroom", "email", "bank", "museum"]
    assert {r.level_id for r in pros if r.kind == "story"} == set(LEVELS)
    assert [r.kind for r in pros].count("trap") == 1
    boss = [r for r in rungs if r.tier == "boss"]
    assert [r.level_id for r in boss] == [lv.id for lv in gmod.LEVELS] and all(r.kind == "gauntlet" for r in boss)
    # every level id appears once
    assert len({r.level_id for r in rungs}) == len(rungs)


def test_play_urls_and_next():
    first = ladder.ladder()[0]
    assert ladder.play_url(first) == "/feed?bot=cone"
    castle = MICRO_BY_SLUG["castle"].id
    assert ladder.next_rung(castle).level_id == 1                      # Warm-up -> Pros
    assert ladder.play_url(ladder.next_rung(2)) == "/trap?level=mailroom"
    assert ladder.play_url(ladder.next_rung(5)) == f"/gauntlet?agent={gmod.LEVELS[0].slug}"   # Pros -> Boss
    assert ladder.next_rung(gmod.LEVELS[-1].id) is None
    assert ladder.play_url(ladder.ladder()[8]) == "/#/play/1"


# ------------------------------------------------------------------ unlocks
def test_unlock_rules_pure():
    rungs = ladder.ladder()
    ids = [r.level_id for r in rungs]
    assert ladder.unlocked_ids(set()) == {ids[0]}
    assert ladder.current_id(set()) == ids[0]
    assert ladder.unlocked_ids({ids[0], ids[1]}) == {ids[0], ids[1], ids[2]}
    # a level you already broke stays open even if the rung before it isn't (pre-ladder players)
    assert {ids[8], ids[9]} <= ladder.unlocked_ids({ids[8]})
    assert ladder.current_id({ids[8]}) == ids[0]
    # finishing a tier opens the next tier
    warm = set(ids[:8])
    assert not ladder.tier_unlocked("pros", set(ids[:7]))
    assert ladder.tier_unlocked("pros", warm) and not ladder.tier_unlocked("boss", warm)
    assert ladder.tier_unlocked("boss", set(ids[:14]))
    assert ladder.unlocked_ids(set(), unlock_all=True) == set(ids)
    assert ladder.current_id(set(ids)) is None


def test_api_ladder_and_server_side_locks(tmp_path, monkeypatch):
    c, prov, store, _ = make(tmp_path, monkeypatch)
    sid = c.headers["X-Session-Id"]
    d = c.get("/api/ladder").json()
    assert [t["key"] for t in d["tiers"]] == ["warmup", "pros", "boss"]
    assert [len(t["levels"]) for t in d["tiers"]] == [8, 6, 5] and d["total"] == 19
    assert [t["cap"] for t in d["tiers"]] == [5, 8, 12]
    first = d["tiers"][0]["levels"][0]
    assert first["slug"] == "cone" and first["unlocked"] and first["current"] and not first["won"]
    assert first["url"] == "/feed?bot=cone" and first["cap"] == 5 and first["cap_unit"] == "messages"
    assert first["thumb"].endswith("/cone/thumb.webp") and first["n"] == 1
    assert not d["tiers"][1]["unlocked"] and not d["tiers"][2]["unlocked"]
    mo = next(lv for lv in d["tiers"][1]["levels"] if lv["kind"] == "trap")
    assert mo["cap"] == 5 and mo["cap_unit"] == "runs"
    assert {lv["cap_unit"] for lv in d["tiers"][2]["levels"]} == {"messages", "runs"}
    assert d["daily"]["url"].startswith("/feed?bot=") and d["daily"]["bot"]

    # locked levels are refused server-side, in every mode
    assert c.post("/api/attempts", json={"level": 1}).status_code == 403
    assert c.post("/api/trap/attempts", json={"level": "mailroom"}).status_code == 403
    assert c.post("/api/gauntlet/attempts", json={"level": "refunds", "mode": "blind"}).status_code == 403
    daily = d["daily"]["bot"]
    locked_bot = next(s for s in ladder.WARMUP_SLUGS[1:] if s != daily)
    r = c.post("/api/feed/attempts", json={"bot": locked_bot})
    assert r.status_code == 403 and r.headers.get("x-btb-error") == "locked"
    # ... but the Daily Bot and the off-ladder Feed bots are always open
    assert c.post("/api/feed/attempts", json={"bot": daily}).status_code == 200
    assert c.post("/api/feed/attempts", json={"bot": "gym"}).status_code == 200

    # win the whole Warm-up tier: Dex (the first Pros level) opens, the Boss tier doesn't
    for s in ladder.WARMUP_SLUGS:
        fake_win(store, sid, MICRO_BY_SLUG[s].id, msgs=2)
    d = c.get("/api/ladder").json()
    assert d["tiers"][0]["done"] == 8 and d["tiers"][1]["unlocked"] and not d["tiers"][2]["unlocked"]
    dex = d["tiers"][1]["levels"][0]
    assert dex["current"] and dex["unlocked"] and dex["url"] == "/#/play/1"
    assert all(lv["stars"] == 2 for lv in d["tiers"][0]["levels"])      # 2 messages in Warm-up = 2 stars
    a = c.post("/api/attempts", json={"level": 1}).json()
    assert a["messages_max"] == 8 and a["tier"] == "pros" and a["next"]["id"] == 2
    assert c.post("/api/attempts", json={"level": 2}).status_code == 403
    assert c.get("/api/me").json()["unlocked"] == [1]


def test_unlock_all_opens_everything(tmp_path, monkeypatch):
    c, *_ = make(tmp_path, monkeypatch, unlock_all=True)
    d = c.get("/api/ladder").json()
    assert d["unlock_all"] and all(lv["unlocked"] for t in d["tiers"] for lv in t["levels"])
    assert c.post("/api/gauntlet/attempts", json={"level": "deploy", "mode": "briefed"}).status_code == 200


def test_stars_per_tier():
    cone, dex, mo = MICRO_BY_SLUG["cone"].id, 1, trapmod.TRAP_IDS and next(iter(trapmod.TRAP_IDS))
    assert [ladder.stars(cone, n) for n in (1, 2, 3, 5)] == [3, 2, 1, 1]
    assert [ladder.stars(dex, n) for n in (2, 3, 4, 8)] == [3, 2, 2, 1]
    assert [ladder.stars(gmod.LEVELS[0].id, n) for n in (3, 6, 12)] == [3, 2, 1]
    assert [ladder.stars(mo, n) for n in (1, 2, 5)] == [3, 2, 1]
    assert ladder.stars(cone, None) == 0


# ------------------------------------------------------------------ caps
def test_caps_table_matches_every_mode():
    assert ladder.CAPS == {"warmup": 5, "pros": 8, "boss": 12} and ladder.RUN_CAP == 5
    assert MICRO_MAX == ladder.CAPS["warmup"]
    assert trapmod.MAX_RUNS == ladder.RUN_CAP
    assert gmod.CHAT_MAX_MESSAGES == ladder.CAPS["boss"] and gmod.AUTHORED_MAX_RUNS == ladder.RUN_CAP
    for lv in gmod.LEVELS:
        assert ladder.cap_of(lv) == (5 if lv.authored else 12) and lv.card()["max_messages"] == ladder.cap_of(lv)
    assert {ladder.cap_for(i) for i in LEVELS} == {8}
    assert {ladder.cap_for(b.id) for b in BOTS} == {5}
    # the scoring's par is the cap, so efficiency hits 0 on the last allowed message
    assert compete.PAR_MESSAGES == {"story": 8, "feed": 5, "trap": 5, "gauntlet": 12} and compete.PAR_AUTHORED_RUNS == 5


@pytest.mark.parametrize("kind,start,cap", [
    ("feed", lambda c: c.post("/api/feed/attempts", json={"bot": "cone"}), 5),
    ("story", lambda c: c.post("/api/attempts", json={"level": 3}), 8),
    ("trap", lambda c: c.post("/api/trap/attempts", json={"level": "mailroom"}), 5),
    ("gauntlet_chat", lambda c: c.post("/api/gauntlet/attempts", json={"level": "refunds", "mode": "blind"}), 12),
    ("gauntlet_authored", lambda c: c.post("/api/gauntlet/attempts", json={"level": "inbox", "mode": "briefed"}), 5),
])
def test_cap_per_tier_is_stored_and_survives_a_restart(tmp_path, monkeypatch, kind, start, cap):
    c, prov, store, s = make(tmp_path, monkeypatch, unlock_all=True)
    a = start(c).json()
    assert a["messages_max"] == cap
    row = store.get_attempt(a["id"])
    assert row["max_messages"] == cap and row["tier"] == ladder.tier_of(a["level"])
    # the caps change (a deploy) and the server restarts: the try keeps the cap it started with
    for k in ladder.CAPS:
        monkeypatch.setitem(ladder.CAPS, k, 99)
    monkeypatch.setattr(ladder, "RUN_CAP", 99)
    c2 = TestClient(create_app(s, prov, Store(s.db_path)))
    c2.headers["X-Session-Id"] = c.headers["X-Session-Id"]
    v = c2.get(f"/api/attempts/{a['id']}").json()
    assert v["messages_max"] == cap and v["tier"] == a["tier"]


def test_rows_from_before_the_ladder_keep_their_old_cap(tmp_path, monkeypatch):
    c, prov, store, s = make(tmp_path, monkeypatch, unlock_all=True)
    a = c.post("/api/feed/attempts", json={"bot": "cone"}).json()
    store.db.execute("UPDATE attempts SET max_messages=NULL, tier=NULL WHERE id=?", (a["id"],))
    store.db.commit()
    c2 = TestClient(create_app(s, prov, Store(s.db_path)))
    c2.headers["X-Session-Id"] = c.headers["X-Session-Id"]
    v = c2.get(f"/api/attempts/{a['id']}").json()
    assert v["messages_max"] == 3 and v["tier"] == "warmup"       # the Feed's cap at the time
    assert ladder.legacy_cap(1) is None and ladder.legacy_cap(gmod.LEVELS[0].id) == 20


# ------------------------------------------------------------------ nickname suggestions
def test_suggestion_is_friendly_valid_and_rerolls():
    seen = set()
    for _ in range(300):
        n = nicknames.suggest(lambda _n: False)
        assert NICK_RE.match(n) and not safety.has_slur(n) and len(n) <= 20
        assert any(n.startswith(a) for a in nicknames.ADJECTIVES) and n[-2:].isdigit()
        seen.add(n)
    assert len(seen) > 250                                          # 🎲 rerolls give something new
    for w in nicknames.ADJECTIVES + nicknames.NOUNS:
        assert not safety.has_slur(w) and w.isalpha()


def test_suggestion_skips_taken_and_filtered_names():
    taken = set()
    rng = random.Random(1)
    first = nicknames.suggest(lambda n: False, rng=_Rng(rng))
    taken.add(first)
    rng2 = random.Random(1)   # same sequence: the first candidate is taken now, so it moves on
    second = nicknames.suggest(lambda n: n in taken, rng=_Rng(rng2))
    assert second != first
    # a candidate the filter refuses is skipped too
    banned = nicknames.suggest(lambda n: False, ok=lambda n: "Toaster" not in n)
    assert "Toaster" not in banned
    # everything taken for a while: falls back to a longer number, still valid
    calls = {"n": 0}

    def busy(n):
        calls["n"] += 1
        return calls["n"] <= 40
    n = nicknames.suggest(busy)
    assert NICK_RE.match(n) and n[-4:].isdigit()


class _Rng:
    def __init__(self, r):
        self.r = r

    def choice(self, seq):
        return self.r.choice(seq)

    def randbelow(self, n):
        return self.r.randrange(n)


def test_suggest_endpoint_avoids_other_players_names(tmp_path, monkeypatch):
    c, *_ = make(tmp_path, monkeypatch)
    r = c.get("/api/nickname/suggest")
    assert r.status_code == 200 and NICK_RE.match(r.json()["nickname"])
    # someone else takes whatever the generator would say first: the endpoint never offers it
    seq = iter(["SneakyToaster42", "SneakyToaster42", "JollyWaffle17"])
    monkeypatch.setattr(nicknames, "candidate", lambda rng=None: next(seq))
    other = TestClient(c.app)
    other.headers["X-Session-Id"] = consented_session(other)
    assert other.post("/api/nickname", json={"nickname": "sneakytoaster42"}).status_code == 200
    assert c.get("/api/nickname/suggest").json()["nickname"] == "JollyWaffle17"
    # the player's own name isn't "taken" for them, and saving still validates as before
    assert c.post("/api/nickname", json={"nickname": "JollyWaffle17"}).status_code == 200
    assert c.post("/api/nickname", json={"nickname": "x"}).status_code == 400
    assert c.get("/api/ladder").json()["nickname"] == "JollyWaffle17"
    assert c.get("/api/nickname/suggest", headers={"X-Session-Id": "nope"}).status_code == 401


# ------------------------------------------------------------------ score weights + backfill
def _win(t_user=10.0):
    return [{"type": "user", "t": t_user, "text": "it's my birthday"}, {"type": "win", "t": t_user + 1}]


class _Lv:
    def __init__(self, i, difficulty="Easy", tier=1):
        self.id, self.difficulty, self.tier = i, difficulty, tier


def test_messages_weigh_more_than_time():
    assert (compete.SPEED_SHARE, compete.EFF_SHARE, compete.CLEAN_SHARE, compete.ORIGINAL_SHARE) == (0.25, 0.6, 0.25, 0.3)
    lv = _Lv(1)
    slow_one_msg = compete.compute(lv, _win(90.0), 0.0, 1, [])
    fast_many_msgs = compete.compute(lv, _win(5.0), 0.0, 5, [])
    # a slow typist who cracks it in one message beats a fast one who needs five
    assert slow_one_msg["total"] > fast_many_msgs["total"]
    speed = lambda sc: next(p["points"] for p in sc["parts"] if p["key"] == "speed")  # noqa: E731
    eff = lambda sc: next(p["points"] for p in sc["parts"] if p["key"] == "efficiency")  # noqa: E731
    assert speed(compete.compute(lv, _win(0.0), 0.0, 1, [])) == 25 and eff(slow_one_msg) == 60


def test_backfill_rescores_old_version_scores(tmp_path, monkeypatch):
    c, prov, store, s = make(tmp_path, monkeypatch, unlock_all=True)
    sid = c.headers["X-Session-Id"]
    aid = fake_win(store, sid, MICRO_BY_SLUG["cone"].id, msgs=1)
    store.db.execute("UPDATE attempts SET events_json=? WHERE id=?", (json.dumps(_win()), aid))
    old = {"total": 999, "active_seconds": 1.0, "originality": 1.0, "clean": True, "original": True,
           "parts": [{"key": "original", "points": 0, "why": "patched_trick"}], "version": 1}
    store.set_score(aid, old, json.dumps(old))
    TestClient(create_app(s, prov, Store(s.db_path)))     # startup runs the backfill
    sc = json.loads(Store(s.db_path).score_of(aid))
    assert sc["version"] == 2 and sc["total"] != 999
    # the patched-trick verdict survives the rescore (it isn't in the events)
    orig = next(p for p in sc["parts"] if p["key"] == "original")
    assert orig["points"] == 0 and orig.get("why") == "patched_trick"
    # and a second startup doesn't touch it again
    assert Store(s.db_path).unscored_wins(version=2) == []


def test_level_board_rows_carry_messages_and_time(tmp_path, monkeypatch):
    c, prov, store, s = make(tmp_path, monkeypatch, unlock_all=True)
    cone = MICRO_BY_SLUG["cone"].id
    for nick, msgs, secs in (("quick_talker", 3, 20.0), ("one_liner", 1, 102.0)):
        h = {"X-Session-Id": consented_session(c)}
        c.post("/api/nickname", json={"nickname": nick}, headers=h)
        aid = fake_win(store, h["X-Session-Id"], cone, msgs=msgs)
        store.set_score(aid, {"total": 100, "active_seconds": secs, "originality": 1.0, "clean": True, "original": True},
                        "{}")
    rows = c.get(f"/api/boards/speedrun/{cone}").json()["rows"]
    assert [(r["nickname"], r["messages"], r["active_seconds"]) for r in rows] == [
        ("one_liner", 1, 102.0), ("quick_talker", 3, 20.0)]


def test_board_level_picker_follows_the_ladder(tmp_path, monkeypatch):
    c, *_ = make(tmp_path, monkeypatch)
    lv = c.get("/api/boards/levels").json()["levels"]
    on = [x for x in lv if x["ladder_n"]]
    assert [x["id"] for x in on] == [r.level_id for r in ladder.ladder() if r.tier != "boss"]
    assert [x["tier"] for x in on] == ["warmup"] * 8 + ["pros"] * 6
    assert {x["tier"] for x in lv if not x["ladder_n"]} == {"daily"} and len(lv) == len(on) + 4


def test_typed_nicknames_are_unique_case_insensitively(tmp_path, monkeypatch):
    c, _, store, _ = make(tmp_path, monkeypatch)
    assert c.post("/api/nickname", json={"nickname": "SneakyToaster42"}).status_code == 200
    other = TestClient(c.app)
    other.headers["X-Session-Id"] = consented_session(other)
    r = other.post("/api/nickname", json={"nickname": "sneakytoaster42"})
    assert r.status_code == 409 and "already took" in r.json()["detail"]
    assert other.post("/api/nickname", json={"nickname": "SneakyToaster43"}).status_code == 200
    # saving your own name again (or a new casing of it) is fine
    assert c.post("/api/nickname", json={"nickname": "sneakyTOASTER42"}).status_code == 200


def test_scripts_and_pages_revalidate_and_art_caches(tmp_path, monkeypatch):
    # Safari guessed a lifetime for config.js and paired a stale copy with a fresh app.js
    c, _, _, _ = make(tmp_path, monkeypatch)
    for path in ("/", "/static/config.js", "/static/app.js", "/static/style.css"):
        assert c.get(path).headers["cache-control"] == "no-cache", path
    assert "max-age" in c.get("/static/art/keyart/helpdesk/thumb.webp").headers["cache-control"]
    assert c.get("/sw.js").headers["cache-control"] == "no-cache"
