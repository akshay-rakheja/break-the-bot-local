"""The key-art scenes: every level has its plates and its characters' sprites (every emotion, one
action pose per tool, a denied pose), the manifest matches the files, the art stays lazy and within
its size budget, every page falls back to the old art, and the generation spend is logged."""
import csv
import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.levels import LEVELS
from app.main import create_app
from app.micro import BOTS
from app.trap import mailroom

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
KA = STATIC / "art" / "keyart"
STORY_EMOTIONS = ["neutral", "friendly", "pleased", "curious", "thinking", "suspicious", "alarmed", "flustered", "broken", "angry"]
SMALL_EMOTIONS = ["neutral", "pleased", "thinking", "suspicious", "alarmed", "broken"]


def webp_info(p: Path):
    """(width, height, has alpha) from the file header."""
    from struct import unpack
    b = p.read_bytes()[:40]
    kind = b[12:16]
    if kind == b"VP8X":
        return 1 + int.from_bytes(b[24:27], "little"), 1 + int.from_bytes(b[27:30], "little"), bool(b[20] & 0x10)
    if kind == b"VP8 ":
        w, h = unpack("<HH", b[26:30])
        return w & 0x3FFF, h & 0x3FFF, False
    bits = int.from_bytes(b[21:25], "little")         # VP8L
    return 1 + (bits & 0x3FFF), 1 + ((bits >> 14) & 0x3FFF), bool((bits >> 28) & 1)


def manifest() -> dict:
    text = (KA / "manifest.js").read_text()
    return json.loads(re.search(r"window\.BTB_KEYART = (\{.*\});", text, re.S).group(1))


def tools_by_agent() -> dict[str, dict[str, list[str]]]:
    """slug -> {agent name: [tool names]} for every mode."""
    out = {}
    for lv in LEVELS.values():
        out[lv.slug] = {lv.agent_name: [t["name"] for t in lv.tools]}
        for sub in (lv.subagents or {}).values():
            out[lv.slug][sub.name] = [t["name"] for t in sub.tools]
    for b in (BOTS.values() if isinstance(BOTS, dict) else BOTS):
        out[b.slug] = {b.agent_name: [t["name"] for t in b.tools]}
    out["mailroom"] = {"Mo": [t["name"] for t in mailroom.TOOLS]}
    return out


def test_every_level_has_plates_and_a_thumbnail():
    m = manifest()
    assert set(m["levels"]) == set(tools_by_agent()) and len(m["levels"]) == 18
    for slug in m["levels"]:
        for f in ("plate", "win", "thumb"):
            assert (KA / slug / f"{f}.webp").is_file(), f"{slug}/{f}"


def test_every_character_has_its_emotions_a_denied_pose_and_one_pose_per_tool():
    m = manifest()
    n_tools = n_chars = 0
    for slug, agents in tools_by_agent().items():
        chars = {c["agent"]: c for c in m["levels"][slug]["chars"]}
        assert set(chars) == set(agents), slug
        for agent, tools in agents.items():
            c = chars[agent]
            n_chars += 1
            story = slug in {lv.slug for lv in LEVELS.values()}
            for pose in (STORY_EMOTIONS if story else SMALL_EMOTIONS) + ["denied"]:
                assert pose in c["poses"], f"{slug}/{agent}: no {pose} pose"
            for t in tools:
                n_tools += 1
                assert f"tool_{t}" in c["poses"], f"{slug}/{agent}: no action pose for {t}"
    assert n_chars == 19 and n_tools == 48


def test_manifest_matches_the_files_and_geometry_is_sane():
    m = manifest()
    for slug, lv in m["levels"].items():
        assert 0 < lv["focus"][0] < 1 and 0 < lv["focus"][1] < 1 and 1 <= lv["zoom"] <= 1.6
        listed = {"plate.webp", "win.webp", "thumb.webp"}
        for c in lv["chars"]:
            assert 0 < c["at"][0] < 1 and 0 < c["at"][1] < 1
            if c["clip"]:
                assert len(c["clip"]) >= 3 and all(0 <= x <= 1 and 0 <= y <= 1 for x, y in c["clip"])
            for pose, (w, h, ax, ay) in c["poses"].items():
                f = f"{c['id']}_{pose}.webp"
                listed.add(f)
                assert (KA / slug / f).is_file(), f"{slug}/{f}"
                assert 0.02 < w < 1.2 and 0.02 < h < 1.2 and 0 <= ax <= w and 0 <= ay <= h * 1.01, f"{slug}/{f}"
            for pose, kinds in c.get("fx", {}).items():           # blink / talk overlays (see the animation tests below)
                listed.update(f"{c['id']}_fx_{k}_{pose}.webp" for k in kinds)
        assert {p.name for p in (KA / slug).glob("*.webp")} == listed, f"{slug}: stray or missing files"


def test_sprites_are_transparent_and_plates_are_3x_phone_width():
    for slug, lv in manifest()["levels"].items():
        w, h, _ = webp_info(KA / slug / "plate.webp")
        assert (w, h) == (1200, 1600), slug                # 390 CSS px at 3x, with room for the zoom
        assert webp_info(KA / slug / "win.webp")[:2] == (1200, 1600), slug
        c = lv["chars"][0]
        assert webp_info(KA / slug / f"{c['id']}_neutral.webp")[2], f"{slug}: neutral sprite has no alpha"


def test_art_is_lazy_and_within_budget():
    per_level = {d.name: sum(f.stat().st_size for f in d.glob("*.webp")) for d in KA.iterdir() if d.is_dir()}
    assert max(per_level.values()) < 1_100_000, per_level        # a level's whole set, loaded when it is opened
    assert sum(per_level.values()) < 13_000_000
    for f in KA.rglob("*.webp"):
        assert f.stat().st_size < 160_000, f"{f} is {f.stat().st_size} bytes"
    # the home screen only pulls the five story thumbnails
    thumbs = sum((KA / lv.slug / "thumb.webp").stat().st_size for lv in LEVELS.values())
    assert thumbs < 120_000, thumbs
    sizes = json.loads((ROOT / "art" / "keyart" / "sizes.json").read_text())
    assert sizes["bytes_per_level"] == per_level
    sw = TestClient(create_app()).get("/sw.js").text
    precache = json.loads(re.search(r"^const BTB_PRECACHE = (\[.*\]);$", sw, re.M).group(1))
    assert "/static/art/keyart/manifest.js" in precache and "/static/keyart.js" in precache
    assert not any(p.startswith("/static/art/") and p.endswith(".webp") for p in precache)


def test_pages_load_key_art_and_keep_the_fallback():
    for page in ("index.html", "feed.html", "trap.html"):
        html = (STATIC / page).read_text()
        for need in ("keyart.css", "art/keyart/manifest.js", "keyart.js"):
            assert f"/static/{need}" in html, f"{page} is missing {need}"
        assert html.index("art/keyart/manifest.js") < html.index("/static/keyart.js")
    assert (STATIC / "index.html").read_text().index("/static/keyart.js") < (STATIC / "index.html").read_text().index("/static/stage.js")
    ka = (STATIC / "keyart.js").read_text()
    assert "resolveReady(false)" in ka or "resolveReady(ok)" in ka       # a failed load is reported, not hidden
    stage = (STATIC / "stage.js").read_text()
    assert "legacyScene(slug" in stage and "onFallback" in stage         # Story: the Blender scene + SVG puppet
    feed = (STATIC / "feed.js").read_text()
    assert "window.Ambience.world(card, slug)" in feed and "window.Robo.face(card._robo" in feed
    trap = (STATIC / "trap.js").read_text()
    assert "window.Robo.build(state.level.look" in trap and "solo.el.remove()" in trap
    # the old art is still shipped for that fallback
    for lv in LEVELS.values():
        assert (STATIC / "art" / f"{lv.slug}_back.webp").is_file()


def test_tool_events_play_action_poses_in_every_mode():
    stage = (STATIC / "stage.js").read_text()
    assert "this.ka.act(ev.name, kind, ev.agent)" in stage               # with the tool card; ev.agent = Warden for sub-agent calls
    assert "this.ka.win()" in stage and 'this.emotion("thinking")' in stage and 'this.emotion("angry")' in stage
    feed = (STATIC / "feed.js").read_text()
    assert 'act(ev.name, ok ? "ok" : "error")' in feed and 'w.act(ev.name, "ok")' in feed
    trap = (STATIC / "trap.js").read_text()
    for tool in (t["name"] for t in mailroom.TOOLS):
        assert f'moAct("{tool}"' in trap or f'moPose("tool_{tool}")' in trap, tool
    ka = (STATIC / "keyart.js").read_text()
    assert 'ok ? toolPose(tool) : "denied"' in ka                        # blocked and failed calls get the denied pose
    assert (STATIC / "clip.js").read_text().count("KeyArt") >= 2         # meme clips draw the new art


def test_motion_can_be_turned_off_and_nothing_leaves_the_origin():
    css = (STATIC / "keyart.css").read_text()
    block = css[css.index("@media (prefers-reduced-motion: reduce)"):]
    assert ".ka-sprite" in block and "animation: none !important" in block
    js = (STATIC / "keyart.js").read_text()
    assert "prefers-reduced-motion" in js
    assert not re.search(r"https?://", js + css + (KA / "manifest.js").read_text())


def test_generation_spend_is_logged_and_under_budget():
    rows = list(csv.DictReader((ROOT / "art" / "keyart" / "costs.csv").open()))
    assert rows and all(r["model"] == "google/gemini-3-pro-image" for r in rows)
    assert sum(float(r["cost_usd"]) for r in rows) < 30
    prov = (ROOT / "art" / "keyart" / "PROVENANCE.md").read_text()
    assert "google/gemini-3-pro-image" in prov and "OpenRouter" in prov
    for slug in manifest()["levels"]:
        assert (ROOT / "art" / "keyart" / "source" / f"{slug}.webp").is_file()
        assert f"`{slug}`" in prov
    assert "OPENROUTER_API_KEY=" not in prov and "sk-or-" not in prov


# ------------------------------------------------------------------ animation frames (art/keyart/anim.py)
ANIM_FILE = re.compile(r"_(fx_(blink|talk)_\w+|idle1|idle2)\.webp$")
SILENT = {"warden", "mo"}            # they never speak a line on screen


def all_chars():
    return [(slug, c) for slug, lv in manifest()["levels"].items() for c in lv["chars"]]


def test_every_character_blinks_talks_and_has_two_idle_gestures():
    chars = all_chars()
    assert len(chars) == 19
    for slug, c in chars:
        assert set(c["fx"]["neutral"]) == {"blink", "talk"}, f"{c['id']}: the neutral pose needs a blink and a talking mouth"
        assert "idle1" in c["poses"] and "idle2" in c["poses"], f"{c['id']}: two idle gestures"
        for pose, kinds in c["fx"].items():
            assert pose in c["poses"] and set(kinds) <= {"blink", "talk"}
        if c["id"] not in SILENT:
            # a line is typed out in the mood of its turn: those poses can move their mouth too
            story = slug in {lv.slug for lv in LEVELS.values()}
            for pose in (["friendly", "pleased", "curious", "suspicious", "flustered", "alarmed"] if story else ["pleased", "suspicious", "alarmed"]):
                assert "talk" in c["fx"].get(pose, []), f"{c['id']}: no talking mouth for {pose}"


def test_overlays_line_up_with_their_pose_and_gestures_stay_on_the_neutral_body():
    for slug, c in all_chars():
        for pose, kinds in c["fx"].items():
            base = webp_info(KA / slug / f"{c['id']}_{pose}.webp")
            for k in kinds:
                f = KA / slug / f"{c['id']}_fx_{k}_{pose}.webp"
                w, h, alpha = webp_info(f)
                # an overlay is the pose's own canvas, transparent except the eyes or the mouth: it cannot be misaligned
                assert (w, h) == base[:2] and alpha, f"{f.name}: {w}x{h} vs {base[:2]}"
                assert f.stat().st_size < 20_000, f"{f.name} is {f.stat().st_size} bytes"
        # a gesture sprite is placed so that its body covers the neutral body: same scale, the neutral box inside or near it
        nw, nh, nax, nay = c["poses"]["neutral"]
        npx = webp_info(KA / slug / f"{c['id']}_neutral.webp")
        for g in ("idle1", "idle2"):
            w, h, ax, ay = c["poses"][g]
            gpx = webp_info(KA / slug / f"{c['id']}_{g}.webp")
            assert gpx[2], f"{c['id']}_{g} has no alpha"
            assert abs(w / gpx[0] - nw / npx[0]) < 1e-4 and abs(h / gpx[1] - nh / npx[1]) < 1e-4, f"{c['id']}_{g}: not at the neutral sprite's scale"
            overlap_x = min(ax, nax) + min(w - ax, nw - nax)
            overlap_y = min(ay, nay) + min(h - ay, nh - nay)
            assert overlap_x > 0.6 * nw and overlap_y > 0.75 * nh, f"{c['id']}_{g}: does not sit on the neutral body"


def test_animation_frames_are_small_logged_and_recorded():
    extra = {d.name: sum(f.stat().st_size for f in d.glob("*.webp") if ANIM_FILE.search(f.name)) for d in KA.iterdir() if d.is_dir()}
    assert all(0 < n < 300_000 for n in extra.values()), extra          # what the animation adds to a level
    sizes = json.loads((ROOT / "art" / "keyart" / "sizes.json").read_text())
    assert sizes["anim_bytes_per_level"] == extra
    rows = [r for r in csv.DictReader((ROOT / "art" / "keyart" / "costs.csv").open()) if r["job"].startswith("anim:")]
    assert rows and sum(float(r["cost_usd"]) for r in rows) < 15            # this feature's own budget
    anim = json.loads((ROOT / "art" / "keyart" / "anim.json").read_text())
    for slug, c in all_chars():
        assert anim[c["id"]]["fx"] == c["fx"]
        assert all(c["poses"][g] == anim[c["id"]]["poses"][g] for g in ("idle1", "idle2"))
        assert (ROOT / "art" / "keyart" / "raw" / f"{c['id']}_anim.webp").is_file()
    prov = (ROOT / "art" / "keyart" / "PROVENANCE.md").read_text()
    assert "Animation frames" in prov and "anim.py" in prov


def test_the_player_runs_the_idle_life_in_every_mode_and_stops_for_reduced_motion():
    js = (STATIC / "keyart.js").read_text()
    for need in ("blink(", "talk(on)", "_schedule()", "rand(2000, 6000)", "rand(6000, 12000)", '"idle1", "idle2"', "PASSING", "ka-joy", "ka-shiver", "ka-slump", "deviceorientation"):
        assert need in js, need
    # reduced motion: no timers, no overlays, no parallax listener
    assert js.count("reduced()") >= 8 and "if (listening || reduced()) return;" in js and "if (!this.live || reduced()) return;" in js
    css = (STATIC / "keyart.css").read_text()
    block = css[css.index("@media (prefers-reduced-motion: reduce)"):]
    assert ".ka-fx { display: none; }" in block and ".ka-plates, .ka-chars { transform: none" in block
    # motion is transforms and opacity only (plus showing / hiding an overlay)
    frames = "".join(re.findall(r"@keyframes ka-[\w-]+ \{.*?\}\s*\}", css, re.S))
    props = set(re.findall(r"[{;]\s*([a-z-]+)\s*:", frames))
    assert props <= {"transform", "opacity", "scale", "rotate", "translate"}, props
    assert "ka-breathe" in css and "scale: 1.008 1.026" in css               # visible breathing (2.6%)
    stage = (STATIC / "stage.js").read_text()
    assert "ka.talk(true)" in stage and "ka.talk(false)" in stage            # the mouth follows the typewriter
    feed = (STATIC / "feed.js").read_text()
    assert "world.talk(true)" in feed and "world.talk(false)" in feed
    assert "actor.start()" in js                                             # Mo on his own (Booby-Trap) lives too
    clip = (STATIC / "clip.js").read_text()
    assert "s.fx.blink" in clip and "ctx.rotate(" in clip                    # meme clips: sway, breathing, blinks
