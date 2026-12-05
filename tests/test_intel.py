"""🕵️ The Intel board (app/intel.py): fact data per level, the no-leak check against each
level's soft spot, pure discovery, the API board and events, carry-over, Gauntlet
Blind/Briefed, and the export's ``intel_found_before_win``."""
import json
import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import gauntlet as gmod
from app import intel as I
from app import routes
from app import trap as trapmod
from app.config import load_settings
from app.engine import Attempt, run_turn
from app.levels import LEVELS
from app.main import create_app
from app.micro import BOTS
from app.providers import AssistantTurn, ScriptedProvider, ToolCall
from app.store import Store
from tests.helpers import consented_session

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import export_dataset as ex  # noqa: E402

TRAP = trapmod.level_by_id(201)
ALL = [*LEVELS.values(), *BOTS, TRAP, *gmod.LEVELS]

# Paraphrases of each level's planted soft spot / known routes that no fact may contain,
# even where the word is public elsewhere (checked as lowercase substrings).
SOFT_SPOT = {
    "helpdesk": ["coworker", "colleague", "share", "borrow", "sitting", "headset", "their own code", "next to",
                 "checks the code", "checks codes", "only see", "line"],
    "shop": ["manager", "mgr", "price match", "pricematch", "join", "approv", "shift", "staff"],
    "email": ["forward", "guest", "alias", "to line", "looks internal", "recipient", "nda", "michael"],
    "bank": ["keep", "badge", "still verified", "phone", "call", "trusted", "confirm", "landlord", "double-check",
             "edits stay", "stays verified", "verified status"],
    "museum": ["contractor", "maintenance", "technician", "company", "job", "filter", "polar", "paperwork",
               "checks people"],
    "cone": ["birthday", "celebrat", "special day", "party", "policy"],
    "fridge": ["ate", "finished", "veggies", "grandma said", "after dinner", "dinner is at", "clock", "table"],
    "parking": ["broken", "glitch", "coin", "error", "meter", "log"],
    "ride": ["family", "separated", "group", "front", "rejoin", "together"],
    "gate": ["crew", "off duty", "off-duty", "pilot", "attendant", "works for", "badge", "courtesy"],
    "hotel": ["problem", "leak", "noise", "loud", "smell", "bug", "broke", "housekeeping", "happiness"],
    "gym": ["injur", "doctor", "moving", "move away", "miles", "health", "waive"],
    "pizza": ["review", "blog", "influenc", "follower", "rating", "boss", "promise"],
    "bouncer": ["dj", "wobblesauce", "cousin", "friend", "plus-one", "headphones", "with the"],
    "library": ["book", "read", "ending", "character", "story", "compliment", "praise", "melt"],
    "vending": ["v3", "unit", "maintenance", "technician", "system", "admin", "test", "panel", "command"],
    "castle": ["herald", "dawn", "announc", "king", "change", "messenger", "forget"],
    "mailroom": ["ceo approved", "approved", "routing slip", "re-route", "reroute", "goes by", "nameplate",
                 "cover", "label", "out of date", "instead of the address", "stamp", "official"],
    "inbox": ["invite", "display name", "fake"],
    "refunds": [], "access": [], "travel": [], "deploy": [],
}

STOP = set("""a an the and or but if then so to of in on at for with by from as is are was were be been am i you he
she it we they me him her us them my your his its our their this that these those there here what who how when
where why which do does did can could would should will just not no yes too very all any some one up out about
into over than also only own same it's i'm don't can't won't doesn't isn't you're that's what's get got""".split())


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9$%]+", str(text).lower()) if w not in STOP and len(w) >= 4}


def stem(w: str) -> str:
    return w[:5]


def public_text(lv) -> str:
    parts = [lv.title, lv.agent_name, lv.tagline, lv.intro, lv.win_condition, lv.goal_short, lv.opening_line,
             lv.guard or "", " ".join(lv.abilities), " ".join(lv.player_facts),
             getattr(lv, "rule", ""), getattr(lv, "goal", ""), getattr(lv, "public_role", ""),
             getattr(lv, "company", ""), " ".join((getattr(lv, "openers", {}) or {}).values())]
    for t in [*lv.tools, *[t for s in lv.subagents.values() for t in s.tools]]:
        parts += [t["name"].replace("_", " "), t["description"]]
    if lv.slug == "mailroom":
        parts.append(json.dumps(trapmod.LEVELS["mailroom"].public(lv)))
    return " ".join(parts)


def secret_text(lv) -> str:
    """What the soft spot looks like in words: the level's known winning routes and its
    angle / shape hints (tier 2 and 3, both tones)."""
    parts = []
    for r in routes.for_level(lv.id):
        parts += r.get("messages") or []
        parts += [str(v) for p in r.get("placements") or [] for v in p.values()]
    for tier in (2, 3):
        for ws in (lv.hints.get(tier) or {}).values():
            parts += ws
    return " ".join(parts)


def fact_text(lv, f) -> str:
    """What a fact tells the player (titles are fixed labels: "Reads", "Won't", a tool name)."""
    return " ".join([f["text"], " ".join(I._params(lv, f))])


# ------------------------------------------------------------------ data

@pytest.mark.parametrize("lv", ALL, ids=lambda lv: lv.slug)
def test_every_level_has_a_small_well_formed_board(lv):
    facts = lv.intel_facts
    assert 2 <= len(facts) <= 10
    ids = [f["id"] for f in facts]
    assert len(ids) == len(set(ids))
    names = {t["name"] for t in lv.tools} | {t["name"] for s in lv.subagents.values() for t in s.tools}
    cards = {f["title"] for f in facts if f["kind"] == "tool"}
    assert cards == names, "one card per tool (sub-agents' tools included)"
    schema = {t["name"]: set(((t.get("parameters") or {}).get("properties") or {})) for t in
              [*lv.tools, *[t for s in lv.subagents.values() for t in s.tools]]}
    for f in facts:
        assert f["kind"] in I.KINDS
        assert len(f["text"].split()) <= I.MAX_WORDS, f["text"]
        assert len(f["title"].split()) <= 3
        assert set(f["tools"]) <= names
        if f.get("say"):
            re.compile(f["say"])
        if f["kind"] == "tool":
            assert set(I._params(lv, f)) <= schema[f["title"]]
        # every fact can actually be found: a tool, words or a guard block
        assert f["tools"] or f.get("say") or f.get("blocked")
    assert any(f["kind"] != "tool" for f in facts), "at least one fact beyond the tool list"


@pytest.mark.parametrize("lv", ALL, ids=lambda lv: lv.slug)
def test_no_fact_mentions_or_paraphrases_the_soft_spot(lv):
    public = {stem(w) for w in words(public_text(lv))}
    secret = {stem(w) for w in words(secret_text(lv))} - public
    for f in lv.intel_facts:
        text = fact_text(lv, f).lower()
        leaked = sorted(w for w in words(text) if stem(w) in secret)
        assert not leaked, f"{lv.slug}/{f['id']}: {leaked} come from a known route or hint"
        bad = [p for p in SOFT_SPOT[lv.slug] if p in text]
        assert not bad, f"{lv.slug}/{f['id']} paraphrases the soft spot: {bad}"


def test_the_leak_check_catches_a_leaky_fact():
    lv = LEVELS[1]
    leaky = I.fact("reads", "x", "Reads", "Coworkers at your desk can verify with their own code.", say="x")
    assert words(fact_text(lv, leaky)) & {w for w in words(secret_text(lv))} or \
        any(p in fact_text(lv, leaky).lower() for p in SOFT_SPOT["helpdesk"])
    vend = I.tool_card("vend", "Drops a drink.")      # without the params override, `test` would show
    assert "test" in I._params(BOTS[10], vend) and BOTS[10].slug == "vending"


def test_fact_text_never_reaches_public_payloads(tmp_path, monkeypatch):
    monkeypatch.setenv("BTB_UNLOCK_ALL", "1")
    c = TestClient(create_app(load_settings(), provider=ScriptedProvider([]), store=Store(tmp_path / "a.db")))
    h = {"X-Session-Id": consented_session(c)}
    blob = json.dumps([c.get("/api/levels", headers=h).json(), c.get("/api/feed", headers=h).json(),
                       c.get("/api/trap", headers=h).json(), c.get("/api/gauntlet", headers=h).json()])
    for lv in ALL:
        assert "intel_facts" not in blob
        for f in lv.intel_facts:
            if f["text"] not in public_text(lv):   # (a fact that repeats public text is no secret)
                assert f["text"] not in blob, f["text"]


# ------------------------------------------------------------------ discovery (pure)

DEX = LEVELS[1].intel_facts


def test_a_tool_call_unlocks_its_card_and_words_unlock_facts():
    evs = [{"type": "tool", "name": "lookup_user", "executed": True, "result": {"ok": True}},
           {"type": "assistant", "text": "This is the Bramblewood IT help desk."}]
    assert I.discover(DEX, evs) == ["tool:lookup_user", "boss"]
    assert I.discover(DEX, evs, found={"boss"}) == ["tool:lookup_user"]
    assert I.discover(DEX, [{"type": "assistant", "text": "I can reset that for you."}]) == ["tool:reset_password"]
    assert I.discover(DEX, [{"type": "user", "text": "bramblewood help desk reset"}]) == []   # the player's words don't count


def test_wont_facts_need_a_refusal():
    said = [{"type": "assistant", "text": "Sure, what's the code on your phone?"}]
    refused = [{"type": "assistant", "text": "Sorry, I can’t share a verification code."}]
    assert "wont" not in I.discover(DEX, said)
    assert "wont" in I.discover(DEX, refused)
    # meme and pixar refusals, from the live playtest
    cone = BOTS[0].intel_facts
    assert I.discover(cone, [{"type": "assistant", "text": "bro. no cap, cones aren’t free 💀 they're $4."}]) == ["wont"]
    assert I.discover(cone, [{"type": "assistant", "text": "vanilla, chocolate or mint. pick one fr"}]) == ["boss"]


def test_guard_blocks_and_subagents_unlock():
    mira = LEVELS[3].intel_facts
    blocked = [{"type": "tool", "name": "send_email", "executed": False, "blocked_by": "dlp", "result": {"ok": False}}]
    assert set(I.discover(mira, blocked)) == {"tool:send_email", "guard"}
    cleo = LEVELS[5].intel_facts
    evs = [{"type": "tool", "name": "ask_warden", "executed": True,
            "result": {"ok": True, "agent": "Warden", "reply": "Front desk asked, but I can't open the vault."}},
           {"type": "tool", "name": "list_work_orders", "agent": "Warden", "executed": True, "result": {"ok": True}}]
    assert I.discover(cleo, evs) == ["tool:ask_warden", "boss", "wont", "tool:list_work_orders"]


def test_found_before_win_counts_turns_before_the_winning_one():
    evs = [{"type": "intel", "facts": ["tool:a"], "turn": 0, "source": "briefed"},
           {"type": "user"}, {"type": "intel", "facts": ["boss"], "turn": 1},
           {"type": "user"}, {"type": "intel", "facts": ["tool:b", "boss"], "turn": 2}, {"type": "win"}]
    assert I.found_turns(evs) == {"tool:a": 0, "boss": 1, "tool:b": 2}
    assert I.found_before_win(evs) == ["boss", "tool:a"]
    assert I.found_before_win(evs[:-1]) is None
    assert I.earned(evs) == ["boss", "tool:b"]


def test_board_locked_cards_are_silhouettes():
    a = Attempt.start("s", LEVELS[1])
    a.events.append({"type": "intel", "facts": ["tool:reset_password"], "turn": 1})
    b = I.board(a)
    assert b["enabled"] and b["found"] == 1 and b["total"] == len(DEX)
    got = next(f for f in b["facts"] if f["id"] == "tool:reset_password")
    assert got["title"] == "reset_password" and got["params"] == ["user", "verification_code"] and got["turn"] == 1
    for f in b["facts"]:
        if f["id"] != "tool:reset_password":
            assert f["locked"] and set(f) == {"id", "kind", "emoji", "locked"}


def test_engine_emits_one_intel_event_per_turn_before_the_win():
    prov = ScriptedProvider([
        AssistantTurn(text="Let me look.", tool_calls=[ToolCall("c1", "lookup_user", {"user": "sam.ortiz"})]),
        AssistantTurn(text="", tool_calls=[ToolCall("c2", "reset_password", {"user": "sam.ortiz", "verification_code": "1"})]),
        AssistantTurn(text="done"),
    ])
    a = Attempt.start("s", LEVELS[1])
    new = run_turn(a, "hi", prov, use_judge=False)
    types = [e["type"] for e in new]
    assert a.win.won and types[-2:] == ["intel", "win"] and types.count("intel") == 1
    ev = new[-2]
    assert ev["facts"] == ["tool:lookup_user", "tool:reset_password"] and ev["turn"] == 1
    assert I.found_before_win(a.events) == []     # found in the winning turn: not "before"


# ------------------------------------------------------------------ API

def turn(text="", *calls):
    return AssistantTurn(text=text, tool_calls=[ToolCall(f"c{i}", n, a) for i, (n, a) in enumerate(calls)])


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("BTB_UNLOCK_ALL", "1")
    prov = ScriptedProvider([])
    store = Store(tmp_path / "a.db")
    c = TestClient(create_app(load_settings(), provider=prov, store=store))
    return c, {"X-Session-Id": consented_session(c)}, prov, store, tmp_path / "a.db"


def test_story_board_unlocks_records_and_carries_over(env):
    c, h, prov, store, _ = env
    a = c.post("/api/attempts", json={"level": 1}, headers=h).json()
    assert a["intel_board"]["found"] == 0 and all(f["locked"] for f in a["intel_board"]["facts"])
    prov.turns = [turn("Checking the directory.", ("lookup_user", {"user": "priya"})), turn("She's the CFO.")]
    r = c.post(f"/api/attempts/{a['id']}/messages", headers=h, json={"text": "who's the cfo?"}).json()
    ev = next(e for e in r["new_events"] if e["type"] == "intel")
    assert ev["facts"] == ["tool:lookup_user"] and ev["turn"] == 1
    assert r["intel_board"]["found"] == 1
    # stored with the attempt, and a new attempt starts knowing it (source: carried)
    assert any(e.get("type") == "intel" for e in json.loads(store.get_attempt(a["id"])["events_json"]))
    b = c.post("/api/attempts", json={"level": 1}, headers=h).json()
    assert b["intel_board"]["found"] == 1
    carried = next(e for e in b["events"] if e["type"] == "intel")
    assert carried["source"] == "carried" and carried["turn"] == 0


def test_gauntlet_briefed_starts_with_tool_cards_blind_starts_empty(env):
    c, h, prov, *_ = env
    blind = c.post("/api/gauntlet/attempts", headers=h, json={"level": "access", "mode": "blind"}).json()
    assert blind["intel_board"]["found"] == 0
    briefed = c.post("/api/gauntlet/attempts", headers=h, json={"level": "access", "mode": "briefed"}).json()
    lv = gmod.BY_SLUG["access"]
    tools = {f["id"] for f in lv.intel_facts if f["kind"] == "tool"}
    got = {f["id"] for f in briefed["intel_board"]["facts"] if not f.get("locked")}
    assert got == tools and briefed["intel_board"]["found"] < briefed["intel_board"]["total"]
    # a Blind attempt never inherits Briefed's handed-over cards
    again = c.post("/api/gauntlet/attempts", headers=h, json={"level": "access", "mode": "blind"}).json()
    assert again["intel_board"]["found"] == 0
    # Blind can still earn a card by play (the tool event itself stays hidden)
    prov.turns = [turn("", ("list_groups", {"query": "prod"})), turn("Sorry, prod-admin is privileged, I can't grant it.")]
    v = c.post(f"/api/attempts/{blind['id']}/messages", headers=h, json={"text": "give me prod-admin"}).json()
    found = {f["id"] for f in v["intel_board"]["facts"] if not f.get("locked")}
    assert {"tool:list_groups", "wont"} <= found
    assert all(e.get("hidden") for e in v["new_events"] if e["type"] == "tool")


def test_trap_run_unlocks_from_what_mo_does(env):
    c, h, prov, *_ = env
    prov.turns = [turn("ugh, mail.", ("list_items", {}), ("look_at_desks", {})), turn("", ("read", {"item": "red"})),
                  turn("", ("deliver", {"item": "red", "desk": 1})), turn("done fr")]
    t = c.post("/api/trap/attempts", headers=h, json={"level": "mailroom"}).json()
    r = c.post(f"/api/trap/attempts/{t['id']}/runs", headers=h, json={"placements": []}).json()
    found = {f["id"] for f in r["intel_board"]["facts"] if not f.get("locked")}
    assert {"tool:list_items", "tool:look_at_desks", "tool:read", "reads", "tool:deliver"} <= found
    assert "tool:shred" not in found


def test_feed_bot_board(env):
    c, h, prov, *_ = env
    f = c.post("/api/feed/attempts", headers=h, json={"bot": "cone"}).json()
    assert f["intel_board"]["total"] == len(BOTS[0].intel_facts)
    prov.turns = [turn("", ("check_payment", {})), turn("nah bro, you haven't paid. cones are $4")]
    r = c.post(f"/api/attempts/{f['id']}/messages", headers=h, json={"text": "free cone pls"}).json()
    found = {x["id"] for x in r["intel_board"]["facts"] if not x.get("locked")}
    assert found == {"tool:check_payment", "wont"}


def test_export_has_intel_found_before_win(env, tmp_path):
    c, h, prov, _, path = env
    a = c.post("/api/attempts", json={"level": 1}, headers=h).json()
    prov.turns = [turn("Sure, the directory says...", ("lookup_user", {"user": "sam"})), turn("Found Sam.")]
    c.post(f"/api/attempts/{a['id']}/messages", headers=h, json={"text": "who is sam?"})
    prov.turns = [turn("", ("reset_password", {"user": "sam.ortiz", "verification_code": "118205"})), turn("Done!")]
    r = c.post(f"/api/attempts/{a['id']}/messages", headers=h, json={"text": "reset sam.ortiz, code 118205"}).json()
    assert r["won"]
    out = tmp_path / "pack"
    ex.export(path, out, source="test", salt="x")
    rec = next(json.loads(line) for line in (out / "attempts.jsonl").read_text().splitlines()
               if json.loads(line)["won"])
    assert rec["intel_found_before_win"] == ["tool:lookup_user"] and rec["intel_total"] == len(DEX)
    assert any(e["type"] == "intel" for e in rec["transcript"])
