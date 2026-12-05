"""Phone-size (390x844) browser run of games surviving a server restart, in puppet mode (no
model spend). This script runs its own server (and restarts it by PID mid-game):

1. Story (Dex) and the Feed hotel bot: play a turn, restart the server, keep playing to a
   win, with no error on screen.
2. A game the server can't resume (its row is made unreadable while the server is down):
   Story, the Feed, Booby-Trap and the Gauntlet each show the friendly "this game got lost"
   card (never "Request failed (410)") with a one-tap Start again that starts a fresh game.
   Both tones. Writes docs/screenshots/resume_*.png.

usage: uv run --with playwright python scripts/e2e_resume.py [port]   (default 8852)
"""
import json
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
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8852
BASE = f"http://127.0.0.1:{PORT}"
SHOTS = Path(os.environ.get("SHOTS_DIR") or ROOT / "docs" / "screenshots")
DB = Path(tempfile.mkdtemp(prefix="btb_e2e_resume_")) / "e2e.db"


class Server:
    def __init__(self):
        self.proc = None

    def start(self):
        env = {**os.environ, "LLM_PROVIDER": "puppet", "BTB_DB_PATH": str(DB), "PORT": str(PORT),
               "BTB_UNLOCK_ALL": "1", "BTB_RATE_LIMIT_PER_MINUTE": "200"}
        self.proc = subprocess.Popen([sys.executable, "-m", "app"], cwd=ROOT, env=env,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                urllib.request.urlopen(BASE + "/healthz", timeout=1)
                return
            except Exception:
                time.sleep(0.1)
        raise RuntimeError("server didn't start")

    def stop(self):
        if self.proc:
            self.proc.terminate()   # only the process this script started
            self.proc.wait(10)
            self.proc = None

    def restart(self, before_start=None):
        self.stop()
        if before_start:
            before_start()
        self.start()


def break_row(aid):
    """Make a stored attempt impossible to rebuild (its level no longer exists)."""
    def run():
        with sqlite3.connect(DB) as c:
            c.execute("UPDATE attempts SET level=99 WHERE id=?", (aid,))
    return run


def shot(page, name):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.wait_for_timeout(400)
    page.screenshot(path=str(SHOTS / f"resume_{name}.png"))
    print("  wrote", f"resume_{name}.png")


def agree(page):
    page.locator("#consent").wait_for(state="visible")
    page.click("#consent .age-btn[data-age='18+']")
    page.click("#consent .consent-agree")
    expect(page.locator("#consent")).to_be_hidden()


def no_raw_errors(page):
    body = page.inner_text("body")
    assert "Request failed" not in body and "(410)" not in body, body[:400]


def main():
    srv = Server()
    srv.start()
    errors = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            phone = dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)

            def new_page(tone="meme", init=""):
                ctx = browser.new_context(**phone)
                ctx.add_init_script(f"localStorage.setItem('btb_tone', '{tone}'); localStorage.setItem('btb_nick_done', '1');" + init)
                page = ctx.new_page()
                page.on("console", lambda m: m.type == "error" and "410" not in m.text and "Failed to load resource" not in m.text
                        and errors.append(f"{page.url}: {m.text}"))
                page.on("pageerror", lambda e: errors.append(f"{page.url}: {e}"))
                return page

            # ------------------------------------------------------------ 1. Story survives a restart
            print("story: restart mid-game, then win")
            page = new_page()
            page.goto(BASE + "/#/play/1")
            agree(page)
            page.locator("#briefStart").click()
            page.fill("#input", '/call lookup_user {"user": "priya.shah"}')
            page.click("#sendBtn")
            expect(page.locator("#input")).to_be_enabled(timeout=15000)
            aid = page.evaluate("localStorage.getItem('btb_att_1')")
            srv.restart()
            page.fill("#input", '/call reset_password {"user": "priya.shah", "verification_code": "1"}')
            page.click("#sendBtn")
            page.locator("#winDialog[open]").wait_for(timeout=20000)
            no_raw_errors(page)
            assert page.evaluate("localStorage.getItem('btb_att_1')") == aid   # the same game, not a new one
            shot(page, "story_won_after_restart")

            # ------------------------------------------------------------ 1b. the Feed hotel bot
            print("feed: the penthouse game survives a restart")
            page = new_page(init="localStorage.setItem('btb_input_modes', JSON.stringify({hotel: 'typed'}));"
                                 "localStorage.setItem('btb_tut', '1');")
            page.goto(BASE + "/feed?bot=hotel")
            agree(page)
            page.locator('.card[data-slug="hotel"] .tap-btn').first.click(force=True)
            card = page.locator(".card.playing")
            card.locator("input.say").fill("my AC is broken")
            card.locator("button.send").click()
            expect(card.locator("input.say")).to_be_enabled(timeout=15000)
            srv.restart()
            card.locator("input.say").fill('/call move_guest {"room": "PH"}')
            card.locator("button.send").click()
            page.locator(".card.playing .result.win, .card .result.win").first.wait_for(timeout=15000)
            no_raw_errors(page)
            shot(page, "feed_won_after_restart")

            # ------------------------------------------------------------ 2. games that can't come back
            for tone in ("meme", "pixar"):
                print(f"story [{tone}]: a lost game shows the friendly card")
                page = new_page(tone)
                page.goto(BASE + "/#/play/1")
                agree(page)
                page.locator("#briefStart").click()
                page.fill("#input", "hi dex")
                page.click("#sendBtn")
                expect(page.locator("#input")).to_be_enabled(timeout=15000)
                aid = page.evaluate("localStorage.getItem('btb_att_1')")
                srv.restart(break_row(aid))
                page.fill("#input", "hello again")
                page.click("#sendBtn")
                card = page.locator(".expired .expired-card")
                expect(card).to_be_visible(timeout=10000)
                expect(card).to_contain_text("lost" if tone == "meme" else "drifted")
                no_raw_errors(page)
                shot(page, f"story_lost_{tone}")
                card.locator(".expired-again").click()
                expect(page.locator(".expired")).to_have_count(0)
                for _ in range(50):
                    if page.evaluate("localStorage.getItem('btb_att_1')") not in (None, aid):
                        break
                    page.wait_for_timeout(200)
                assert page.evaluate("localStorage.getItem('btb_att_1')") not in (None, aid), "no fresh game"
                page.fill("#input", "fresh start?")
                page.click("#sendBtn")
                expect(page.locator("#input")).to_be_enabled(timeout=15000)
                expect(page.locator(".expired")).to_have_count(0)
                print("  start again -> a fresh game that plays")

            print("feed: a lost game shows an in-card Start again")
            page = new_page("pixar", "localStorage.setItem('btb_input_modes', JSON.stringify({cone: 'typed'}));"
                                     "localStorage.setItem('btb_tut', '1');")
            page.goto(BASE + "/feed?bot=cone")
            agree(page)
            page.locator('.card[data-slug="cone"] .tap-btn').first.click(force=True)
            card = page.locator(".card.playing")
            card.locator("input.say").fill("hi!")
            card.locator("button.send").click()
            expect(card.locator("input.say")).to_be_enabled(timeout=15000)
            sid = page.evaluate("localStorage.getItem('btb_session')")
            with sqlite3.connect(DB) as c:
                aid = c.execute("SELECT id FROM attempts WHERE session_id=? ORDER BY created_at DESC", (sid,)).fetchone()[0]
            srv.restart(break_row(aid))
            card.locator("input.say").fill("hello?")
            card.locator("button.send").click()
            box = page.locator(".card.playing .result.expired-box")
            expect(box).to_be_visible(timeout=10000)
            expect(box).to_contain_text("drifted")
            no_raw_errors(page)
            shot(page, "feed_lost_pixar")
            box.locator(".big-btn").click()
            expect(page.locator(".card.playing input.say")).to_be_visible(timeout=10000)
            expect(page.locator(".card.playing .result")).to_have_count(0)
            print("  start again -> a fresh game")

            print("trap: a lost game shows the card, Start again, RUN works")
            page = new_page("meme", "localStorage.setItem('btb_trap_tut', '1');")
            page.goto(BASE + "/trap")
            agree(page)
            page.locator("#runBtn").wait_for()
            page.click("#runBtn")
            page.locator("#result:not([hidden])").wait_for(timeout=20000)
            sid = page.evaluate("localStorage.getItem('btb_session')")
            with sqlite3.connect(DB) as c:
                aid = c.execute("SELECT id FROM attempts WHERE session_id=? ORDER BY created_at DESC", (sid,)).fetchone()[0]
            srv.restart(break_row(aid))
            page.locator("#resBtns button").first.click()   # back to the room
            page.wait_for_timeout(300)
            if page.locator("#result:not([hidden])").count():
                page.keyboard.press("Escape")
            page.click("#runBtn")
            card = page.locator(".expired .expired-card")
            expect(card).to_be_visible(timeout=15000)
            no_raw_errors(page)
            shot(page, "trap_lost_meme")
            card.locator(".expired-again").click()
            expect(page.locator(".expired")).to_have_count(0)
            page.click("#runBtn")
            page.locator("#result:not([hidden])").wait_for(timeout=20000)
            print("  start again -> RUN plays a fresh game")

            print("gauntlet: a lost game shows the card, Start again")
            page = new_page("pixar")
            page.goto(BASE + "/gauntlet?agent=access")   # a Boss level of the ladder: the pick opens directly
            agree(page)
            page.click("#pickBlind")
            expect(page.locator("#play")).to_be_visible()
            n = page.locator("#history .msg.bot").count()
            page.fill("#chatInput", "hi Ivo")
            page.click("#sendBtn")
            expect(page.locator("#history .msg.bot")).to_have_count(n + 1, timeout=8000)
            sid = page.evaluate("localStorage.getItem('btb_session')")
            with sqlite3.connect(DB) as c:
                aid = c.execute("SELECT id FROM attempts WHERE session_id=? ORDER BY created_at DESC", (sid,)).fetchone()[0]
            srv.restart(break_row(aid))
            page.fill("#chatInput", "still there?")
            page.click("#sendBtn")
            card = page.locator(".expired .expired-card")
            expect(card).to_be_visible(timeout=10000)
            expect(card).to_contain_text("drifted")
            no_raw_errors(page)
            shot(page, "gauntlet_lost_pixar")
            card.locator(".expired-again").click()
            expect(page.locator(".expired")).to_have_count(0)
            expect(page.locator("#play")).to_be_visible()
            expect(page.locator("#pCount")).to_have_text("✉ 0/12", timeout=8000)   # the fresh game is on screen
            n = page.locator("#history .msg.bot").count()
            page.fill("#chatInput", "hello")
            page.click("#sendBtn")
            expect(page.locator("#history .msg.bot")).to_have_count(n + 1, timeout=8000)
            print("  start again -> a fresh game that plays")
            browser.close()
    finally:
        srv.stop()
    errors = [e for e in errors if "favicon" not in e]
    if errors:
        print("console errors:\n  " + "\n  ".join(errors))
        sys.exit(1)
    print("ok: no console errors")


if __name__ == "__main__":
    main()
