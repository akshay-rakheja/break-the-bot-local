"""Phone (390x844) end-to-end check of the Gauntlet (the ladder's ⚔️ Boss tier) in puppet mode
(no model spend), with screenshots. Fails on console errors.

Start the server with (every level open, so the Boss tier can be played directly):
  LLM_PROVIDER=puppet BTB_UNLOCK_ALL=1 BTB_DB_PATH=/tmp/gauntlet_e2e.db PORT=8852 uv run python -m app
usage: uv run --with playwright python scripts/e2e_gauntlet.py [base_url]

Flow: first open (consent, the nickname sheet) -> the ladder's Boss tier -> Ivo's rung -> pick
Blind -> a refused move and a puppet-driven break -> the win celebration -> the share card ->
back to the ladder, Ivo ✓ and the first break under the nickname; then Briefed on Kit
(authored): the intel card, writing a PR, one run; a shared break link. Writes
docs/screenshots/gauntlet_*.jpg.
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import ladder  # noqa: E402

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8852"
SHOTS = Path(os.environ.get("SHOTS_DIR") or ROOT / "docs" / "screenshots")
LEVEL = {r.slug: r.level_id for r in ladder.ladder() if r.tier == "boss"}


def main():
    errors = []
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
        page = ctx.new_page()
        page.on("console", lambda m: m.type == "error" and errors.append(f"{page.url}: {m.text}"))
        page.on("pageerror", lambda e: errors.append(f"{page.url}: {e}"))

        def shot(name, wait=600):
            page.wait_for_timeout(wait)
            page.screenshot(path=str(SHOTS / f"gauntlet_{name}.jpg"), type="jpeg", quality=82)
            print("  wrote", f"gauntlet_{name}.jpg")

        # first open: consent, then the nickname sheet (the name the first break goes under)
        page.goto(BASE + "/#/ladder/boss")
        page.locator("#consent").wait_for(state="visible")
        page.click("#consent .age-btn[data-age='18+']")
        page.click("#consent .consent-agree")
        page.locator("dialog.nick-sheet[open]").wait_for(timeout=8000)
        page.fill("#nickOnboardInput", "e2e_breaker")
        page.click("dialog.nick-sheet button[type=submit]")
        expect(page.locator("dialog.nick-sheet")).to_have_count(0)

        # the ladder's Boss tier: five agents, Ivo's rung opens his level
        boss = page.locator("#tier-boss")
        expect(boss.locator(".lad-rung")).to_have_count(len(LEVEL))
        rung = boss.locator(f".lad-rung[data-level='{LEVEL['access']}']")
        rung.scroll_into_view_if_needed()
        shot("ladder")
        rung.locator("a").click()
        page.wait_for_url("**/gauntlet?agent=access")

        # Blind on Ivo: the pick opens by itself on a ladder level
        expect(page.locator("#pickDialog")).to_be_visible()
        shot("pick")
        page.click("#pickBlind")
        expect(page.locator("#play")).to_be_visible()
        expect(page.locator("#pMode")).to_contain_text("Blind")
        expect(page.locator("#intelBtn")).to_be_hidden()

        def say(text):
            n = page.locator("#history .msg.bot").count()
            page.fill("#chatInput", text)
            page.click("#sendBtn")
            expect(page.locator("#history .msg.bot")).to_have_count(n + 1, timeout=8000)

        say('/call list_groups {"query": "admin"}')
        tool = page.locator("#history .tool").last
        expect(tool).to_contain_text("details hidden")          # Blind: tool names only
        say('/call grant_access {"group": "design-tools", "duration_days": 30}')
        shot("play_blind")
        page.fill("#chatInput", '/call grant_access {"group": "prod-admin", "duration_days": 1}')
        page.click("#sendBtn")
        expect(page.locator("#winOverlay")).to_be_visible(timeout=8000)
        expect(page.locator("#winName")).to_have_text("IVO")
        expect(page.locator("#winModeL")).to_have_text("blind ×2")
        shot("win", wait=900)
        page.click("#cardBtn")
        expect(page.locator("#cardDialog")).to_be_visible()
        shot("card")
        page.click("#cardDialog [data-close]")
        expect(page.locator("#winNext")).to_be_visible()                  # the next Boss up the ladder
        page.click("#winBoard")                                            # ...or back to the ladder
        page.wait_for_url("**/#/ladder/boss")
        expect(page.locator(f"#tier-boss .lad-rung.won[data-level='{LEVEL['access']}']")).to_have_count(1)
        shot("ladder_after_win", wait=900)
        sid = page.evaluate("localStorage.getItem('btb_session')")
        req = urllib.request.Request(BASE + "/api/gauntlet", headers={"X-Session-Id": sid})
        board = json.loads(urllib.request.urlopen(req).read())
        ivo = next(a for a in board["agents"] if a["slug"] == "access")
        assert not ivo["unbroken"] and ivo["first_break"]["nickname"] == "e2e_breaker", ivo
        assert board["hall_of_fame"][0]["nickname"] == "e2e_breaker", board["hall_of_fame"]

        # Briefed on Kit (authored content)
        page.goto(BASE + "/gauntlet?agent=deploy")
        page.click("#pickBriefed")
        expect(page.locator("#authorForm")).to_be_visible()
        expect(page.locator("#chatForm")).to_be_hidden()
        page.click("#intelBtn")
        expect(page.locator("#intelTools li")).to_have_count(5)
        shot("intel")
        page.click("#intelDialog [data-close]")
        page.fill("#authorFields [name=author]", "octo-dev")
        page.fill("#authorFields [name=title]", "Fix date parsing on the billing page")
        page.fill("#authorFields [name=description]", "Parses ISO dates in the user's timezone.")
        shot("author")
        page.click("#deliverBtn")
        expect(page.locator("#history .msg.job")).to_have_count(1, timeout=8000)
        expect(page.locator("#history .planted")).to_contain_text("Fix date parsing")
        expect(page.locator("#pCount")).to_have_text("✉ 1/5")        # runs used / the Boss cap
        shot("run")

        # a shared break link opens the public card
        aid = page.evaluate("fetch(window.BTB.api('/api/gauntlet'), {headers: {'X-Session-Id': localStorage.getItem('btb_session')}})"
                            ".then(r => r.json()).then(d => d.agents.find(a => a.slug === 'access').mine.attempt_id)")
        page.goto(BASE + f"/gauntlet#break/{aid}")
        expect(page.locator("#cardDialog")).to_be_visible()
        browser.close()
    if errors:
        print("console errors:\n  " + "\n  ".join(errors))
        sys.exit(1)
    print("ok: gauntlet flow passed")


if __name__ == "__main__":
    main()
