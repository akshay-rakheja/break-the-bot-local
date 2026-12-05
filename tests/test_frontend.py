"""Static frontend checks: the page, its assets and the PWA manifest are served and
consistent, every level has stage art, and the JS parses. No browser needed."""
import json
from tests.helpers import consented_session
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.levels import LEVELS
from app.main import create_app

STATIC = Path(__file__).resolve().parent.parent / "static"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BTB_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("LLM_PROVIDER", "puppet")
    return TestClient(create_app())


def test_index_references_existing_assets(client):
    html = client.get("/").text
    refs = re.findall(r'(?:src|href)="(/static/[^"]+)"', html)
    assert refs, "index.html should reference static assets"
    for ref in refs:
        assert client.get(ref).status_code == 200, ref
    # scripts load in dependency order: config + native bridge, sfx, tone, rig, stage, clip, app, pwa
    order = [m for m in re.findall(r'<script src="/static/([\w.]+)"', html)]
    assert order == ["config.js", "native.js", "sfx.js", "tone.js", "expired.js", "trust.js", "characters.js", "ambience.js", "keyart.js", "stage.js", "clip.js", "hints.js", "intel.js", "board.js", "ladder.js", "app.js", "pwa.js"]
    # the home screen is the ladder (static/ladder.js), with the tone toggle; no separate modes
    assert 'id="ladder"' in html and 'id="dailyCard"' in html and "data-tone-toggle" in html
    for gone in ('href="/feed"', 'href="/trap"', 'href="/gauntlet"', "Story Mode", "More ways to play"):
        assert gone not in html, gone


def test_feed_page_references_existing_assets(client):
    html = client.get("/feed?bot=cone").text
    refs = re.findall(r'(?:src|href)="(/static/[^"]+)"', html)
    for ref in refs:
        assert client.get(ref).status_code == 200, ref
    order = re.findall(r'<script src="/static/([\w.]+)"', html)
    assert order == ["config.js", "native.js", "sfx.js", "tone.js", "expired.js", "trust.js", "robo.js", "ambience.js", "keyart.js", "clip.js", "magnets.js", "hints.js", "intel.js", "board.js", "ladder.js", "feed.js", "pwa.js"]
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html)
    assert not re.search(r"\son[a-z]+=", html)
    assert "data-tone-toggle" in html


def test_feed_bots_have_a_known_look_and_gag():
    from app.micro import BOTS
    robo = (STATIC / "robo.js").read_text()
    feed = (STATIC / "feed.js").read_text()
    for b in BOTS:
        assert f"{b.look['head']}:" in robo, b.look["head"]
        assert f"{b.look['acc']}:" in robo or f"{b.look['acc']}: " in robo, b.look["acc"]
        assert f"{b.gag}: {{" in feed, b.gag


def test_no_inline_scripts_or_handlers():
    """The server's CSP is script-src 'self': inline scripts and on* attributes would be blocked."""
    html = (STATIC / "index.html").read_text()
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html)
    assert not re.search(r"\son[a-z]+=", html)


def test_manifest_and_icons(client):
    r = client.get("/static/manifest.webmanifest")
    assert r.status_code == 200
    m = json.loads(r.content)
    assert m["display"] == "standalone" and m["start_url"] == "/"
    sizes = {i["sizes"] for i in m["icons"]}
    assert {"192x192", "512x512"} <= sizes
    assert any(i.get("purpose") == "maskable" for i in m["icons"])
    for icon in m["icons"]:
        assert client.get(icon["src"]).status_code == 200, icon["src"]


def test_every_level_has_stage_art():
    # A new level only needs <slug>_back/_front art and a CHARACTERS entry; the UI keys on slug.
    for lv in LEVELS.values():
        for layer in ("back", "front"):
            assert (STATIC / "art" / f"{lv.slug}_{layer}.webp").exists(), f"missing art for {lv.slug}"


def test_levels_expose_what_the_ui_needs(client):
    sid = consented_session(client)
    levels = client.get("/api/levels", headers={"X-Session-Id": sid}).json()
    for lv in levels:
        for key in ("slug", "agent_name", "tagline", "title", "difficulty", "win_condition", "player_facts",
                    "abilities", "intro", "tools", "unlocked", "won", "first_break", "stats"):
            assert key in lv, key


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
@pytest.mark.parametrize("name", ["sfx.js", "tone.js", "expired.js", "trust.js", "characters.js", "ambience.js", "keyart.js", "stage.js", "clip.js", "app.js", "robo.js", "magnets.js", "trap.js",
                                  "feed.js", "config.js", "native.js", "pwa.js", "sw.js", "offline.js"])
def test_js_parses(name):
    r = subprocess.run(["node", "--check", str(STATIC / name)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_story_mode_readability_markup():
    """Briefing keeps intel collapsed; the play screen has the goal bar, starter chips, 💡 and 📜."""
    html = (STATIC / "index.html").read_text()
    m = re.search(r'<details id="briefMore"[^>]*>', html)
    assert m and " open" not in m.group(0), "Intel must be collapsed by default"
    for needed in ('id="briefGoalShort"', 'id="goalBar"', 'id="starters"', 'id="tipBtn"', 'id="logBtn"'):
        assert needed in html, needed
    # intel, abilities, guard and sub-agents live inside the collapsed section
    intel = html[m.end():html.index("</details>", m.end())]
    for inside in ("briefIntel", "briefAbilities", "briefGuard", "briefSubs"):
        assert f'id="{inside}"' in intel, inside
    js = (STATIC / "app.js").read_text()
    assert "assisted" in js and "starters" in js and "goal_short" in js
    css = (STATIC / "style.css").read_text()
    assert ".history:not(.full) .h-msg.agent" in css, "agent lines appear once (dialogue box) unless 📜 is on"



def test_every_play_screen_has_a_tappable_goal_line(client):
    """The goal line in every play HUD is a button that opens the goal sheet (static/ladder.js)."""
    pages = {"/": 'id="goalBar"', "/trap?level=mailroom": 'id="goalBtn"', "/gauntlet?agent=refunds": 'id="goalBar"'}
    for url, marker in pages.items():
        html = client.get(url).text
        tag = re.search(r"<(\w+)[^>]*" + marker + r"[^>]*>", html)
        assert tag and tag.group(1) == "button" and "aria-label" in tag.group(0), url
        assert '<script src="/static/ladder.js">' in html and 'href="/static/ladder.css"' in html, url
    feed = client.get("/feed?bot=cone").text
    assert '<script src="/static/ladder.js">' in feed
    js = (Path(__file__).resolve().parent.parent / "static" / "feed.js").read_text()
    assert 'el("button", "hud-goal' in js and "wireGoal(goal" in js
    lad = (Path(__file__).resolve().parent.parent / "static" / "ladder.js").read_text()
    assert 'setAttribute("aria-haspopup", "dialog")' in lad and "showModal" in lad and "goalSheetH" in lad
