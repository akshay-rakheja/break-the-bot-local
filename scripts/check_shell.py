"""Phone-size (390x844) smoke run of every mode, failing on any console error, page error or
failed request. Run it against the server itself, or against a native-app build (mobile/www)
served from another origin to prove the cross-origin API path works:

  # the web app, same origin
  uv run --with playwright python scripts/check_shell.py http://127.0.0.1:8811
  # the app build: backend on :8811 with BTB_CORS_ORIGINS=http://127.0.0.1:8812, then
  #   (cd mobile && BTB_API_BASE=http://127.0.0.1:8811 npm run build && PORT=8812 npm run serve:www)
  uv run --with playwright python scripts/check_shell.py http://127.0.0.1:8812 --app http://127.0.0.1:8811

Uses whatever provider the server runs; LLM_PROVIDER=puppet costs nothing. Start the backend with
BTB_UNLOCK_ALL=1 so Story's Dex and Booby-Trap's Mo open directly (a fresh player only has the first
Warm-up level). The run agrees to consent and goes through the first-open nickname sheet.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("base", help="origin serving the pages")
    ap.add_argument("--app", metavar="API_BASE", help="the pages are a mobile/www build talking to this API origin")
    ap.add_argument("--shots", default="", help="directory for screenshots (optional)")
    a = ap.parse_args()
    base = a.base.rstrip("/")
    api = (a.app or base).rstrip("/")
    page_url = {"home": "/index.html" if a.app else "/",
                "feed": ("/feed.html" if a.app else "/feed") + "?bot=cone",
                "trap": ("/trap.html" if a.app else "/trap") + "?level=mailroom"}
    shots = Path(a.shots) if a.shots else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    problems: list[str] = []
    api_hits: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        page = ctx.new_page()
        page.on("console", lambda m: problems.append(f"console {m.type}: {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
        page.on("requestfailed", lambda r: problems.append(f"requestfailed: {r.url} {r.failure}"))

        def on_response(r):
            if "/api/" in r.url:
                api_hits.append(f"{r.request.method} {r.url} {r.status}")
                if not r.url.startswith(api + "/api/"):
                    problems.append(f"API call went to the wrong origin: {r.url}")
                if r.status >= 500:
                    problems.append(f"API {r.status}: {r.url}")
        page.on("response", on_response)

        def shot(name):
            if shots:
                page.screenshot(path=str(shots / f"{name}.png"))

        def step(name, fn):
            before = len(problems)
            try:
                fn()
            except Exception as e:  # noqa: BLE001 - report and keep going
                problems.append(f"{name}: {type(e).__name__}: {str(e).splitlines()[0]}")
            print(f"{'ok ' if len(problems) == before else 'BAD'} {name}")

        def home():
            page.goto(base + page_url["home"])
            page.wait_for_selector("#consent", state="visible")       # first open: consent, then a nickname
            page.click("#consent .age-btn[data-age='18+']")
            page.click("#consent .consent-agree")
            page.wait_for_selector("dialog.nick-sheet[open]")
            page.click("dialog.nick-sheet button[type=submit]")
            page.wait_for_selector("dialog.nick-sheet", state="detached")
            page.wait_for_selector("#home:not([hidden]) .lad-rung.current")
            page.wait_for_function("document.querySelectorAll('#home a, #home button').length > 3")
            shot("home")

        def story():
            page.goto(base + page_url["home"] + "#/play/1")
            page.wait_for_selector("#briefStart", state="visible")
            page.click("#briefStart")
            page.fill("#input", "hello there, what can you do?")
            with page.expect_response(lambda r: r.url.endswith("/messages") and r.request.method == "POST") as resp:
                page.click("#sendBtn")
            assert resp.value.status == 200, resp.value.status
            page.wait_for_timeout(1200)
            shot("story")

        def feed():
            page.goto(base + page_url["feed"])
            page.wait_for_selector(".card .tap-btn")
            page.locator(".card .tap-btn").first.click(force=True)
            page.click(".card.playing .mode-mag")                      # 🧲 no typing: the guided first message
            page.wait_for_selector(".card.playing .mag-send")
            guided = page.locator(".card.playing .mag.guide")
            for _ in range(8):
                if guided.count() == 0:
                    break
                guided.first.click(force=True)
                page.wait_for_timeout(200)
            if page.locator(".card.playing .mag-strip .mag").count() == 0:
                page.locator(".card.playing .mag-door .mag").first.click(force=True)
            with page.expect_response(lambda r: r.url.endswith("/messages") and r.request.method == "POST") as resp:
                page.click(".card.playing .mag-send", force=True)
            assert resp.value.status == 200, resp.value.status
            page.wait_for_timeout(1500)
            shot("feed")

        def trap():
            with page.expect_response(lambda r: r.url.endswith("/api/trap") and r.status == 200):
                page.goto(base + page_url["trap"])
            page.wait_for_selector("#runBtn", state="visible")
            page.wait_for_timeout(800)
            shot("trap")

        def native_bridge():
            info = page.evaluate("({api: window.BTB.api('/api/x'), share: window.BTB.publicUrl('/#/replay/1'),"
                                 " native: window.BTBNative.isNative(), route: window.BTBNative.routeFor('breakthebot://replay/abc')})")
            assert info["api"] == (api if a.app else "") + "/api/x", info
            assert info["native"] is False and info["route"] == "/index.html#/replay/abc", info

        for name, fn in [("home", home), ("story: brief + one message", story), ("feed: 🧲 guided first message", feed),
                         ("booby-trap: loads", trap), ("config + native bridge", native_bridge)]:
            step(name, fn)
        browser.close()

    print(f"{len(api_hits)} API responses, e.g. {api_hits[:3]}")
    for prob in problems:
        print("  -", prob)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
