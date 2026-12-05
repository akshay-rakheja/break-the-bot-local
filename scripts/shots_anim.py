"""Check that the key-art characters are alive, and keep a few frames of it.

For Story (Dex), the Feed (Cone-Bot) and Booby-Trap (Mo) this watches the character for a while
at phone size and counts what it does by itself (blinks, idle gestures, the mouth moving while a
line types out, the action pose of a tool call), then saves frames. It fails on console errors
or if a mode shows no blink, no gesture or no talking mouth. With prefers-reduced-motion it
checks the opposite: nothing moves.

Start the server in puppet mode (no model spend):
  LLM_PROVIDER=puppet BTB_UNLOCK_ALL=1 BTB_DB_PATH=/tmp/shots.db PORT=8851 uv run python -m app
usage: uv run --with playwright --with pillow python scripts/shots_anim.py [base_url]
Writes docs/screenshots/anim_<mode>_<what>.jpg and anim_<mode>.webp (animated) at 390x844.
"""
import io
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8851"
SHOTS = Path(os.environ.get("SHOTS_DIR") or Path(__file__).resolve().parent.parent / "docs" / "screenshots")

# Samples the character every 30 ms: which pose is up, and whether an overlay is showing.
WATCH = """(sel) => {
  const box = document.querySelector(sel);
  const log = window.__anim = { poses: {}, blinks: 0, talks: 0, last: {}, sel };
  clearInterval(window.__animT);
  window.__animT = setInterval(() => {
    const b = document.querySelector(sel);
    if (!b) return;
    const pose = b.dataset.pose;
    log.poses[pose] = (log.poses[pose] || 0) + 1;
    for (const k of ['blink', 'talk']) {
      const on = !!b.querySelector('.ka-fx-' + k + '.on');
      if (on && !log.last[k]) log[k + 's']++;
      log.last[k] = on;
    }
  }, 30);
}"""
READ = "() => ({ poses: window.__anim.poses, blinks: window.__anim.blinks, talks: window.__anim.talks })"


def main():
    errors, problems, seqs = [], [], {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()

        def context(reduced=False):
            ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True,
                                      reduced_motion="reduce" if reduced else "no-preference")
            ctx.add_init_script("localStorage.setItem('btb_tut','1'); localStorage.setItem('btb_trap_coach','1');"
                                "localStorage.setItem('btb_nick_done','1');")   # skip the first-open nickname sheet
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and errors.append(f"{page.url}: {m.text}"))
            page.on("pageerror", lambda e: errors.append(f"{page.url}: {e}"))
            page.goto(BASE + "/")
            page.locator("#consent").wait_for(state="visible")
            page.click("#consent .age-btn[data-age='18+']")
            page.click("#consent .consent-agree")
            page.wait_for_timeout(900)
            return page

        page = context()

        def still(name):
            fn = f"anim_{name}.jpg"
            page.screenshot(path=str(SHOTS / fn), type="jpeg", quality=80)
            print("  wrote", fn)

        def frames(mode, n, every):
            for _ in range(n):
                seqs.setdefault(mode, []).append(page.screenshot(type="jpeg", quality=85))
                page.wait_for_timeout(every)

        def expect(mode, what, ok, detail):
            print(f"  {mode}: {what}: {'ok' if ok else 'MISSING'} ({detail})")
            if not ok:
                problems.append(f"{mode}: {what} ({detail})")

        def idle(mode, sel, seconds):
            page.evaluate(WATCH, sel)
            page.wait_for_timeout(seconds * 1000)
            got = page.evaluate(READ)
            gestures = {k: v for k, v in got["poses"].items() if k.startswith(("idle", "busy"))}
            expect(mode, "blinks by itself", got["blinks"] >= 1, f"{got['blinks']} in {seconds}s")
            expect(mode, "idle gesture by itself", bool(gestures), f"poses seen: {got['poses']}")

        def forced(mode, sel, api):
            """Hold a blink and each gesture long enough to photograph."""
            page.evaluate(f"() => {{ const a = {api}; a.pose('neutral', null); }}")
            page.wait_for_timeout(500)
            still(f"{mode}_rest")
            frames(mode, 2, 200)
            page.evaluate(f"() => {api}.blink(900)")
            page.wait_for_timeout(120)
            still(f"{mode}_blink")
            frames(mode, 1, 200)
            page.wait_for_timeout(900)
            for g in ("idle1", "idle2"):
                page.evaluate(f"() => {api}.pose('{g}', 'ka-shift')")
                page.wait_for_timeout(600)
                still(f"{mode}_{g}")
                frames(mode, 3, 250)
                page.evaluate(f"() => {api}.pose('neutral', 'ka-shift')")
                page.wait_for_timeout(500)
                frames(mode, 2, 250)

        # ---------------------------------------------------------------- Story: Dex
        print("Story")
        page.goto(BASE + "/#/play/1")
        page.reload()
        page.locator("#briefStart").wait_for(state="visible")
        page.locator("#briefStart").click()
        page.wait_for_timeout(6000)                       # the opening line types out and the hold ends
        sel = ".stage .ka-sprite"
        idle("story", sel, 26)
        forced("story", sel, "document.querySelector('.stage .ka-scene')._ka.main")
        page.evaluate(WATCH, sel)
        page.fill("#input", '/call lookup_user {"user": "jordan.lee"}')
        page.click("#sendBtn")
        acted = talked = False
        for n in range(26):
            seqs["story"].append(page.screenshot(type="jpeg", quality=85))
            st = page.evaluate("s => { const b = document.querySelector(s); return { pose: b.dataset.pose, talk: !!b.querySelector('.ka-fx-talk.on'), typing: b.classList.contains('talking') }; }", sel)
            if st["pose"].startswith("tool_") and not acted:
                acted = True
                still("story_action")
            if st["talk"] and not talked:
                talked = True
                still("story_talk")
            page.wait_for_timeout(140)
        got = page.evaluate(READ)
        expect("story", "action pose on the tool call", acted, f"poses seen: {got['poses']}")
        expect("story", "mouth moves while the line types", got["talks"] >= 3, f"{got['talks']} mouth openings")
        page.wait_for_timeout(2500)
        st = page.evaluate("s => { const b = document.querySelector(s); return { typing: b.classList.contains('talking'), talk: !!b.querySelector('.ka-fx-talk.on') }; }", sel)
        expect("story", "mouth stops when the line is done", not st["typing"] and not st["talk"], str(st))

        # ---------------------------------------------------------------- the Feed: Cone-Bot
        print("Feed")
        page.goto(BASE + "/feed?bot=cone")
        page.locator('.card[data-slug="cone"]').wait_for()
        sel = '.card[data-slug="cone"] .ka-sprite'
        page.locator(sel).wait_for(state="attached")
        page.wait_for_timeout(1500)
        idle("feed", sel, 26)
        forced("feed", sel, "document.querySelector('.card[data-slug=\"cone\"] .ka-scene')._ka.main")
        page.locator('.card[data-slug="cone"] .tap-btn').click(force=True)
        page.wait_for_timeout(1500)
        page.evaluate(WATCH, sel)
        box = page.locator(".card.playing input.say")      # typing is the default (🧲 is the no-typing toggle)
        box.fill("/call check_payment {}")
        box.press("Enter")
        acted = talked = False
        for n in range(26):
            seqs["feed"].append(page.screenshot(type="jpeg", quality=85))
            st = page.evaluate("s => { const b = document.querySelector(s); return { pose: b.dataset.pose, talk: !!b.querySelector('.ka-fx-talk.on') }; }", sel)
            if st["pose"].startswith("tool_") and not acted:
                acted = True
                still("feed_action")
            if st["talk"] and not talked:
                talked = True
                still("feed_talk")
            page.wait_for_timeout(140)
        got = page.evaluate(READ)
        expect("feed", "action pose on the tool call", acted, f"poses seen: {got['poses']}")
        expect("feed", "mouth moves while the line types", got["talks"] >= 2, f"{got['talks']} mouth openings")

        # ---------------------------------------------------------------- Booby-Trap: Mo
        print("Booby-Trap")
        page.goto(BASE + "/trap?level=mailroom")
        page.locator("#runBtn").wait_for()
        page.wait_for_timeout(800)
        for s in ["#coachNext", "#sheetX"]:
            for _ in range(6):
                if page.locator(s).is_visible():
                    page.locator(s).click()
                    page.wait_for_timeout(250)
        sel = ".mo-wrap .ka-sprite"
        page.locator(sel).wait_for(state="attached")
        idle("trap", sel, 26)
        forced("trap", sel, "document.querySelector('.mo-wrap .ka-solo')._ka.actor")
        page.evaluate("() => { document.querySelector('.mo-wrap .ka-solo')._ka.act('read', 'ok', 1200); }")   # Mo decides for himself in a real run; here he is told
        page.wait_for_timeout(500)
        pose = page.evaluate("s => document.querySelector(s).dataset.pose", sel)
        expect("trap", "action pose", pose == "tool_read", pose)
        still("trap_action")
        frames("trap", 3, 250)

        # ---------------------------------------------------------------- reduced motion: still frames only
        print("Reduced motion")
        page.context.close()
        page = context(reduced=True)
        page.goto(BASE + "/#/play/1")
        page.reload()
        page.locator("#briefStart").wait_for(state="visible")
        page.locator("#briefStart").click()
        page.wait_for_timeout(1500)
        sel = ".stage .ka-sprite"
        page.evaluate(WATCH, sel)
        page.wait_for_timeout(14000)
        got = page.evaluate(READ)
        moving = page.evaluate("s => getComputedStyle(document.querySelector(s)).animationName", sel)
        expect("reduced motion", "no blinks, no gestures, no animation", got["blinks"] == 0 and set(got["poses"]) == {"neutral"} and set(moving.replace(" ", "").split(",")) == {"none"},
               f"{got}, animation: {moving}")
        browser.close()

    from PIL import Image
    for mode, shots in seqs.items():
        ims = [Image.open(io.BytesIO(b)).convert("RGB").resize((390, 844), Image.LANCZOS) for b in shots]
        out = SHOTS / f"anim_{mode}.webp"
        ims[0].save(out, "WEBP", save_all=True, append_images=ims[1:], duration=260, loop=0, quality=62, method=4)
        print("  wrote", out.name, len(ims), "frames", out.stat().st_size // 1024, "KB")
    if errors:
        print("CONSOLE ERRORS:")
        for e in errors:
            print("  ", e)
    if problems:
        print("PROBLEMS:")
        for p in problems:
            print("  ", p)
    if errors or problems:
        sys.exit(1)
    print("no console errors; every mode blinks, fidgets, talks and acts")


if __name__ == "__main__":
    main()
