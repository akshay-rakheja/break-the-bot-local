"""The rendered scenes: every level, Feed bot and the mailroom has its art, the hotspot manifest
matches what the ambience layer animates, the art stays lazy and small, and motion can be turned off."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.levels import LEVELS
from app.main import create_app
from app.micro import BOTS

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
ART = STATIC / "art"
SPRITES = ["mail-desk", "mail-desk-ceo", "mail-desk-you", "mail-belt", "mail-station",
           "mail-red", "mail-blue", "mail-yellow", "mail-white", "mail-plain"]


def manifest() -> dict:
    text = (ART / "scenes.js").read_text()
    return json.loads(re.search(r"window\.BTB_SCENES = (\{.*\});", text, re.S).group(1))


def test_every_story_level_has_all_four_renders():
    for lv in LEVELS.values():
        for variant in ("back", "front", "alarm", "win"):
            assert (ART / f"{lv.slug}_{variant}.webp").exists(), f"{lv.slug}_{variant}"


def test_every_feed_bot_has_a_world():
    slugs = [b.slug for b in (BOTS.values() if isinstance(BOTS, dict) else BOTS)]
    assert len(slugs) == 12
    for slug in slugs:
        assert (ART / f"{slug}_bg.webp").exists(), slug
        assert slug in manifest(), f"no hotspots for {slug}"


def test_mailroom_backdrop_and_sprites_exist_and_are_used():
    assert (ART / "mailroom_bg.webp").exists()
    css = (STATIC / "trap-art.css").read_text()
    for name in SPRITES:
        assert (ART / f"{name}_sprite.webp").exists(), name
        assert f"/static/art/{name}_sprite.webp" in css, f"{name} is rendered but never shown"
    # the rendered room only switches on once the backdrop has loaded; trap.css stays the fallback
    assert 'classList.add("art")' in (STATIC / "trap.js").read_text()
    assert all(line.startswith((".art ", "@", "  ", "}", "/*", "   ")) or not line.strip()
               for line in css.splitlines()), "every rule in trap-art.css must be scoped under .art"


def test_hotspots_are_inside_the_frame():
    for slug, scene in manifest().items():
        assert scene["size"][0] == 1080
        for name, (x, y, r) in scene["spots"].items():
            assert -0.1 <= x <= 1.1 and -0.1 <= y <= 1.1 and 0 < r < 1.5, f"{slug}.{name} = {(x, y, r)}"


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_ambience_only_animates_hotspots_that_exist():
    script = """
      const fs = require('fs');
      global.window = { matchMedia: () => ({ matches: false }) };
      global.document = { addEventListener() {}, hidden: false };
      eval(fs.readFileSync(process.argv[1] + '/art/scenes.js', 'utf8'));
      eval(fs.readFileSync(process.argv[1] + '/ambience.js', 'utf8'));
      const A = window.Ambience, S = window.BTB_SCENES, bad = [];
      const has = (slug, name) => S[slug] && S[slug].spots[name];
      for (const [slug, c] of Object.entries(A.CFG)) {
        for (const [, name] of [...(c.back || []), ...(c.front || [])]) if (!has(slug, name)) bad.push(slug + '.' + name);
        for (const t of Object.values(c.tools || {})) for (const name of [].concat(t)) if (!has(slug, name)) bad.push(slug + '.' + name);
        if (!has(slug, 'beacon')) bad.push(slug + '.beacon');
      }
      for (const [slug, c] of Object.entries(A.WORLDS)) {
        for (const [, name] of c.fx) if (!has(slug, name)) bad.push(slug + '.' + name);
        if (!has(slug, c.main)) bad.push(slug + '.' + c.main);
      }
      console.log(JSON.stringify({ bad, story: Object.keys(A.CFG), worlds: Object.keys(A.WORLDS) }));
    """
    r = subprocess.run(["node", "-e", script, str(STATIC)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["bad"] == []
    assert sorted(out["story"]) == sorted(lv.slug for lv in LEVELS.values())
    assert len(out["worlds"]) == 12


def test_story_tools_all_land_somewhere_in_the_room():
    """Every tool a story agent (or its sub-agent) can call is mapped to a hotspot."""
    js = (STATIC / "ambience.js").read_text()
    for lv in LEVELS.values():
        block = js[js.index(f"    {lv.slug}: {{"):]
        tools_line = block[block.index("tools:"):block.index("},\n    }") if "},\n    }" in block else None]
        names = [t["name"] for t in lv.tools]
        for sub in (lv.subagents or {}).values():
            names += [t["name"] for t in sub.tools]
        for name in names:
            assert re.search(rf"\b{name}:", tools_line), f"{lv.slug}: {name} has no hotspot"


def test_art_is_small_and_not_precached():
    files = sorted(ART.glob("*.webp"))
    assert len(files) >= 5 * 4 + 12 + 1 + len(SPRITES)
    for f in files:
        assert f.stat().st_size < 150_000, f"{f.name} is {f.stat().st_size} bytes"
    assert sum(f.stat().st_size for f in files) < 2_000_000
    client = TestClient(create_app())
    sw = client.get("/sw.js").text
    precache = json.loads(re.search(r"^const BTB_PRECACHE = (\[.*\]);$", sw, re.M).group(1))
    assert "/static/art/scenes.js" in precache and "/static/ambience.js" in precache
    assert not any(p.startswith("/static/art/") and p.endswith(".webp") for p in precache)


def test_home_first_load_is_under_budget():
    """Everything index.html pulls in, plus the five level thumbnails (back + front), under 3 MB."""
    html = (STATIC / "index.html").read_text()
    refs = set(re.findall(r'(?:src|href)="/static/([^"]+)"', html))
    total = sum((STATIC / r).stat().st_size for r in refs if (STATIC / r).is_file())
    total += sum((ART / f"{lv.slug}_{layer}.webp").stat().st_size for lv in LEVELS.values() for layer in ("back", "front"))
    assert total < 3_000_000, total


def test_motion_can_be_turned_off():
    css = (STATIC / "ambience.css").read_text()
    reduced = css[css.index("@media (prefers-reduced-motion: reduce)"):]
    for cls in (".amb-glow", ".amb-steam b", ".amb-sweep", ".amb-alarm", ".world-alarm"):
        assert cls in reduced, cls
    js = (STATIC / "ambience.js").read_text()
    assert "if (!spec || reduced()) return null;" in js        # no particle canvas at all
    assert "prefers-reduced-motion" in (STATIC / "trap-art.css").read_text()


def test_pages_load_the_ambience_layer():
    for page, needs in {"index.html": ["art/scenes.js", "ambience.js", "ambience.css"],
                        "feed.html": ["art/scenes.js", "ambience.js", "ambience.css"],
                        "trap.html": ["ambience.js", "ambience.css", "trap-art.css"]}.items():
        html = (STATIC / page).read_text()
        for n in needs:
            assert f"/static/{n}" in html, f"{page} is missing {n}"
        if "art/scenes.js" in needs:
            last = "/static/stage.js" if page == "index.html" else "/static/feed.js"
            assert html.index("/static/art/scenes.js") < html.index("/static/ambience.js") < html.index(last)


def test_blender_sources_cover_every_shipped_scene():
    src = "".join((ROOT / "art" / "blender" / f).read_text() for f in ("story.py", "feed.py", "trap.py"))
    for f in ART.glob("*.webp"):
        slug = f.stem.rsplit("_", 1)[0]
        assert f'"{slug}"' in src, f"{f.name} has no Blender source"
