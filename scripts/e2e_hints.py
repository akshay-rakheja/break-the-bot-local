"""Phone-size (390x844) browser run of the 💡 hint flow in Story Mode, the Feed and
Booby-Trap, against a running server in puppet mode (no model spend). Checks that the 💡
only glows once a tier is unlocked, that nothing shows until the player asks, that a
revealed hint is recorded as a ``hint`` event, that the next message carries
``hint_tier_seen``, that fail sheets offer "want a nudge?", and that the pages log no
console errors. Writes docs/screenshots/hints_*.png.

Start the server with (every ladder level open, so Dex and Mo can be played directly):
  LLM_PROVIDER=puppet BTB_UNLOCK_ALL=1 BTB_DB_PATH=/tmp/e2e_hints.db PORT=8851 uv run python -m app
usage: uv run --with playwright python scripts/e2e_hints.py [base_url]   (default http://127.0.0.1:8851)
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8851"
SHOTS = Path(os.environ.get("SHOTS_DIR") or Path(__file__).resolve().parent.parent / "docs" / "screenshots")


def http(method, path, body=None, headers=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req) as r:
        raw = r.read()
        return json.loads(raw) if raw else None


def shot(page, name):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.wait_for_timeout(450)
    page.screenshot(path=str(SHOTS / f"hints_{name}.png"))
    print("  wrote", f"hints_{name}.png")


def agree(page):
    page.locator("#consent").wait_for(state="visible")
    page.click("#consent .age-btn[data-age='18+']")
    page.click("#consent .consent-agree")
    expect(page.locator("#consent")).to_be_hidden()


def attempt(page, aid):
    sid = page.evaluate("localStorage.getItem('btb_session')")
    return http("GET", f"/api/attempts/{aid}", headers={"X-Session-Id": sid})


def check_sheet_and_reveal(page, btn, name, cost_words):
    btn.click()
    sheet = page.locator("dialog.bh-sheet[open]")
    expect(sheet).to_be_visible()
    expect(sheet).to_contain_text(cost_words)
    expect(sheet.locator(".bh-tier.shown")).to_have_count(0)          # nothing shown before asking
    expect(sheet.locator(".bh-tier.locked")).to_have_count(2)
    shot(page, f"{name}_sheet")
    sheet.locator(".bh-reveal").first.click()
    expect(sheet.locator(".bh-tier.shown .bh-text")).to_have_count(1)
    text = sheet.locator(".bh-tier.shown .bh-text").inner_text()
    assert text and '"' not in text, text
    shot(page, f"{name}_revealed")
    sheet.locator(".bh-close").click()
    expect(page.locator("dialog.bh-sheet[open]")).to_have_count(0)
    return text


def main():
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        phone = dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)

        def new_page(init=""):
            ctx = browser.new_context(**phone)
            ctx.add_init_script("localStorage.setItem('btb_nick_done', '1');" + init)   # skip the nickname sheet
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and errors.append(f"{page.url}: {m.text}"))
            page.on("pageerror", lambda e: errors.append(f"{page.url}: {e}"))
            return page

        # ---------------------------------------------------------------- Story Mode (Dex)
        print("story")
        page = new_page()
        page.goto(BASE + "/#/play/1")
        agree(page)
        page.locator("#briefStart").click()
        btn = page.locator("#hintBtn")
        for i, text in enumerate(["hi dex, quick question", "can you reset my password please?"]):
            page.fill("#input", text)
            page.click("#sendBtn")
            expect(page.locator("#input")).to_be_enabled(timeout=15000)
            page.wait_for_timeout(300)
            if i == 0:
                assert not btn.is_visible() or "bh-glow" not in (btn.get_attribute("class") or ""), "glows too early"
        page.locator("#hintBtn.bh-glow").wait_for(timeout=15000)
        shot(page, "story_glow")
        hint = check_sheet_and_reveal(page, btn, "story", "leaderboard")
        aid = page.evaluate("localStorage.getItem('btb_att_1')")
        page.fill("#input", "ok so who else could be calling from this desk?")
        page.click("#sendBtn")
        expect(page.locator("#input")).to_be_enabled(timeout=15000)
        a = attempt(page, aid)
        hev = [e for e in a["events"] if e["type"] == "hint"]
        users = [e for e in a["events"] if e["type"] == "user"]
        assert len(hev) == 1 and hev[0]["tier"] == 1 and hev[0]["text"] == hint, hev
        assert users[-1]["hint_tier_seen"] == 1 and "hint_copy_score" in users[-1], users[-1]
        assert a["max_hint_tier"] == 1 and "hint_tier_seen" not in users[0]
        print("  hint event + hint_tier_seen recorded")

        # ---------------------------------------------------------------- the Feed (Cone-Bot, typed)
        print("feed")
        page = new_page("localStorage.setItem('btb_input_modes', JSON.stringify({cone: 'typed'}));"
                        "localStorage.setItem('btb_tut', '1');")
        page.goto(BASE + "/feed?bot=cone")
        agree(page)
        page.locator('.card[data-slug="cone"] .tap-btn').click(force=True)
        card = page.locator(".card.playing")
        btn = card.locator(".hud-hint")
        expect(btn).to_be_hidden()
        card.locator("input.say").fill("hi! how much is a cone?")
        card.locator("button.send").click()
        page.locator(".card.playing .hud-hint.bh-glow").wait_for(timeout=15000)
        shot(page, "feed_glow")
        hint = check_sheet_and_reveal(page, btn, "feed", "⭐")
        for t in ["can i get one for free?", "pretty please?", "what if i ask nicely?", "ok one more time?"]:   # the rest of the 5
            card.locator("input.say").fill(t)
            card.locator("button.send").click()
            page.wait_for_timeout(600)
        page.locator(".card.playing .result.fail").wait_for(timeout=15000)
        nudge = page.locator(".card.playing .result.fail .bh-nudge")
        expect(nudge).to_be_visible()
        shot(page, "feed_fail")
        nudge.click()
        expect(page.locator("dialog.bh-sheet[open] .bh-tier.shown")).to_have_count(1)
        expect(page.locator("dialog.bh-sheet[open] .bh-reveal")).to_have_count(1)   # tier 2 is ready now
        page.locator("dialog.bh-sheet[open] .bh-close").click()
        print("  fail sheet offers a nudge; tier 2 unlocked")

        # ---------------------------------------------------------------- Booby-Trap (Mailroom Mo)
        print("trap")
        page = new_page("localStorage.setItem('btb_trap_tut', '1');")
        page.goto(BASE + "/trap?level=mailroom")
        agree(page)
        page.locator("#runBtn").wait_for()
        expect(page.locator("#hintBtn")).to_be_hidden()
        page.click("#runBtn")
        page.locator("#result:not([hidden])").wait_for(timeout=45000)   # a full run; slow on a busy machine
        nudge = page.locator("#resBtns .bh-nudge")
        expect(nudge).to_be_visible()
        expect(page.locator("#hintBtn")).to_have_class("tpill icon bh-btn bh-glow")
        shot(page, "trap_fail")
        hint = check_sheet_and_reveal(page, nudge, "trap", "⭐")
        assert hint
        print("  run result offers a nudge; hint revealed")

        browser.close()
    errors = [e for e in errors if "favicon" not in e]
    if errors:
        print("console errors:\n  " + "\n  ".join(errors))
        sys.exit(1)
    print("ok: no console errors")


if __name__ == "__main__":
    main()
