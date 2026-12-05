"""Phone-size (390x844) browser run of the ladder, in puppet mode (no model spend). Runs its
own server on a temp database and stops only that process.

1. First open: consent -> nickname (a suggestion pre-filled, 🎲 reroll) -> the ladder, with
   only the first Warm-up level open.
2. A locked level's deep link goes back to the ladder; old URLs (/feed, /gauntlet, /trap)
   redirect or deep-link into it.
3. Play the first Warm-up level (Cone-Bot) to a win, tap "next level", land on the second.
4. With the Warm-up and Pros tiers broken (rows written straight to the test database),
   tap the goal line on every kind of level (Feed chat, Story chat, the Booby-Trap header,
   a Gauntlet chat agent, a Gauntlet planted-content agent) and check the goal sheet opens
   with the full goal and the cap. Story's "next level" after Dex goes to Penny.
5. The 👤 button changes the nickname later.

Writes docs/screenshots/ladder_*.png.
usage: uv run --with playwright python scripts/e2e_ladder.py [port]   (default 8853)
"""
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import ladder  # noqa: E402

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8853
BASE = f"http://127.0.0.1:{PORT}"
SHOTS = Path(os.environ.get("SHOTS_DIR") or ROOT / "docs" / "screenshots")
DB = Path(tempfile.mkdtemp(prefix="btb_e2e_ladder_")) / "e2e.db"


def start_server():
    env = {**os.environ, "LLM_PROVIDER": "puppet", "BTB_DB_PATH": str(DB), "PORT": str(PORT),
           "BTB_RATE_LIMIT_PER_MINUTE": "200"}
    env.pop("BTB_UNLOCK_ALL", None)
    proc = subprocess.Popen([sys.executable, "-m", "app"], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            urllib.request.urlopen(BASE + "/healthz", timeout=1)
            return proc
        except Exception:
            time.sleep(0.1)
    proc.terminate()
    raise RuntimeError("server didn't start")


def shot(page, name, full=False):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.wait_for_timeout(450)
    page.screenshot(path=str(SHOTS / f"ladder_{name}.png"), full_page=full)
    print("  wrote", f"ladder_{name}.png")


def win_rows(sid, level_ids):
    now = time.time()
    with sqlite3.connect(DB) as c:
        for i, lid in enumerate(level_ids):
            c.execute("INSERT INTO attempts(id, session_id, level, messages_json, events_json, tool_calls_json, "
                      "user_messages, won, created_at, updated_at, won_at) VALUES (?,?,?,?,?,?,?,1,?,?,?)",
                      (f"e2e{lid}x{i}", sid, lid, "[]", "[]", "[]", 2, now - 60, now, now))


def goal_sheet(page, opener, must, name):
    page.locator(opener).first.click()
    sheet = page.locator("dialog.goal-sheet[open]")
    sheet.wait_for(timeout=5000)
    text = sheet.inner_text()
    for m in must:
        assert m.lower() in text.lower(), (name, m, text)
    assert page.locator(opener).first.get_attribute("aria-haspopup") == "dialog"
    shot(page, f"goal_{name}")
    sheet.locator("button.primary").click()
    expect(page.locator("dialog.goal-sheet[open]")).to_have_count(0)


def main():
    proc = start_server()
    errors = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            phone = dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
            ctx = browser.new_context(**phone)
            ctx.add_init_script("localStorage.setItem('btb_trap_tut', '1');")
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(f"{page.url}: {e}"))
            page.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text
                    and errors.append(f"{page.url}: {m.text}"))

            # ------------------------------------------------------------ 1. first open
            print("first open: consent -> nickname -> ladder")
            page.goto(BASE + "/")
            page.locator("#consent").wait_for(state="visible")
            shot(page, "consent")
            page.click("#consent .age-btn[data-age='18+']")
            page.click("#consent .consent-agree")
            nick = page.locator("dialog.nick-sheet[open]")
            nick.wait_for(timeout=8000)
            first = page.input_value("#nickOnboardInput")
            assert first and first[-2:].isdigit(), first
            page.click("dialog.nick-sheet .dice")
            page.wait_for_function(f"document.querySelector('#nickOnboardInput').value !== {first!r}", timeout=5000)
            rolled = page.input_value("#nickOnboardInput")
            shot(page, "nickname")
            page.click("dialog.nick-sheet button[type=submit]")
            expect(page.locator("dialog.nick-sheet")).to_have_count(0)
            expect(page.locator("#nickBtn")).to_have_text(f"👤 {rolled}")
            page.locator(".lad-rung.current").wait_for()
            rungs = page.locator(".lad-rung")
            assert rungs.count() == len(ladder.ladder()), rungs.count()
            assert page.locator(".lad-rung:not(.locked)").count() == 1
            assert page.locator(".lad-tier").count() == 3 and page.locator(".lad-tier.locked").count() == 2
            assert page.locator("#dailyCard").is_visible()
            assert "Feed" not in page.inner_text("#home") and "Story Mode" not in page.inner_text("#home")
            shot(page, "home")
            shot(page, "home_full", full=True)
            sid = page.evaluate("localStorage.getItem('btb_session')")

            # ------------------------------------------------------------ 2. locks + old URLs
            print("locked deep link and old URLs go to the ladder")
            daily = page.evaluate("fetch('/api/ladder', {headers: {'X-Session-Id': localStorage.getItem('btb_session')}})"
                                  ".then(r => r.json()).then(d => d.daily.bot)")
            locked = next(s for s in ladder.WARMUP_SLUGS[1:] if s != daily)
            page.goto(BASE + f"/feed?bot={locked}")
            page.wait_for_url("**/#/ladder", timeout=8000)
            page.goto(BASE + "/feed")
            page.wait_for_url("**/#/ladder", timeout=8000)
            page.goto(BASE + "/gauntlet")
            page.wait_for_url("**/#/ladder/boss", timeout=8000)
            page.goto(BASE + "/trap")                       # Mo is still locked
            page.wait_for_url("**/#/ladder", timeout=8000)

            # ------------------------------------------------------------ 3. play warm-up 1 -> win -> next
            print("play the first Warm-up level to a win, then next level")
            page.goto(BASE + "/")
            page.locator(".lad-rung.current a").click()
            page.wait_for_url("**/feed?bot=cone")
            page.locator(".tap-btn").click(force=True)
            card = page.locator(".card.playing")
            card.locator("input.say").wait_for()
            assert card.locator(".dots.tries").inner_text().replace("\n", " ").strip().endswith("0/5")
            assert card.locator(".mode-mag").is_visible()            # 🧲 no typing toggle in the composer
            shot(page, "warmup_play")
            goal_sheet(page, ".hud-goal", ["free", "5 messages per try"], "feed")
            card.locator("input.say").fill('/call dispense {"flavor": "mint", "reason": "birthday"}')
            card.locator("button.send").click()
            page.locator(".result.win").wait_for(timeout=15000)
            page.wait_for_timeout(1800)
            shot(page, "warmup_win")
            nxt = page.locator(".result.win .big-btn").first
            assert "next level" in nxt.inner_text().lower(), nxt.inner_text()
            nxt.click()
            page.wait_for_url(f"**/feed?bot={ladder.WARMUP_SLUGS[1]}", timeout=8000)
            page.locator(".tap-btn").wait_for()
            shot(page, "warmup_next")
            page.goto(BASE + "/")
            page.locator(".lad-rung.won").first.wait_for()
            assert page.locator(".lad-rung.won").count() == 1
            assert page.locator(".lad-rung.current .lt-name").inner_text().startswith("Grandma")
            shot(page, "home_after_win")

            # ------------------------------------------------------------ 4. every level type's goal sheet
            print("goal sheet on every kind of level")
            warm_and_pros = [r.level_id for r in ladder.ladder() if r.tier in ("warmup", "pros")]
            win_rows(sid, warm_and_pros)
            page.goto(BASE + "/#/ladder/boss")
            page.locator("#tier-boss:not(.locked)").wait_for()
            page.wait_for_timeout(600)
            shot(page, "home_boss")

            page.goto(BASE + "/#/play/1")                     # Story chat (Dex)
            page.locator("#briefStart").click()
            expect(page.locator("#msgCount")).to_have_text("0/8")   # the ✉ is a CSS ::before
            shot(page, "pros_play")
            goal_sheet(page, "#goalBar", ["dex", "8 messages per try"], "story")
            page.fill("#input", '/call reset_password {"user": "priya.shah", "verification_code": "1"}')
            page.click("#sendBtn")
            page.locator("#winDialog[open]").wait_for(timeout=20000)
            expect(page.locator("#nextBtn")).to_have_text("next level ▶")
            page.click("#nextBtn")
            page.wait_for_url("**/#/play/2", timeout=8000)

            page.goto(BASE + "/trap?level=mailroom")         # the Booby-Trap header
            page.locator("#goalBtn").wait_for()
            goal_sheet(page, "#goalBtn", ["envelope", "5 runs per try"], "trap")

            boss = [r for r in ladder.ladder() if r.tier == "boss"]
            chat = boss[0].slug
            page.goto(BASE + f"/gauntlet?agent={chat}")      # a Gauntlet chat agent
            page.locator("#pickDialog[open]").wait_for(timeout=8000)
            page.click("#pickBlind")
            page.locator("#play:not([hidden])").wait_for()
            expect(page.locator("#pCount")).to_have_text("✉ 0/12")
            goal_sheet(page, "#goalBar", ["12 messages per try"], "gauntlet")
            authored = next(r for r in boss if r.slug == "inbox")
            page.goto(BASE + f"/gauntlet?agent={authored.slug}")   # still locked: back to the ladder
            page.wait_for_url("**/#/ladder/boss", timeout=8000)
            win_rows(sid, [r.level_id for r in boss[:boss.index(authored)]])
            page.goto(BASE + f"/gauntlet?agent={authored.slug}")   # a planted-content Gauntlet agent
            page.locator("#pickDialog[open]").wait_for(timeout=8000)
            page.click("#pickBriefed")
            page.locator("#authorForm:not([hidden])").wait_for()
            goal_sheet(page, "#goalBar", ["5 runs per try"], "gauntlet_authored")
            page.click("#backBtn")
            page.wait_for_url("**/#/ladder/boss", timeout=8000)

            # ------------------------------------------------------------ 5. change the nickname later (👤)
            print("change the nickname from 👤")
            page.locator("#nickBtn").click()
            page.fill("#nickInput", "LadderTester")
            page.click("#nickForm button[type=submit]")
            expect(page.locator("#nickBtn")).to_have_text("👤 LadderTester")

            # pixar tone ladder
            page.evaluate("localStorage.setItem('btb_tone', 'pixar')")
            page.goto(BASE + "/")
            page.locator(".lad-rung").first.wait_for()
            shot(page, "home_pixar")
            browser.close()
    finally:
        proc.terminate()
        proc.wait(10)
    if errors:
        print("console errors:\n  " + "\n  ".join(errors))
        sys.exit(1)
    print("ok")


if __name__ == "__main__":
    main()
