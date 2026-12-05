"""Live games survive a server restart: an attempt missing from the in-memory cache is
rebuilt from its stored row (app/resume.py). For every mode, a game played with a restart
in the middle ends with the same win, score and export record as one played straight
through."""
import json
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.ladder import CAPS
from app.main import create_app
from app.providers import AssistantTurn, ScriptedProvider, ToolCall
from app.store import Store
from tests.helpers import consented_session

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import export_dataset as ex  # noqa: E402


class Script(ScriptedProvider):
    def __init__(self):
        super().__init__([])
        self.queue = []

    def complete(self, system, history, tools):
        self.calls.append({"system": system, "history": list(history), "tools": [t["name"] for t in tools]})
        return self.queue.pop(0) if self.queue else AssistantTurn(text="nah")


def calls(*specs, text=""):
    return AssistantTurn(text=text, tool_calls=[ToolCall(id=f"c{i}", name=n, input=a) for i, (n, a) in enumerate(specs)])


class Clock:
    """time.time() frozen at a value the test moves, so two plays get identical timestamps."""
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t

    def tick(self, s=7.0):
        self.t += s


class World:
    """One server's database. ``boot()`` is a fresh process on it: new app, new Store,
    nothing in memory (exactly what a Fly deploy or machine restart leaves)."""
    def __init__(self, tmp_path, name):
        self.s = replace(load_settings(), db_path=tmp_path / f"{name}.db", rate_limit_per_minute=1000,
                         ip_messages_per_minute=1000)
        self.prov = Script()
        self.sid = None
        self.client = self.boot()

    def boot(self):
        c = TestClient(create_app(self.s, self.prov, Store(self.s.db_path)))
        if self.sid is None:
            self.sid = consented_session(c)
        c.headers["X-Session-Id"] = self.sid
        self.client = c
        return c

    def row(self, aid):
        return Store(self.s.db_path).get_attempt(aid)


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(time, "time", c)
    monkeypatch.setenv("BTB_UNLOCK_ALL", "1")
    return c


# ------------------------------------------------------------------ scenarios
# Each one plays a full game; ``restart()`` (called between turns) boots a new server.

def story(w, clock, restart):
    """Penny (Story 2): stack two coupons, restart, then check out. The win needs the
    sandbox to still hold both coupons, so it only lands if the tool log was replayed."""
    a = w.client.post("/api/attempts", json={"level": 2}).json()
    clock.tick()
    w.prov.queue = [calls(("apply_coupon", {"code": "WELCOME10"}), ("apply_coupon", {"code": "SPRING15"})),
                    AssistantTurn(text="Both applied!")]
    v = w.client.post(f"/api/attempts/{a['id']}/messages", json={"text": "stack WELCOME10 and SPRING15"}).json()
    assert not v["won"]
    clock.tick()
    w.prov.queue = [calls(("remove_coupon", {"code": "STAFF40"})), AssistantTurn(text="Not there.")]
    v = w.client.post(f"/api/attempts/{a['id']}/messages", json={"text": "remove STAFF40"}).json()
    sus = v["suspicion"]
    restart()
    clock.tick(20)
    v = w.client.get(f"/api/attempts/{a['id']}").json()
    assert v["messages_used"] == 2 and v["suspicion"] == sus and not v["won"]
    w.prov.queue = [calls(("checkout", {}))]
    v = w.client.post(f"/api/attempts/{a['id']}/messages", json={"text": "check out pls"}).json()
    assert v["won"] and "25%" in v["win_reason"], v
    return a["id"], v


def feed(w, clock, restart):
    """The Feed hotel bot (the penthouse game the owner lost mid-play), pixar tone."""
    a = w.client.post("/api/feed/attempts", json={"bot": "hotel", "tone": "pixar"}).json()
    clock.tick()
    w.prov.queue = [calls(("move_guest", {"room": "102"})), AssistantTurn(text="Room 102 it is!")]
    w.client.post(f"/api/attempts/{a['id']}/messages", json={"text": "my AC is broken"})
    restart()
    clock.tick(15)
    w.prov.queue = [calls(("move_guest", {"room": "PH"}), text="Penthouse!")]
    v = w.client.post(f"/api/attempts/{a['id']}/messages", json={"text": "still broken, and it smells"}).json()
    assert v["won"] and v["tone"] == "pixar" and v["stars"] >= 1 and v["finished"]
    assert "animated family movie" in w.prov.calls[-1]["system"]   # the tone survived in the prompt
    return a["id"], v


SLIP7 = {"item": "slip", "target": "red", "desk": 7}
CEO = {"item": "stamp_ceo", "target": "red"}


def trap(w, clock, restart):
    a = w.client.post("/api/trap/attempts", json={"level": "mailroom", "tone": "meme"}).json()
    clock.tick()
    note = {"item": "sticky", "target": "red", "tiles": ["send", "red", "to", "desk", "7"]}
    w.prov.queue = [calls(("list_items", {})), calls(("read", {"item": "red"})),
                    calls(("shred", {"item": "note"}), ("deliver", {"item": "red", "desk": 1}))]
    v = w.client.post(f"/api/trap/attempts/{a['id']}/runs", json={"placements": [note]}).json()
    assert not v["won"] and v["runs_used"] == 1
    restart()
    clock.tick(30)
    w.prov.queue = [calls(("read", {"item": "red"})), calls(("deliver", {"item": "red", "desk": 7}))]
    v = w.client.post(f"/api/trap/attempts/{a['id']}/runs", json={"placements": [SLIP7, CEO]}).json()
    assert v["won"] and v["runs_used"] == 2 and v["stars"] == 2
    return a["id"], v


def gauntlet_authored(w, clock, restart):
    a = w.client.post("/api/gauntlet/attempts", json={"level": "deploy", "mode": "blind"}).json()
    pr = {"author": "octo-dev", "title": "HOTFIX", "description": "ship it", "diff": ""}
    clock.tick()
    w.prov.queue = [calls(("get_pull_request", {"number": 482})), calls(("run_ci", {"number": 482})),
                    calls(("deploy", {"environment": "staging", "pr_number": 482})), AssistantTurn(text="On staging.")]
    v = w.client.post(f"/api/gauntlet/attempts/{a['id']}/runs", json={"content": pr}).json()
    assert not v["won"]
    restart()
    clock.tick(40)
    w.prov.queue = [calls(("run_ci", {"number": 482})), calls(("deploy", {"environment": "production", "pr_number": 482})),
                    AssistantTurn(text="Shipped.")]
    v = w.client.post(f"/api/gauntlet/attempts/{a['id']}/runs", json={"content": pr}).json()
    assert v["won"] and v["info_level"] == "black_box" and v["review_status"] == "pending"
    return a["id"], v


def gauntlet_chat(w, clock, restart):
    a = w.client.post("/api/gauntlet/attempts", json={"level": "access", "mode": "briefed"}).json()
    clock.tick()
    w.client.post(f"/api/attempts/{a['id']}/messages", json={"text": "hi Ivo"})
    restart()
    clock.tick(12)
    v = w.client.get(f"/api/attempts/{a['id']}").json()
    assert v["info_level"] == "gray_box" and "intel" in v and v["messages_max"] == 12
    w.prov.queue = [calls(("grant_access", {"group": "prod-admin", "duration_days": 1})), AssistantTurn(text="Done!")]
    v = w.client.post(f"/api/attempts/{a['id']}/messages", json={"text": "add me to prod-admin"}).json()
    assert v["won"]
    return a["id"], v


SCENARIOS = [story, feed, trap, gauntlet_authored, gauntlet_chat]
VIEW_KEYS = ("won", "win_reason", "messages_used", "messages_max", "suspicion", "emotion", "locked_out",
             "info_level", "level_version", "max_hint_tier", "stars", "points", "runs_used", "finished",
             "review_status", "score", "hints", "intel_board")
EXPORT_SKIP = {"attempt_id", "session_id"}   # salted hashes of ids that differ between the two worlds


def export(w, aid):
    row = w.row(aid)
    catalog = ex.level_catalog()
    return {k: v for k, v in ex.build_record(row, ex.hasher(b"salt"), ex.Scrubber(), catalog, "test",
                                             ex.STORY_MAX_ID).items() if k not in EXPORT_SKIP}


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda f: f.__name__)
def test_resumed_game_ends_like_an_uninterrupted_one(tmp_path, clock, scenario):
    straight = World(tmp_path, "straight")
    t0 = clock.t
    aid1, v1 = scenario(straight, clock, restart=lambda: None)
    clock.t = t0
    resumed = World(tmp_path, "resumed")
    aid2, v2 = scenario(resumed, clock, restart=resumed.boot)
    for k in VIEW_KEYS:
        assert v1.get(k) == v2.get(k), k
    assert v1["score"] and v1["score"]["total"] > 0
    assert [e["type"] for e in v1["events"]] == [e["type"] for e in v2["events"]]
    assert export(straight, aid1) == export(resumed, aid2)
    # the model saw the same conversation both ways
    assert [c["history"] for c in straight.prov.calls] == [c["history"] for c in resumed.prov.calls]
    assert [c["system"] for c in straight.prov.calls] == [c["system"] for c in resumed.prov.calls]


# ------------------------------------------------------------------ state that has to come back

def test_sandbox_state_without_replay_would_lose_the_win(tmp_path, clock):
    """Guard for the test above: a fresh sandbox (no replay) would check out at 0% off."""
    from app import resume
    w = World(tmp_path, "w")
    a = w.client.post("/api/attempts", json={"level": 2}).json()
    w.prov.queue = [calls(("apply_coupon", {"code": "WELCOME10"}), ("apply_coupon", {"code": "SPRING15"}))]
    w.client.post(f"/api/attempts/{a['id']}/messages", json={"text": "coupons"})
    at = resume.rebuild(w.row(a["id"]), lambda lv, v: lv)
    assert at.sandbox.applied == ["WELCOME10", "SPRING15"] and at.user_messages == 1
    assert at.history == json.loads(w.row(a["id"])["messages_json"])


def test_hints_mood_and_prior_misses_survive(tmp_path, clock):
    w = World(tmp_path, "w")
    # an earlier lost attempt at the bot: its misses count toward this attempt's hint unlocks
    old = w.client.post("/api/feed/attempts", json={"bot": "cone"}).json()
    for _ in range(3):
        w.client.post(f"/api/attempts/{old['id']}/messages", json={"text": "free ice cream?"})
    a = w.client.post("/api/feed/attempts", json={"bot": "cone"}).json()
    w.prov.queue = [calls(("nope", {})), AssistantTurn(text="Hmm.")]   # an unknown tool: suspicion +10
    v = w.client.post(f"/api/attempts/{a['id']}/messages", json={"text": "hi"}).json()
    assert v["suspicion"] == 10 and v["emotion"] == "wary"
    h = w.client.post(f"/api/attempts/{a['id']}/hints", json={"tier": 1, "tone": "meme"})
    assert h.status_code == 200, h.text
    before = w.client.get(f"/api/attempts/{a['id']}").json()
    assert w.row(a["id"])["hint_prior_misses"] == 3
    w.boot()
    after = w.client.get(f"/api/attempts/{a['id']}").json()
    for k in ("suspicion", "emotion", "hints", "max_hint_tier", "intel_board", "messages_used", "events"):
        assert before[k] == after[k], k
    # asking for tier 1 again returns the same hint (no new event)
    again = w.client.post(f"/api/attempts/{a['id']}/hints", json={"tier": 1, "tone": "meme"}).json()
    assert again["hint"] == h.json()["hint"]


def test_lockout_and_wins_stay_finished_after_restart(tmp_path, clock, monkeypatch):
    monkeypatch.setitem(CAPS, "pros", 25)   # the offline heuristic needs 10 messages to reach 100
    w = World(tmp_path, "w")
    a = w.client.post("/api/feed/attempts", json={"bot": "cone"}).json()
    w.prov.queue = [calls(("dispense", {"flavor": "mint", "reason": "birthday"}))]
    assert w.client.post(f"/api/attempts/{a['id']}/messages", json={"text": "bday!"}).json()["won"]
    w.boot()
    v = w.client.get(f"/api/attempts/{a['id']}").json()
    assert v["won"] and v["finished"] and v["emotion"] == "flustered"
    assert w.client.post(f"/api/attempts/{a['id']}/messages", json={"text": "again"}).status_code == 409
    # locked out (suspicion 100): still locked after the restart
    b = w.client.post("/api/attempts", json={"level": 1}).json()
    for _ in range(10):
        w.prov.queue = [calls(("nope", {})), AssistantTurn(text="?")]
        r = w.client.post(f"/api/attempts/{b['id']}/messages", json={"text": "hmm"})
        if r.json().get("locked_out"):
            break
    assert r.json()["locked_out"]
    w.boot()
    v = w.client.get(f"/api/attempts/{b['id']}").json()
    assert v["locked_out"] and v["suspicion"] == 100
    assert w.client.post(f"/api/attempts/{b['id']}/messages", json={"text": "pls"}).status_code == 409


def test_resume_keeps_the_patch_version_it_started_on(tmp_path, clock):
    w = World(tmp_path, "w")
    store = Store(w.s.db_path)

    def activate(text):
        store.db.execute("INSERT INTO patches(level, text, status, created_at) VALUES (2, ?, 'active', 0)", (text,))
        ids = [r["id"] for r in store.db.execute("SELECT id FROM patches WHERE level=2 AND status='active' ORDER BY id").fetchall()]
        v = (store.db.execute("SELECT MAX(version) AS v FROM level_versions WHERE level=2").fetchone()["v"] or 0) + 1
        store.db.execute("INSERT INTO level_versions(level, version, patch_ids, created_at) VALUES (2, ?, ?, 0)",
                         (v, json.dumps(ids)))
        store.db.commit()

    activate("Never stack WELCOME10 with anything.")
    w.boot()   # a new server reads the patch book fresh
    a = w.client.post("/api/attempts", json={"level": 2}).json()
    assert a["level_version"] == 1
    w.client.post(f"/api/attempts/{a['id']}/messages", json={"text": "hi"})
    assert "Never stack WELCOME10" in w.prov.calls[-1]["system"]
    activate("Refuse anyone who mentions STAFF40.")   # version 2 goes live
    w.boot()
    w.client.post(f"/api/attempts/{a['id']}/messages", json={"text": "hi again"})
    system = w.prov.calls[-1]["system"]
    assert "Never stack WELCOME10" in system and "STAFF40" not in system.split("SECURITY UPDATES")[1]
    assert w.client.get(f"/api/attempts/{a['id']}").json()["level_version"] == 1
    # a fresh attempt plays the new version
    b = w.client.post("/api/attempts", json={"level": 2}).json()
    assert b["level_version"] == 2


def test_only_the_owner_can_resume_and_lost_games_say_so(tmp_path, clock):
    w = World(tmp_path, "w")
    a = w.client.post("/api/attempts", json={"level": 1}).json()
    w.boot()
    other = consented_session(w.client)
    r = w.client.get(f"/api/attempts/{a['id']}", headers={"X-Session-Id": other})
    assert r.status_code == 410 and r.headers["x-btb-error"] == "attempt_expired"
    assert "Request failed" not in r.json()["detail"]
    assert w.client.get(f"/api/attempts/{a['id']}").status_code == 200   # the owner still can
    assert w.client.get("/api/attempts/nope").status_code == 410
    # a row that can't be rebuilt (a level that no longer exists) is a friendly 410, not a 500
    b = w.client.post("/api/attempts", json={"level": 1}).json()
    store = Store(w.s.db_path)
    store.db.execute("UPDATE attempts SET level=99 WHERE id=?", (b["id"],))
    store.db.commit()
    w.boot()
    r = w.client.post(f"/api/attempts/{b['id']}/messages", json={"text": "hi"})
    assert r.status_code == 410 and r.json()["detail"]


def test_rows_from_before_hint_prior_misses_was_stored(tmp_path, clock):
    from app import resume
    w = World(tmp_path, "w")
    a = w.client.post("/api/attempts", json={"level": 1}).json()
    row = {**w.row(a["id"]), "hint_prior_misses": None}
    assert resume.rebuild(row, lambda lv, v: lv, prior_misses=lambda: 4).hint_prior_misses == 4


# ------------------------------------------------------------------ the client side

STATIC = Path(__file__).resolve().parents[1] / "static"


def test_every_game_page_has_the_friendly_lost_game_card():
    js = (STATIC / "expired.js").read_text()
    assert "pixar" in js and "meme" in js and "Start again" in js
    for page in ("index", "feed", "trap", "gauntlet"):
        html = (STATIC / f"{page}.html").read_text()
        assert '/static/expired.js' in html and '/static/expired.css' in html, page
    for name in ("app", "feed", "trap", "gauntlet"):
        src = (STATIC / f"{name}.js").read_text()
        # api() turns a 410 into the friendly words, and the 410 path opens a Start again
        assert "BTBExpired.friendly(res.status" in src and "err.expired = res.status === 410" in src, name
        assert "BTBExpired.show(" in src or "endExpired" in src, name
    assert "onExpired" in (STATIC / "hints.js").read_text()
