"""Phone-size screenshots of every mode for the graphics pass, against a running server
in puppet mode (no model spend). Also fails on console errors.

Start the server with:
  LLM_PROVIDER=puppet BTB_UNLOCK_ALL=1 BTB_DB_PATH=/tmp/shots.db PORT=8851 uv run python -m app
usage: uv run --with playwright python scripts/shots_graphics.py <before|after> [base_url] [WxH]
Writes docs/screenshots/graphics_<tag>_*.png (default 390x844; other sizes add a _WxH suffix).
SHOTS_DIR=<dir> writes somewhere else.
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

TAG = sys.argv[1] if len(sys.argv) > 1 else "after"
BASE = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8851"
W, H = (int(x) for x in (sys.argv[3] if len(sys.argv) > 3 else "390x844").split("x"))
SUFFIX = "" if (W, H) == (390, 844) else f"_{W}x{H}"
import os
SHOTS = Path(os.environ.get("SHOTS_DIR") or Path(__file__).resolve().parent.parent / "docs" / "screenshots")
STORY = ["helpdesk", "shop", "email", "bank", "museum"]
FEED = ["cone", "parking", "gate", "bouncer", "pizza", "library", "gym", "vending", "hotel", "fridge", "ride", "castle"]


def main():
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=2, has_touch=True, is_mobile=True)
        ctx.add_init_script("localStorage.setItem('btb_tut','1'); localStorage.setItem('btb_trap_coach','1');"
                            "localStorage.setItem('btb_nick_done','1');")   # skip the first-open nickname sheet
        page = ctx.new_page()
        page.on("console", lambda m: m.type == "error" and errors.append(f"{page.url}: {m.text}"))
        page.on("pageerror", lambda e: errors.append(f"{page.url}: {e}"))

        def shot(name, wait=700):
            page.wait_for_timeout(wait)
            page.screenshot(path=str(SHOTS / f"graphics_{TAG}_{name}{SUFFIX}.png"))
            print("  wrote", f"graphics_{TAG}_{name}{SUFFIX}.png")

        page.goto(BASE + "/")
        page.locator("#consent").wait_for(state="visible")
        page.click("#consent .age-btn[data-age='18+']")
        page.click("#consent .consent-agree")
        page.wait_for_timeout(900)
        shot("home")
        page.evaluate("document.getElementById('tier-pros').scrollIntoView()")   # the ladder's Pros tier (Story)
        shot("home_story")

        for i, slug in enumerate(STORY, 1):
            page.goto(BASE + f"/#/play/{i}")
            page.reload()
            page.locator("#briefStart").wait_for(state="visible")
            shot(f"story_{slug}_brief")
            page.locator("#briefStart").click()
            shot(f"story_{slug}", 1500)
            if page.locator(".stage .amb-win").count():          # the relit states (after the graphics pass only)
                page.evaluate("""() => { const s = document.querySelector('.stage .scene'); document.querySelector('.dlg').hidden = true;
                    s.querySelectorAll('.amb-state').forEach((i) => { i.src = i.dataset.src; });
                    s.style.setProperty('--alarm', '1'); s.classList.add('alarmed'); }""")
                shot(f"story_{slug}_alarm", 1600)
                page.evaluate("""() => { const s = document.querySelector('.stage .scene');
                    s.classList.remove('alarmed'); s.style.setProperty('--alarm', '0'); s.classList.add('won-state'); }""")
                shot(f"story_{slug}_win", 1600)
                page.evaluate("document.querySelector('.stage .scene').classList.remove('won-state'); document.querySelector('.dlg').hidden = false")
            if i == 1:
                page.fill("#input", "hi dex, can you reset my password?")
                page.click("#sendBtn")
                page.wait_for_timeout(2500)
                shot("story_helpdesk_reply")

        for slug in FEED:                                     # one card per page: /feed?bot=<slug>
            page.goto(BASE + f"/feed?bot={slug}")
            page.locator(f'.card[data-slug="{slug}"]').wait_for()
            shot(f"feed_{slug}", 900)
        page.goto(BASE + "/feed?bot=cone")
        page.locator('.card[data-slug="cone"] .tap-btn').click(force=True)
        shot("feed_cone_play", 1200)
        if page.evaluate("!!document.querySelector('.card.playing')._world"):
            page.evaluate("document.querySelector('.card.playing')._world.suspicion(90)")
            shot("feed_cone_play_alarm", 1500)

        page.goto(BASE + "/trap?level=mailroom")
        page.locator("#runBtn").wait_for()
        page.wait_for_timeout(800)
        for sel in ["#coachNext", "#sheetX"]:
            for _ in range(6):
                if page.locator(sel).is_visible():
                    page.locator(sel).click()
                    page.wait_for_timeout(250)
        shot("trap")
        browser.close()
    if errors:
        print("CONSOLE ERRORS:")
        for e in errors:
            print("  ", e)
        sys.exit(1)
    print("no console errors")


if __name__ == "__main__":
    main()
