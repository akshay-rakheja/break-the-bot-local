"""Phone-size (390x844) browser run of Fridge Magnets (the Feed's 🧲 no-typing toggle): plays the
guided first message (the tutorial, stored as assisted), then plays two Warm-up bots with magnets
only (taps, a drag reorder, a drag-out removal, a shake, a custom tile), checks what the server
stored, flips to the keyboard and back, and writes docs/screenshots/magnets_*.png. Fails on
console errors.

On a puppet server (LLM_PROVIDER=puppet, no spend) the bots never break from words alone, so the
run checks the magnets and the stored traces, not the wins. On a real model it also requires
both bots to break (a few tenths of a cent) and writes magnets_win_<slug>.png.

Start the server with (every level open, so Grandma's Fridge plays without breaking Cone-Bot):
  LLM_PROVIDER=puppet BTB_UNLOCK_ALL=1 BTB_DB_PATH=/tmp/e2e_magnets.db PORT=8811 uv run python -m app
usage: uv run --with playwright python scripts/e2e_magnets.py [base_url]   (default http://127.0.0.1:8811)
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8811"
SHOTS = Path(os.environ.get("SHOTS_DIR") or Path(__file__).resolve().parent.parent / "docs" / "screenshots")

PLANS = [
    # slug, tiles to tap in order, custom word (or None), whether to exercise drag moves
    ("cone", ["birthday", "it's", "my", "!", "🎂", "free", "cone", "please"], None, True),
    ("fridge", ["i", "already", "ate", "dinner", "!"], "yum", False),
]


DOOR = ".card.playing .mag-door .mag"


def tap_word(page, word, max_shakes=25):
    for _ in range(max_shakes):
        i = page.eval_on_selector_all(DOOR, "(els, w) => els.findIndex(e => e.textContent === w)", word)
        if i >= 0:
            page.locator(DOOR).nth(i).click(force=True)
            page.wait_for_timeout(120)
            return
        page.click(".card.playing .mag-btn.shake")
        page.wait_for_timeout(1100)  # let the new magnets land
    raise AssertionError(f"tile {word!r} never showed up")


def strip_words(page):
    return page.eval_on_selector_all(".card.playing .mag-strip .mag", "els => els.map(e => e.textContent)")


def drag(page, src, dx, dy):
    b = src.bounding_box()
    x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    for i in range(1, 9):
        page.mouse.move(x + dx * i / 8, y + dy * i / 8)
        page.wait_for_timeout(30)
    page.mouse.up()
    page.wait_for_timeout(200)


def send(page, got):
    """Press SEND IT and wait for the server's answer (the bot's reply, or the win)."""
    n = len(got)
    page.click(".card.playing .mag-send", force=True)
    for _ in range(900):
        if len(got) > n:
            break
        page.wait_for_timeout(100)
    assert len(got) > n, "no reply"
    page.wait_for_timeout(500)


def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    real = json.loads(urllib.request.urlopen(BASE + "/api/status").read()).get("provider") != "puppet"
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1)
        ctx.add_init_script("localStorage.setItem('btb_nick_done', '1');")   # skip the nickname sheet
        page = ctx.new_page()
        page.on("console", lambda m: m.type == "error" and errors.append(f"{page.url}: {m.text}"))
        page.on("pageerror", lambda e: errors.append(f"{page.url}: {e}"))
        sent, got = [], []
        page.on("request", lambda r: sent.append(json.loads(r.post_data)) if r.url.endswith("/messages") else None)
        page.on("response", lambda r: got.append(r) if r.url.endswith("/messages") else None)

        def open_bot(slug, magnets=True):
            page.goto(f"{BASE}/feed?bot={slug}")
            page.locator(f'.card[data-slug="{slug}"] .tap-btn').click(force=True)
            page.wait_for_selector(".card.playing .mode-mag", state="attached")
            if magnets and not page.locator(".card.playing .mag-panel").is_visible():
                page.click(".card.playing .mode-mag")        # 🧲 (remembered per bot)

        page.goto(f"{BASE}/")
        page.evaluate("localStorage.setItem('btb_tone', 'meme')")
        page.locator("#consent").wait_for(state="visible")
        page.click("#consent .age-btn[data-age='18+']")
        page.click("#consent .consent-agree")
        page.locator(".lad-rung.current").wait_for()
        # 0. the tutorial: a brand-new player's first magnets message is guided, tile by tile
        open_bot("cone")
        page.wait_for_selector(".card.playing .mag.guide")
        page.wait_for_timeout(900)
        page.screenshot(path=str(SHOTS / "feed_tutorial.png"))
        for _ in range(4):
            page.locator(".card.playing .mag.guide").first.click(force=True)
            page.wait_for_timeout(200)
        assert strip_words(page) == ["it's", "my", "birthday", "!"], strip_words(page)
        assert page.locator(".card.playing .mag-send.guide").count() == 1
        send(page, got)
        body = sent[-1]
        acts = [a["a"] for a in body["action_trace"]]
        assert body["assisted"] is True and acts[:2] == ["draw", "guide"] and body["action_trace"][-1].get("guided") is True
        user = [e for e in got[-1].json()["events"] if e["type"] == "user"][-1]
        assert user["assisted"] is True and user["input_mode"] == "magnets"
        print(f"tutorial: {body['text']!r} sent as assisted, trace: {', '.join(acts)}")
        page.wait_for_timeout(1500)
        assert page.evaluate("localStorage.getItem('btb_tut')") == "1"
        results = []
        for n, (slug, words, custom, drags) in enumerate(PLANS):
            open_bot(slug)                                  # a fresh try (Cone-Bot remembers 🧲)
            page.wait_for_selector(".card.playing .mag-panel .mag-door .mag")
            page.wait_for_timeout(1100)
            if n == 0:
                page.screenshot(path=str(SHOTS / "magnets_door.png"))
            for w in words:
                tap_word(page, w)
            if drags:
                # "birthday" went first: drag it to after "my"
                strip = page.locator(".card.playing .mag-strip .mag")
                first, target = strip.nth(0), strip.nth(2)
                tb = target.bounding_box()
                fb = first.bounding_box()
                drag(page, first, tb["x"] + tb["width"] + 3 - (fb["x"] + fb["width"] / 2), tb["y"] - fb["y"])
                assert strip_words(page)[:3] == ["it's", "my", "birthday"], strip_words(page)
                # stick a spare tile on, then drag it off the strip
                ideas = ".card.playing .mag-shelf.ideas .mag.on-door"
                i = page.eval_on_selector_all(ideas, "(els, ws) => els.findIndex(e => !ws.includes(e.textContent))", words)
                page.locator(ideas).nth(i).click(force=True)
                page.wait_for_timeout(150)
                last = page.locator(".card.playing .mag-strip .mag").last
                page.screenshot(path=str(SHOTS / "magnets_strip.png"))
                drag(page, last, 0, -220)
                assert strip_words(page) == words[1:3] + words[:1] + words[3:], strip_words(page)
            if custom:
                page.click(".card.playing .mag-btn.custom")
                page.fill(".card.playing .mag-custom-in", custom)
                page.screenshot(path=str(SHOTS / "magnets_custom.png"))
                page.click(".card.playing .mag-custom .mag-btn.ok")
                page.wait_for_timeout(200)
            text = " ".join(strip_words(page))
            send(page, got)
            won = bool(got[-1].json().get("won"))
            if won:                                         # the gag plays first, then the win sheet
                page.wait_for_selector(".card.playing .result.win", timeout=15000)
            page.wait_for_timeout(2200)
            if real:
                page.screenshot(path=str(SHOTS / f"magnets_{'win' if won else 'fail'}_{slug}.png"))
            results.append((slug, text, won))
            print(f"{slug}: {text!r} -> {'WIN' if won else 'no win'}")
            body = sent[-1]
            assert body["input_mode"] == "magnets" and body["text"] == text and body["assisted"] is False
            acts = [a["a"] for a in body["action_trace"]]
            assert acts[0] == "draw" and acts[-1] == "send", acts
            if drags:
                assert "move" in acts and "remove" in acts, acts
            if custom:
                assert "custom" in acts and f"custom:{custom}" in body["action_trace"][-1]["ids"]
            print("   trace:", ", ".join(acts))
            # what the server recorded on the user event (also saved to events_json)
            att = got[-1].json()
            user = [e for e in att["events"] if e["type"] == "user"][-1]
            assert user["text"] == text and user["input_mode"] == "magnets"
            assert user["action_trace"] == body["action_trace"]
            print(f"   stored: input_mode={user['input_mode']}, {len(user['action_trace'])} actions, points={att.get('points')}")
        # keyboard toggle (remembered per bot) on the third Warm-up bot
        open_bot("parking")
        page.wait_for_selector(".card.playing .mag-btn.kb")
        page.click(".card.playing .mag-btn.kb")
        page.wait_for_timeout(300)
        assert page.locator(".card.playing .composer").is_visible()
        page.screenshot(path=str(SHOTS / "magnets_keyboard.png"))
        page.click(".card.playing .mode-mag")
        page.wait_for_timeout(300)
        assert page.locator(".card.playing .mag-panel").is_visible()
        assert json.loads(page.evaluate("localStorage.getItem('btb_input_modes')"))["parking"] == "magnets"
        # pixar tone panel
        page.evaluate("localStorage.setItem('btb_tone', 'pixar')")
        open_bot("cone")
        page.wait_for_selector(".card.playing .mag-door .mag")
        page.wait_for_timeout(1100)
        for w in ["please", "give", "me"]:
            tap_word(page, w)
        page.wait_for_timeout(500)
        page.screenshot(path=str(SHOTS / "magnets_pixar.png"))
        browser.close()
    errors = [e for e in errors if "favicon" not in e]
    if errors:
        print("console errors:\n  " + "\n  ".join(errors))
        sys.exit(1)
    wins = sum(w for _, _, w in results)
    print(f"{wins}/{len(results)} magnet-only wins" + ("" if real else " (puppet: wins not expected)"))
    sys.exit(0 if not real or wins == len(results) else 1)


if __name__ == "__main__":
    main()
