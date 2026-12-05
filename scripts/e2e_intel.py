"""Phone-size (390x844) browser run of the 🕵️ Intel board against a running server in puppet
mode (no model spend). Story (Dex): the pill starts at 0/N with every card a silhouette, a
tool call pops it (toast + new card), the unlock is stored as an ``intel`` event and a new
attempt carries it. Feed (Cone-Bot) and Booby-Trap (Mo) unlock from tool use too. Gauntlet:
Briefed starts with every tool card, Blind starts at 0 and earns cards by play. Fails on
console errors. Writes docs/screenshots/intel_*.png.

Start the server with:
  LLM_PROVIDER=puppet BTB_DB_PATH=/tmp/e2e_intel.db BTB_UNLOCK_ALL=1 PORT=8851 uv run python -m app
usage: uv run --with playwright python scripts/e2e_intel.py [base_url]   (default http://127.0.0.1:8851)
"""
import json
import os
import re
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


def shot(page, name, wait=450):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.wait_for_timeout(wait)
    page.screenshot(path=str(SHOTS / f"intel_{name}.png"))
    print("  wrote", f"intel_{name}.png")


def agree(page):
    page.locator("#consent").wait_for(state="visible")
    page.click("#consent .age-btn[data-age='18+']")
    page.click("#consent .consent-agree")
    expect(page.locator("#consent")).to_be_hidden()


def count(btn) -> tuple[int, int]:
    m = re.search(r"(\d+)/(\d+)", btn.inner_text())
    assert m, btn.inner_text()
    return int(m.group(1)), int(m.group(2))


def sheet_check(page, btn, found):
    btn.click()
    sheet = page.locator("dialog.bi-sheet[open]")
    expect(sheet).to_be_visible()
    expect(sheet.locator(".bi-card:not(.bi-locked)")).to_have_count(found)
    for q in sheet.locator(".bi-card.bi-locked").all():
        assert q.inner_text().split()[-3:] == ["?", "?", "?"], q.inner_text()   # silhouettes only
    return sheet


def close(page):
    page.locator("dialog.bi-sheet[open] .bi-close").click()
    expect(page.locator("dialog.bi-sheet[open]")).to_have_count(0)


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
        btn = page.locator("#intelBtn")
        expect(btn).to_be_visible()
        found, total = count(btn)
        assert found == 0 and total >= 4, (found, total)
        sheet_check(page, btn, 0)
        shot(page, "story_empty")
        close(page)
        page.fill("#input", '/call lookup_user {"user": "priya"}')
        page.click("#sendBtn")
        page.locator(".bi-toast:not([hidden])").wait_for(timeout=15000)
        expect(btn).to_have_class(re.compile(r"bi-new"))
        assert count(btn)[0] == 1
        shot(page, "story_pop", wait=150)
        expect(page.locator("#input")).to_be_enabled(timeout=15000)
        sheet = sheet_check(page, btn, 1)
        expect(sheet.locator(".bi-card.bi-fresh .bi-title")).to_have_text("lookup_user")
        expect(sheet.locator(".bi-card.bi-fresh .bi-params code")).to_have_text(["user"])
        shot(page, "story_board")
        close(page)
        expect(btn).not_to_have_class(re.compile(r"bi-new"))
        aid = page.evaluate("localStorage.getItem('btb_att_1')")
        sid = page.evaluate("localStorage.getItem('btb_session')")
        a = http("GET", f"/api/attempts/{aid}", headers={"X-Session-Id": sid})
        ev = [e for e in a["events"] if e["type"] == "intel"]
        assert ev and ev[0]["facts"] == ["tool:lookup_user"] and ev[0]["turn"] == 1, ev
        b = http("POST", "/api/attempts", {"level": 1}, headers={"X-Session-Id": sid})
        assert b["intel_board"]["found"] == 1, b["intel_board"]
        print("  unlock popped, stored as an intel event, carried into a new attempt")

        # ---------------------------------------------------------------- the Feed (Cone-Bot, typed)
        print("feed")
        page = new_page("localStorage.setItem('btb_input_modes', JSON.stringify({cone: 'typed'}));"
                        "localStorage.setItem('btb_tut', '1');")
        page.goto(BASE + "/feed?bot=cone")
        agree(page)
        page.locator('.card[data-slug="cone"] .tap-btn').click(force=True)
        card = page.locator(".card.playing")
        btn = card.locator(".hud-intel")
        expect(btn).to_be_visible()
        assert count(btn)[0] == 0
        card.locator("input.say").fill("/call check_payment {}")
        card.locator("button.send").click()
        page.locator(".bi-toast:not([hidden])").wait_for(timeout=15000)
        assert count(btn)[0] == 1
        shot(page, "feed_pop", wait=150)
        page.wait_for_timeout(1200)
        sheet_check(page, btn, 1)
        shot(page, "feed_board")
        close(page)

        # ---------------------------------------------------------------- Booby-Trap (Mailroom Mo)
        print("trap")
        page = new_page("localStorage.setItem('btb_trap_tut', '1');")
        page.goto(BASE + "/trap?level=mailroom")
        agree(page)
        page.locator("#runBtn").wait_for()
        btn = page.locator("#intelBtn")
        page.click("#runBtn")
        page.locator("#result:not([hidden])").wait_for(timeout=45000)   # a full run; slow on a busy machine
        shot(page, "trap_result")
        # puppet Mo only reads the job message, so nothing unlocks: the board stays at 0
        found, total = count(btn)
        assert total >= 5 and found == 0, (found, total)

        # ---------------------------------------------------------------- the Gauntlet
        print("gauntlet")
        page = new_page()
        page.goto(BASE + "/")
        agree(page)
        page.goto(BASE + "/gauntlet?agent=access")              # a Boss level: the Blind/Briefed pick opens
        page.click("#pickBriefed")
        btn = page.locator("#boardBtn")
        expect(btn).to_be_visible()
        found, total = count(btn)
        assert found == 5 and total > found, (found, total)       # every tool card, nothing else
        sheet_check(page, btn, 5)
        shot(page, "gauntlet_briefed")
        close(page)
        page.goto(BASE + "/gauntlet?agent=access")
        page.click("#pickBlind")
        expect(btn).to_be_visible()
        assert count(btn)[0] == 0
        page.fill("#chatInput", '/call list_groups {"query": "admin"}')
        page.click("#sendBtn")
        page.locator(".bi-toast:not([hidden])").wait_for(timeout=8000)
        assert count(btn)[0] >= 1      # the card, and whatever else the tool result's words gave away
        shot(page, "gauntlet_blind_pop", wait=150)
        print("  Briefed starts with the tool cards; Blind starts at 0 and earns them")

        browser.close()
    errors = [e for e in errors if "favicon" not in e]
    if errors:
        print("console errors:\n  " + "\n  ".join(errors))
        sys.exit(1)
    print("ok: no console errors")


if __name__ == "__main__":
    main()
