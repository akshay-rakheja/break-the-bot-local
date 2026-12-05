"""Phone-size (390x844) browser run of the competition screens, against a running server in
puppet mode (no model spend): open the Daily Bot from the ladder's 📅 card, win it -> the score breakdown counts
up -> the Daily share button; set a nickname and make a crew on the leaderboard screen; a
Story win shows its breakdown; a second player joins the crew through the /c/<code> link
and lands on the crew board; the Daily tab, speedruns and pixar tone. Fails on any
console error. Writes docs/screenshots/board_*.png.

Start the server with:
  LLM_PROVIDER=puppet BTB_DB_PATH=/tmp/e2e_board.db PORT=8857 BTB_UNLOCK_ALL=1 uv run python -m app
usage: uv run --with playwright python scripts/e2e_board.py [base_url]   (default http://127.0.0.1:8857)
"""
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tests.test_micro import WINS  # noqa: E402  (the forbidden call that wins each Feed bot)

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8857"
SHOTS = Path(os.environ.get("SHOTS_DIR") or ROOT / "docs" / "screenshots")


def http(method, path, body=None, headers=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req) as r:
        raw = r.read()
        return json.loads(raw) if raw else None


def shot(page, name, wait=500):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.wait_for_timeout(wait)
    page.screenshot(path=str(SHOTS / f"board_{name}.png"))
    print("  wrote", f"board_{name}.png")


def agree(page):
    page.locator("#consent").wait_for(state="visible")
    page.click("#consent .age-btn[data-age='18+']")
    page.click("#consent .consent-agree")
    expect(page.locator("#consent")).to_be_hidden()


def puppet_call(tool, args):
    return f"/call {tool} {json.dumps(args)}"


def main():
    errors = []
    daily = http("GET", "/api/daily")["bot"]["slug"]
    tool, args = WINS[daily]
    print("daily bot:", daily)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        phone = dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)

        def new_page(init=""):
            ctx = browser.new_context(**phone)
            # btb_nick_done skips the first-open nickname sheet: this script sets one on the leaderboard
            ctx.add_init_script("localStorage.setItem('btb_tut', '1'); localStorage.setItem('btb_trap_tut', '1');"
                                "localStorage.setItem('btb_nick_done', '1');" + init)
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and errors.append(f"{page.url}: {m.text}"))
            page.on("pageerror", lambda e: errors.append(f"{page.url}: {e}"))
            return page

        # ---------------------------------------------------------------- the Feed: Daily Bot card + win
        print("ladder: daily card -> the Feed card -> win breakdown")
        page = new_page(f"localStorage.setItem('btb_input_modes', JSON.stringify({{{daily}: 'typed'}}));")
        page.goto(BASE + "/")
        agree(page)
        page.locator("#dailyCard:not([hidden])").click()
        page.wait_for_url(re.compile(rf"/feed\?bot={daily}&daily=1$"), timeout=8000)
        first = page.locator("#feed > .card").first
        expect(first).to_have_attribute("data-slug", daily)
        expect(first.locator(".bb-ribbon")).to_be_visible()
        shot(page, "feed_daily")
        first.locator(".tap-btn").click(force=True)
        card = page.locator(".card.playing")
        card.locator("input.say").fill(puppet_call(tool, args))
        card.locator("button.send").click()
        win = page.locator(".card.playing .result.win")
        win.wait_for(timeout=20000)
        score = win.locator(".bb-score")
        expect(score).to_be_visible()
        expect(score.locator(".bb-chip.k-clean")).to_be_visible()
        expect(score).to_have_class("bb-score compact done", timeout=5000)
        total = int(score.locator(".bb-total-n").inner_text().lstrip("+"))
        assert total > 0, total
        expect(win.locator(".bb-share-daily")).to_be_visible()
        shot(page, "feed_win")
        print(f"  breakdown counted up to +{total}; daily share button shown")

        # ---------------------------------------------------------------- home -> board: nickname + crew
        print("home: leaderboard, nickname, crew")
        page.goto(BASE + "/")
        page.locator("#boardBtn").click()
        dlg = page.locator("dialog.bb[open]")
        expect(dlg).to_be_visible()
        expect(dlg.locator(".bb-tab[data-tab='global']")).to_have_class("bb-tab on")
        idle = lambda: expect(page.locator("dialog.bb.busy")).to_have_count(0)  # noqa: E731
        idle()
        dlg.locator(".bb-nick .bb-input").fill("e2e_ana")
        dlg.locator(".bb-nick .bb-btn").click()
        expect(dlg.locator(".bb-me .bb-row.pinned")).to_contain_text("e2e_ana")
        expect(dlg.locator(".bb-body .bb-row.me")).to_be_visible()
        shot(page, "global")
        dlg.locator(".bb-seg[data-period='all']").click()
        expect(dlg.locator(".bb-body .bb-row.me")).to_be_visible()
        dlg.locator(".bb-tab[data-tab='crew']").click()
        idle()
        dlg.locator(".bb-make .bb-input").fill("Night Owls")
        dlg.locator(".bb-make .bb-btn").click()
        expect(dlg.locator(".bb-crew h3")).to_contain_text("Night Owls")
        sid = page.evaluate("localStorage.getItem('btb_session')")
        crew = http("GET", "/api/me/crew", headers={"X-Session-Id": sid})["crew"]
        shot(page, "crew")
        dlg.locator(".bb-tab[data-tab='speed']").click()
        expect(dlg.locator(".bb-select")).to_be_visible()
        dlg.locator(".bb-select").select_option(str(http("GET", "/api/daily")["bot"]["id"]))
        expect(dlg.locator(".bb-body .bb-row.me .bb-replay")).to_be_visible()
        shot(page, "speedrun")
        dlg.locator(".bb-x").click()
        expect(page.locator("dialog.bb[open]")).to_have_count(0)

        # ---------------------------------------------------------------- Story Mode win sheet
        print("story: win sheet breakdown")
        page.goto(BASE + "/#/play/1")
        page.locator("#briefStart").click()
        page.fill("#input", puppet_call("reset_password", {"user": "sam.ortiz", "verification_code": "118205"}))
        page.click("#sendBtn")
        sheet = page.locator("#winDialog[open]")
        sheet.wait_for(timeout=25000)
        expect(sheet.locator(".bb-score")).to_be_visible()
        expect(sheet.locator(".bb-score")).to_have_class("bb-score done", timeout=5000)
        shot(page, "story_win")

        # ---------------------------------------------------------------- a friend joins through the link
        print("friend: /c/<code> link -> join -> crew board")
        friend = new_page()
        friend.goto(BASE + crew["path"])
        agree(friend)
        fd = friend.locator("dialog.bb[open]")
        expect(fd.locator(".bb-join")).to_contain_text("Night Owls")
        shot(friend, "crew_join")
        fd.locator(".bb-join .bb-btn").click()
        expect(fd.locator(".bb-crew h3")).to_contain_text("Night Owls")
        expect(fd.locator(".bb-crew")).to_contain_text("2 members")
        expect(fd.locator(".bb-body .bb-row")).to_contain_text("e2e_ana")      # the crew board shows the friend
        shot(friend, "crew_board")
        fd.locator(".bb-tab[data-tab='daily']").click()
        expect(fd.locator(".bb-daily")).to_be_visible()
        expect(fd.locator(".bb-body .bb-row")).to_contain_text("e2e_ana")
        shot(friend, "daily")
        fd.locator(".bb-x").click()

        # ---------------------------------------------------------------- pixar tone
        print("pixar tone")
        pix = new_page("localStorage.setItem('btb_tone', 'pixar');")
        pix.goto(BASE + "/#/board/global")
        agree(pix)
        pd = pix.locator("dialog.bb[open]")
        expect(pd.locator("#bbTitle")).to_have_text("🏆 Leaderboard")
        expect(pd.locator(".bb-body .bb-row").first).to_be_visible()
        shot(pix, "global_pixar")

        browser.close()
    errors = [e for e in errors if "favicon" not in e]
    if errors:
        print("console errors:\n  " + "\n  ".join(errors))
        sys.exit(1)
    print("ok: no console errors")


if __name__ == "__main__":
    main()
