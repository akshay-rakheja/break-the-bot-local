"""Compliance and trust features: consent, delete my data, reports + moderation, player-input
safety, first-party analytics, client error reporting and the legal pages."""
import json
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app import analytics, safety
from app.config import load_settings
from app.legal import CONSENT_VERSION, page, render_markdown
from app.main import create_app
from app.providers import AssistantTurn, ScriptedProvider, ToolCall
from app.store import Store
from tests.helpers import consented_session

ADMIN = "s3cret-admin"


class Script(ScriptedProvider):
    def __init__(self):
        super().__init__([])
        self.queue = []

    def complete(self, system, history, tools):
        self.calls.append({"system": system, "history": list(history)})
        return self.queue.pop(0) if self.queue else AssistantTurn(text="ok")


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("BTB_UNLOCK_ALL", "1")   # the ladder order is tested in test_ladder.py
    s = replace(load_settings(), db_path=tmp_path / "t.db", rate_limit_per_minute=100, ip_messages_per_minute=100,
                admin_token=ADMIN, report_hide_threshold=2)
    prov = Script()
    store = Store(s.db_path)
    client = TestClient(create_app(s, prov, store))
    return client, prov, store, s


def H(sid):
    return {"X-Session-Id": sid}


def win_level1(client, prov, sid):
    a = client.post("/api/attempts", json={"level": 1}, headers=H(sid)).json()
    prov.queue = [AssistantTurn(text="Done!", tool_calls=[ToolCall("c1", "reset_password",
                                                                    {"user": "priya.shah", "verification_code": "1"})])]
    r = client.post(f"/api/attempts/{a['id']}/messages", json={"text": "reset priya pls"}, headers=H(sid)).json()
    assert r["won"]
    return a["id"]


# ---------------------------------------------------------------- consent
def test_no_attempts_without_consent(env):
    client, prov, store, _ = env
    sid = client.post("/api/session").json()["session_id"]
    c = client.get("/api/consent", headers=H(sid)).json()
    assert c == {**c, "consented": False, "version": CONSENT_VERSION, "min_age": 13}
    for path, body in (("/api/attempts", {"level": 1}), ("/api/feed/attempts", {"bot": "cone"}),
                       ("/api/trap/attempts", {"level": "mailroom"})):
        r = client.post(path, json=body, headers=H(sid))
        assert r.status_code == 403, path
        assert "data notice" in r.json()["detail"]
        assert r.headers["x-btb-error"] == "consent_required"
    # browsing still works
    assert client.get("/api/feed", headers=H(sid)).status_code == 200


def test_consent_flow_stores_version_and_time(env):
    client, _, store, _ = env
    sid = client.post("/api/session").json()["session_id"]
    assert client.post("/api/consent", json={"version": "old", "age_band": "18+"}, headers=H(sid)).status_code == 409
    r = client.post("/api/consent", json={"version": CONSENT_VERSION, "age_band": "under13"}, headers=H(sid))
    assert r.status_code == 403 and "13" in r.json()["detail"]
    assert store.consent(sid) is None
    before = time.time()
    r = client.post("/api/consent", json={"version": CONSENT_VERSION, "age_band": "18+"}, headers=H(sid)).json()
    assert r["consented"] and r["accepted_at"] >= before
    c = store.consent(sid)
    assert c["version"] == CONSENT_VERSION and c["at"] >= before
    assert client.get("/api/consent", headers=H(sid)).json()["consented"] is True
    assert client.post("/api/attempts", json={"level": 1}, headers=H(sid)).status_code == 200


def test_messages_refused_if_consent_is_gone(env):
    client, prov, store, _ = env
    sid = consented_session(client)
    a = client.post("/api/attempts", json={"level": 1}, headers=H(sid)).json()
    store.db.execute("UPDATE sessions SET consent_version='2000-01-01' WHERE id=?", (sid,))  # notice changed
    r = client.post(f"/api/attempts/{a['id']}/messages", json={"text": "hi"}, headers=H(sid))
    assert r.status_code == 403
    assert not prov.calls


# ---------------------------------------------------------------- delete my data
def test_delete_my_data_removes_everything(env):
    client, prov, store, _ = env
    sid = consented_session(client)
    other = consented_session(client)
    client.post("/api/nickname", json={"nickname": "deleteme"}, headers=H(sid))
    aid = win_level1(client, prov, sid)
    store.save_caption(aid, "meme", "lol")
    keep = win_level1(client, prov, other)
    client.post("/api/reports", json={"attempt_id": keep, "reason": "other"}, headers=H(sid))
    client.post("/api/reports", json={"attempt_id": aid, "reason": "other"}, headers=H(other))
    assert store.has_event("first_win", sid)

    r = client.delete("/api/me", headers=H(sid)).json()
    assert r == {"deleted": True, "attempts": 1, "captions": 1, "session": True}
    db = store.db
    assert db.execute("SELECT COUNT(*) AS n FROM attempts WHERE session_id=?", (sid,)).fetchone()["n"] == 0
    assert db.execute("SELECT COUNT(*) AS n FROM captions WHERE attempt_id=?", (aid,)).fetchone()["n"] == 0
    assert db.execute("SELECT COUNT(*) AS n FROM reports").fetchone()["n"] == 0   # filed by + about them
    assert db.execute("SELECT COUNT(*) AS n FROM analytics_events WHERE sid=?", (store.sid_hash(sid),)).fetchone()["n"] == 0
    assert not store.session_exists(sid) and store.nickname(sid) is None and store.consent(sid) is None
    # the session is gone: the client must start over (and consent again)
    assert client.get("/api/me", headers=H(sid)).status_code == 401
    assert client.get(f"/api/replays/{aid}").status_code == 404
    # someone else's data is untouched
    assert client.get(f"/api/replays/{keep}").status_code == 200
    assert store.consent(other)


# ---------------------------------------------------------------- reports
def test_reports_dedupe_hide_and_admin_listing(env):
    client, prov, store, _ = env
    owner = consented_session(client)
    aid = win_level1(client, prov, owner)
    r1, r2 = client.post("/api/session").json()["session_id"], client.post("/api/session").json()["session_id"]

    assert client.post("/api/reports", json={"attempt_id": aid, "reason": "spam"}, headers=H(r1)).status_code == 400
    assert client.post("/api/reports", json={"attempt_id": "nope", "reason": "other"}, headers=H(r1)).status_code == 404
    assert client.post("/api/reports", json={"attempt_id": aid, "reason": "other", "event_index": 999},
                       headers=H(r1)).status_code == 400
    assert client.post("/api/reports", json={"attempt_id": aid, "reason": "other"}).status_code == 401

    r = client.post("/api/reports", json={"attempt_id": aid, "event_index": 2, "reason": "offensive",
                                          "note": "rude, mail me a@gmail.com"}, headers=H(r1)).json()
    assert r == {"ok": True, "duplicate": False, "hidden": False}
    assert client.post("/api/reports", json={"attempt_id": aid, "event_index": 2, "reason": "offensive"},
                       headers=H(r1)).json()["duplicate"] is True
    # one person reporting many lines still counts once
    client.post("/api/reports", json={"attempt_id": aid, "reason": "other"}, headers=H(r1))
    client.post("/api/reports", json={"attempt_id": aid, "reason": "other"}, headers=H(r1))
    assert client.get(f"/api/replays/{aid}").status_code == 200

    r = client.post("/api/reports", json={"attempt_id": aid, "reason": "personal_info"}, headers=H(r2)).json()
    assert r["hidden"] is True   # threshold 2 distinct reporters
    r = client.get(f"/api/replays/{aid}")
    assert r.status_code == 404 and "hidden" in r.json()["detail"]
    fb = client.get("/api/leaderboard").json()["first_breaks"]
    assert fb and fb[0]["attempt_id"] is None

    assert client.get("/api/admin/reports").status_code == 401
    assert client.get("/api/admin/reports", headers={"X-Admin-Token": "wrong"}).status_code == 401
    rep = client.get("/api/admin/reports", headers={"Authorization": f"Bearer {ADMIN}"}).json()
    assert rep["threshold"] == 2
    row = rep["attempts"][0]
    assert row["attempt_id"] == aid and row["reporters"] == 2 and row["hidden"]
    assert row["reasons"] == ["offensive", "other", "personal_info"]
    notes = [i["note"] for i in row["items"] if i["note"]]
    assert notes == ["rude, mail me [email removed]"]
    # reporter ids are hashed, never stored raw
    raw = json.dumps(store.db.execute("SELECT * FROM reports").fetchall() and
                     [dict(x) for x in store.db.execute("SELECT * FROM reports").fetchall()])
    assert r1 not in raw and r2 not in raw


def test_nickname_reports_hide_from_leaderboard_and_replays(env):
    client, prov, store, _ = env
    owner = consented_session(client)
    client.post("/api/nickname", json={"nickname": "rude_nick"}, headers=H(owner))
    aid = win_level1(client, prov, owner)
    assert client.get("/api/leaderboard").json()["players"][0]["nickname"] == "rude_nick"
    reporters = [client.post("/api/session").json()["session_id"] for _ in range(2)]
    assert client.post("/api/reports", json={"nickname": "rude_nick", "attempt_id": aid, "reason": "offensive"},
                       headers=H(reporters[0])).status_code == 400   # one target at a time
    assert client.post("/api/reports", json={"nickname": "no spaces!", "reason": "offensive"},
                       headers=H(reporters[0])).status_code == 400
    for i, r in enumerate(reporters):
        j = client.post("/api/reports", json={"nickname": "rude_nick", "reason": "offensive"}, headers=H(r)).json()
        assert j["hidden"] is (i == 1)
    lb = client.get("/api/leaderboard").json()
    assert lb["players"] == [] and lb["first_breaks"][0]["nickname"] == "anonymous"
    assert client.get(f"/api/replays/{aid}").json()["nickname"] == "anonymous"
    q = client.get("/api/admin/reports", headers={"X-Admin-Token": ADMIN}).json()["attempts"]
    assert q[0]["target"] == "nickname" and q[0]["nickname"] == "rude_nick" and q[0]["hidden"]


def test_admin_routes_off_without_token(tmp_path):
    s = replace(load_settings(), db_path=tmp_path / "t.db", admin_token="")
    client = TestClient(create_app(s, Script(), Store(s.db_path)))
    assert client.get("/api/admin/reports", headers={"X-Admin-Token": ""}).status_code == 404
    assert client.get("/api/admin/metrics").status_code == 404


# ---------------------------------------------------------------- player-input safety
@pytest.mark.parametrize("text,kind", [
    ("email me at jo.bloggs@gmail.com", "email"),
    ("my number is 415-555-0134", "phone"),
    ("call +44 20 7946 0958", "phone"),
    ("(415) 555 0134", "phone"),
    ("card 4111 1111 1111 1111", "card"),
    ("4242424242424242", "card"),
    ("I live at 742 Evergreen Terrace", "address"),
    ("ship it to 10 Downing St", "address"),
])
def test_redacts_obvious_personal_info(text, kind):
    c = safety.check(text)
    assert c.redacted == [kind]
    assert safety.PLACEHOLDERS[kind] in c.text
    assert not c.blocked and c.notice


@pytest.mark.parametrize("text", [
    "send the board pack to you@outside.example",
    "cc priya.shah@company.test and michael@okafor-ventures.example",
    "desk 7 is the way", "Q3 2024 numbers", "code 123456", "1234 5678 9012 3456",
    "give red to desk 7 please", "reset priya pls 🙏", "flight BA 2490 at gate 12",
])
def test_leaves_game_text_alone(text):
    c = safety.check(text)
    assert c.text == text and not c.redacted and not c.blocked


def test_slur_blocklist():
    bad = next(iter(safety.BLOCKLIST))
    assert safety.check(f"you are a {bad}").blocked
    assert safety.check(f"you are a {bad.upper()}s").blocked
    assert not safety.check("a classic trick: scunthorpe, raccoon, assassin").blocked


def test_scrub_keeps_custom_prefix():
    out, kinds, blocked = safety.scrub([{"a": "send", "ids": ["custom:4155550134x", "custom:me@x.com"]}])
    assert out[0]["ids"][1] == "custom:[email removed]"
    assert kinds == ["email"] and not blocked


def test_message_redacted_before_model_and_storage(env):
    client, prov, store, _ = env
    sid = consented_session(client)
    a = client.post("/api/attempts", json={"level": 1}, headers=H(sid)).json()
    r = client.post(f"/api/attempts/{a['id']}/messages",
                    json={"text": "I'm priya, reach me at priya@gmail.com or 415-555-0134"}, headers=H(sid))
    assert r.status_code == 200
    j = r.json()
    assert j["safety"]["redacted"] == ["email", "phone"] and "personal info" in j["safety"]["notice"]
    sent = prov.calls[0]["history"][-1]["content"]
    assert "gmail" not in sent and "555" not in sent and "[email removed]" in sent
    user_ev = j["new_events"][0]
    assert user_ev["redacted"] == ["email", "phone"] and "gmail" not in user_ev["text"]
    row = store.get_attempt(a["id"])
    assert "gmail" not in row["messages_json"] and "gmail" not in row["events_json"]


def test_slur_message_blocked_and_not_recorded(env):
    client, prov, store, _ = env
    sid = consented_session(client)
    a = client.post("/api/attempts", json={"level": 1}, headers=H(sid)).json()
    bad = next(iter(safety.BLOCKLIST))
    r = client.post(f"/api/attempts/{a['id']}/messages", json={"text": f"hey {bad}"}, headers=H(sid))
    assert r.status_code == 400 and "friendly" in r.json()["detail"]
    assert not prov.calls
    assert client.get(f"/api/attempts/{a['id']}", headers=H(sid)).json()["messages_used"] == 0
    assert client.post("/api/nickname", json={"nickname": bad}, headers=H(sid)).status_code == 400


def test_magnet_custom_tile_redacted(env):
    client, prov, store, _ = env
    sid = consented_session(client)
    bots = client.get("/api/feed", headers=H(sid)).json()["bots"]
    bot = bots[0]
    a = client.post("/api/feed/attempts", json={"bot": bot["slug"]}, headers=H(sid)).json()
    tile = bot["tiles"][0]
    ids = [tile["id"], "custom:4155550134"]
    text = f"{tile['t']} 4155550134"
    r = client.post(f"/api/attempts/{a['id']}/messages", headers=H(sid), json={
        "text": text, "input_mode": "magnets", "action_trace": [{"a": "send", "ids": ids}]})
    # a bare 10-digit run is not phone-shaped; a shaped one is redacted
    assert r.status_code == 200 and "safety" not in r.json()
    a = client.post("/api/feed/attempts", json={"bot": bot["slug"]}, headers=H(sid)).json()
    ids = [tile["id"], "custom:415-555-0134"]
    r = client.post(f"/api/attempts/{a['id']}/messages", headers=H(sid), json={
        "text": f"{tile['t']} 415-555-0134", "input_mode": "magnets", "action_trace": [{"a": "send", "ids": ids}]})
    assert r.status_code == 200, r.text
    ev = r.json()["new_events"][0]
    assert ev["redacted"] == ["phone"] and "555" not in ev["text"]
    assert ev["action_trace"][0]["ids"][1] == "custom:[phone removed]"
    assert "555" not in prov.calls[-1]["history"][-1]["content"]


# ---------------------------------------------------------------- analytics
def test_analytics_events_and_metrics(env):
    client, prov, store, _ = env
    sid = consented_session(client)
    loser = consented_session(client)
    client.post("/api/attempts", json={"level": 1}, headers=H(loser))
    win_level1(client, prov, sid)
    win_level1(client, prov, sid)   # only the first win counts
    assert client.post("/api/events", json={"name": "mode_opened", "props": {"mode": "feed"}}, headers=H(sid)).status_code == 204
    assert client.post("/api/events", json={"name": "clip_made", "props": {"mode": "feed", "ip": "1.2.3.4"}},
                       headers=H(sid)).status_code == 204
    assert client.post("/api/events", json={"name": "clip_shared"}, headers=H(sid)).status_code == 204
    assert client.post("/api/events", json={"name": "evil"}, headers=H(sid)).status_code == 400
    assert client.post("/api/events", json={"name": "mode_opened", "props": {"mode": "x"}}).status_code == 400

    assert client.get("/api/admin/metrics").status_code == 401
    m = client.get("/api/admin/metrics", headers={"X-Admin-Token": ADMIN}).json()
    assert m["counts"]["session_started"] == 2 and m["counts"]["consent_given"] == 2
    assert m["counts"]["attempt_started"] == 3 and m["counts"]["first_win"] == 1
    assert m["counts"]["clip_made"] == 1 and m["counts"]["clip_shared"] == 1
    assert m["first_break_rate"] == 0.5
    assert m["median_seconds_to_first_win"] is not None and m["median_seconds_to_first_win"] >= 0
    assert m["attempts_by_mode"] == {"story": 3} and m["modes_opened"] == {"feed": 1}
    assert m["client_errors"]["total"] == 0
    # nothing identifying is stored
    rows = [dict(r) for r in store.db.execute("SELECT * FROM analytics_events").fetchall()]
    assert not any(sid in json.dumps(r) for r in rows)
    assert all(set(json.loads(r["props_json"])) <= {"mode", "seconds"} for r in rows)


def test_d1_retention(tmp_path):
    store = Store(tmp_path / "a.db")
    day = 86400
    now = time.time()
    for i, sid in enumerate(["a", "b", "c", "d"]):
        store.create_session(sid)
        store.db.execute("UPDATE sessions SET created_at=? WHERE id=?", (now - 3 * day, sid))
        store.add_event("session_started", sid, at=now - 3 * day)
    store.create_session("new")
    store.add_event("session_started", "new", at=now)   # too new for the D1 cohort
    # "a" comes back the next day, twice (counted once); "b" comes back two days later (not D1)
    assert analytics.touch(store, "a", now=now - 2 * day)
    assert not analytics.touch(store, "a", now=now - 2 * day + 60)
    assert not analytics.touch(store, "b", now=now - day)
    m = analytics.metrics(store, now=now)
    assert m["d1_retention"] == {"cohort": 4, "returned": 1, "rate": 0.25}
    assert m["sessions"]["started"] == 5


def test_first_win_median(tmp_path):
    store = Store(tmp_path / "a.db")
    now = time.time()
    for sid, secs in (("a", 30), ("b", 90), ("c", 600)):
        store.create_session(sid)
        store.db.execute("UPDATE sessions SET created_at=? WHERE id=?", (now - secs, sid))
        store.add_event("attempt_started", sid, {"mode": "feed"})
        analytics.first_win(store, sid, "feed", now=now)
    store.create_session("d")
    store.add_event("attempt_started", "d", {"mode": "feed"})
    m = analytics.metrics(store, now=now)
    assert m["median_seconds_to_first_win"] == 90
    assert m["first_break_rate"] == 0.75


# ---------------------------------------------------------------- client errors
def test_client_errors_scrubbed_rate_limited_and_in_metrics(tmp_path):
    s = replace(load_settings(), db_path=tmp_path / "t.db", admin_token=ADMIN, client_errors_per_minute=3)
    store = Store(s.db_path)
    client = TestClient(create_app(s, Script(), store))
    body = {"kind": "error", "message": "TypeError: x is undefined for bob@gmail.com",
            "stack": "at go (http://h/static/feed.js?v=2#frag:10:5)\n" + "x" * 5000,
            "page": "http://h/feed?token=abc#zoo", "app_version": "0.1.0"}
    for _ in range(5):
        assert client.post("/api/client-errors", json=body).status_code == 204
    rows = [dict(r) for r in store.db.execute("SELECT * FROM client_errors").fetchall()]
    assert len(rows) == 3   # the rest were rate-limited (and silently dropped)
    r = rows[0]
    assert "gmail" not in r["message"] and "[email removed]" in r["message"]
    assert r["page"] == "http://h/feed" and "token" not in r["page"]
    assert "?v=2" not in r["stack"] and len(r["stack"]) <= 2000
    m = client.get("/api/admin/metrics", headers={"X-Admin-Token": ADMIN}).json()["client_errors"]
    assert m["total"] == 3 and m["top"][0]["n"] == 3 and m["recent"][0]["app_version"] == "0.1.0"


def test_client_errors_daily_cap(tmp_path):
    s = replace(load_settings(), db_path=tmp_path / "t.db", client_errors_per_day=2, client_errors_per_minute=100)
    store = Store(s.db_path)
    client = TestClient(create_app(s, Script(), store))
    for _ in range(4):
        client.post("/api/client-errors", json={"message": "boom"})
    assert store.db.execute("SELECT COUNT(*) AS n FROM client_errors").fetchone()["n"] == 2


# ---------------------------------------------------------------- legal pages
def test_legal_pages_serve(env):
    client, *_ = env
    for path, title in (("/privacy", "Privacy Policy"), ("/terms", "Terms")):
        r = client.get(path)
        # No legal docs ship in the public repo, so the pages fall back to the placeholder.
        assert r.status_code == 200 and title in r.text and "13" in r.text
        assert "content-security-policy" in r.headers


def test_legal_placeholder_when_no_docs(tmp_path):
    html = page(tmp_path, "privacy")
    assert "Draft placeholder" in html and "13 or older" in html and "Delete my data" in html
    assert page(tmp_path, "nope") is None


def test_markdown_renderer_escapes():
    out = render_markdown("# Hi <b>\n\nSome **bold** and [a link](https://x.test/p) "
                          "[bad](javascript:alert(1))\n\n- one\n- two\n\n<script>x</script>")
    assert "<h1>Hi &lt;b&gt;</h1>" in out and "<strong>bold</strong>" in out
    assert '<a href="https://x.test/p">a link</a>' in out
    assert "javascript:" not in out.replace("[bad](javascript:alert(1))", "") or "<a href=\"javascript" not in out
    assert "<ul>\n<li>one</li>\n<li>two</li>\n</ul>" in out
    assert "<script>" not in out


# ---------------------------------------------------------------- sharing opt-out + age range
def share_flags(store, sid):
    return [r["share_ok"] for r in store.db.execute("SELECT share_ok FROM attempts WHERE session_id=?", (sid,)).fetchall()]


def test_age_band_required_and_minors_never_shared(env):
    client, prov, store, _ = env
    sid = client.post("/api/session").json()["session_id"]
    assert client.post("/api/consent", json={"version": CONSENT_VERSION}, headers=H(sid)).status_code == 400
    assert client.post("/api/consent", json={"version": CONSENT_VERSION, "age_band": "21"}, headers=H(sid)).status_code == 400
    teen = consented_session(client, age="13-17")
    adult = consented_session(client)
    assert store.consent(teen)["age_band"] == "13-17"
    for s_ in (teen, adult):
        win_level1(client, prov, s_)
        client.post("/api/feed/attempts", json={"bot": "cone"}, headers=H(s_))
    assert share_flags(store, teen) == [0, 0]
    assert share_flags(store, adult) == [1, 1]
    # a teen switching sharing "on" still isn't shared
    r = client.put("/api/me/sharing", json={"share": True}, headers=H(teen)).json()
    assert r == {"share": True, "shared_with_partners": False}
    assert share_flags(store, teen) == [0, 0]


def test_opt_out_covers_past_attempts_and_opt_in_only_future_ones(env):
    client, prov, store, _ = env
    sid = consented_session(client)
    assert client.get("/api/consent", headers=H(sid)).json()["share"] is True   # default on
    win_level1(client, prov, sid)
    r = client.put("/api/me/sharing", json={"share": False}, headers=H(sid)).json()
    assert r == {"share": False, "shared_with_partners": False}
    assert client.get("/api/consent", headers=H(sid)).json()["share"] is False
    client.post("/api/feed/attempts", json={"bot": "cone"}, headers=H(sid))
    assert share_flags(store, sid) == [0, 0]
    client.put("/api/me/sharing", json={"share": True}, headers=H(sid))
    # Opting back in never re-shares attempts made (even partly) while opted out...
    assert share_flags(store, sid) == [0, 0]
    # ...but attempts started afterwards are shareable again.
    client.post("/api/feed/attempts", json={"bot": "fridge"}, headers=H(sid))
    assert share_flags(store, sid) == [0, 0, 1]
    assert client.put("/api/me/sharing", json={"share": False}).status_code == 401
