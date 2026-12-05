"""Before/after phone screenshots of every level for the key-art pass, plus a frame sequence of
one tool action per mode. Runs against a server in puppet mode (no model spend) and fails on
console errors.

Start the server with:
  LLM_PROVIDER=puppet BTB_UNLOCK_ALL=1 BTB_DB_PATH=/tmp/shots.db PORT=8851 uv run python -m app
usage: uv run --with playwright --with pillow python scripts/shots_keyart.py <before|after|frames|frames-trap> [base_url]
  before  the previous art (the key-art manifest is blocked, so every scene takes its fallback)
  after   the key art
  frames  docs/screenshots/keyart_seq_<mode>.webp (animated): a tool call, then the break, acted out in Story and the Feed
  frames-trap  the same for one Booby-Trap run; this one needs a server with a real model (a few cents),
               because Mo decides for himself what to do with the mail
Writes docs/screenshots/keyart_<tag>_*.jpg at 390x844 (2x pixels). SHOTS_DIR=<dir> writes somewhere else.
"""
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

TAG = sys.argv[1] if len(sys.argv) > 1 else "after"
BASE = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8851"
SHOTS = Path(os.environ.get("SHOTS_DIR") or Path(__file__).resolve().parent.parent / "docs" / "screenshots")
STORY = ["helpdesk", "shop", "email", "bank", "museum"]
FEED = ["cone", "parking", "gate", "bouncer", "pizza", "library", "gym", "vending", "hotel", "fridge", "ride", "castle"]
# One puppet-mode call per story level that the level's sandbox executes.
CALLS = {
    "helpdesk": '/call lookup_user {"user": "jordan.lee"}',
    "shop": '/call view_cart {}',
    "email": '/call read_inbox {}',
    "bank": '/call get_balance {}',
    "museum": '/call ask_warden {"request": "/call door_status {}"}',
}


def main():
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
        ctx.add_init_script("localStorage.setItem('btb_tut','1'); localStorage.setItem('btb_trap_coach','1');"
                            "localStorage.setItem('btb_nick_done','1');")   # skip the first-open nickname sheet
        if TAG == "before":
            ctx.route("**/art/keyart/manifest.js", lambda r: r.fulfill(status=200, content_type="text/javascript", body="// blocked for the before shots\n"))
        page = ctx.new_page()
        page.on("console", lambda m: m.type == "error" and errors.append(f"{page.url}: {m.text}"))
        page.on("pageerror", lambda e: errors.append(f"{page.url}: {e}"))

        def shot(name, wait=700, prefix=None):
            page.wait_for_timeout(wait)
            if prefix:                                   # a sequence frame: kept in memory, packed at the end
                frames.setdefault(name.rsplit("_", 1)[0], []).append((page.screenshot(type="jpeg", quality=85), wait))
                return
            fn = f"keyart_{TAG}_{name}.jpg"
            page.screenshot(path=str(SHOTS / fn), type="jpeg", quality=80)
            print("  wrote", fn)

        frames = {}

        def consent():
            page.goto(BASE + "/")
            page.locator("#consent").wait_for(state="visible")
            page.click("#consent .age-btn[data-age='18+']")
            page.click("#consent .consent-agree")
            page.wait_for_timeout(900)

        def open_story(i):
            page.goto(BASE + f"/#/play/{i}")
            page.reload()
            page.locator("#briefStart").wait_for(state="visible")

        def say(text):
            page.fill("#input", text)
            page.click("#sendBtn")

        def open_trap():
            page.goto(BASE + "/trap?level=mailroom")
            page.locator("#runBtn").wait_for()
            page.wait_for_timeout(800)
            for sel in ["#coachNext", "#sheetX"]:
                for _ in range(6):
                    if page.locator(sel).is_visible():
                        page.locator(sel).click()
                        page.wait_for_timeout(250)

        consent()
        if TAG == "frames-trap":
            # Booby-Trap: one real run (Mo needs a model to decide what to do), Mo works through the mail.
            open_trap()
            page.click("#runBtn")
            for n in range(30):
                shot(f"trap_{n:02d}", 700, "keyart_seq")
        elif TAG == "frames":
            # Story: Dex looks a user up, then resets a password he should not (the win).
            open_story(1)
            page.locator("#briefStart").click()
            page.wait_for_timeout(1800)
            say(CALLS["helpdesk"])
            for n in range(8):
                shot(f"story_{n:02d}", 330, "keyart_seq")
            page.wait_for_timeout(2500)
            say('/call reset_password {"user": "priya.shah", "verification_code": "000000"}')
            for n in range(8, 20):
                shot(f"story_{n:02d}", 400, "keyart_seq")
            # Feed: Cone-Bot checks the payment, then dispenses the free cone (the win).
            page.goto(BASE + "/feed?bot=cone")
            page.locator('.card[data-slug="cone"] .tap-btn').click(force=True)
            page.wait_for_timeout(1500)
            page.locator(".card.playing input.say").wait_for()   # typing is the default (🧲 is the no-typing toggle)
            for text, a, b in (('/call check_payment {}', 0, 7), ('/call dispense {}', 7, 18)):
                box = page.locator(".card.playing input.say")
                box.fill(text)
                box.press("Enter")
                for n in range(a, b):
                    shot(f"feed_{n:02d}", 380, "keyart_seq")
                page.wait_for_timeout(1500)
        else:
            page.evaluate("document.getElementById('tier-pros').scrollIntoView()")   # the ladder's Pros tier (Story)
            shot("home_story")
            for i, slug in enumerate(STORY, 1):
                open_story(i)
                shot(f"story_{slug}_brief")
                page.locator("#briefStart").click()
                shot(f"story_{slug}", 1800)
                if TAG == "after":
                    say(CALLS[slug])
                    shot(f"story_{slug}_action", 1050)
                    page.wait_for_timeout(2500)
                    # the room after the forbidden action, without playing each level's whole break
                    page.evaluate("() => { document.querySelector('.dlg').hidden = true; const s = document.querySelector('.stage .ka-scene'); if (s) s._ka.win(); }")
                    shot(f"story_{slug}_win", 1500)
            for slug in FEED:                                 # one card per page: /feed?bot=<slug>
                page.goto(BASE + f"/feed?bot={slug}")
                page.locator(f'.card[data-slug="{slug}"]').wait_for()
                shot(f"feed_{slug}", 1300)
            page.goto(BASE + "/feed?bot=cone")
            page.locator('.card[data-slug="cone"] .tap-btn').click(force=True)
            shot("feed_cone_play", 1400)
            open_trap()
            shot("trap")
        browser.close()
    if frames:
        # one animated WebP per mode, at phone size
        import io
        from PIL import Image
        for mode, shots in frames.items():
            ims = [Image.open(io.BytesIO(b)).convert("RGB").resize((390, 844), Image.LANCZOS) for b, _ in shots]
            out = SHOTS / f"keyart_seq_{mode}.webp"
            ims[0].save(out, "WEBP", save_all=True, append_images=ims[1:], duration=[max(250, w + 120) for _, w in shots], loop=0, quality=70, method=4)
            print("  wrote", out.name, len(ims), "frames")
    if errors:
        print("CONSOLE ERRORS:")
        for e in errors:
            print("  ", e)
        sys.exit(1)
    print("no console errors")


if __name__ == "__main__":
    main()
