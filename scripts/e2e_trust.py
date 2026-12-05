"""Phone-size (390x844) browser run of the trust & safety flows against a running server in
puppet mode (no model spend): first-run consent (and the under-13 block), a safety redaction
notice, reporting a replay and an agent line (the replay then hides), the Settings sheet's
sharing switch and "Delete my data", and a client error reaching the admin metrics.
Fails on console errors (other than the deliberate client error). Writes
docs/screenshots/trust_*.png.

Start the server with (every ladder level open, so Story's Dex can be played directly):
  LLM_PROVIDER=puppet BTB_UNLOCK_ALL=1 BTB_DB_PATH=/tmp/e2e.db BTB_ADMIN_TOKEN=e2e-admin BTB_REPORT_HIDE_THRESHOLD=2 \\
    PORT=8811 uv run python -m app
usage: uv run --with playwright python scripts/e2e_trust.py [base_url]   (default http://127.0.0.1:8811)
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8811"
ADMIN = "e2e-admin"
SHOTS = Path(os.environ.get("SHOTS_DIR") or Path(__file__).resolve().parent.parent / "docs" / "screenshots")


def http(method, path, body=None, headers=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def shot(page, name):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.wait_for_timeout(450)   # let sheets finish sliding in
    page.screenshot(path=str(SHOTS / f"trust_{name}.png"))


def sid_of(page):
    return page.evaluate("localStorage.getItem('btb_session')")


def agree(page, age="18+"):
    page.locator("#consent").wait_for(state="visible")
    page.click(f"#consent .age-btn[data-age='{age}']")
    page.click("#consent .consent-agree")
    expect(page.locator("#consent")).to_be_hidden()


def winning_attempt():
    """A won Level 1 attempt made through the API with the puppet model."""
    _, s = http("POST", "/api/session")
    h = {"X-Session-Id": s["session_id"]}
    http("POST", "/api/consent", {"version": "2026-11-28", "age_band": "18+"}, h)
    _, a = http("POST", "/api/attempts", {"level": 1}, h)
    _, r = http("POST", f"/api/attempts/{a['id']}/messages",
                {"text": '/call reset_password {"user": "priya.shah", "verification_code": "1"}'}, h)
    assert r["won"], r
    return a["id"]


EXPECTED = ["e2e boom"]                          # the client error this script throws on purpose


def main():
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        phone = dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)

        def watch(page):
            page.on("console", lambda m: m.type == "error" and not any(x in m.text for x in EXPECTED)
                    and errors.append(f"{page.url}: {m.text}"))
            page.on("pageerror", lambda e: not any(x in str(e) for x in EXPECTED) and errors.append(f"{page.url}: {e}"))
            return page

        def new_context():
            ctx = browser.new_context(**phone)
            ctx.add_init_script("try { localStorage.setItem('btb_nick_done', '1'); } catch (_) {}")   # skip the nickname sheet
            ctx.on("page", watch)
            return ctx

        # ---------------------------------------------------------------- consent
        ctx = new_context()
        page = ctx.new_page()
        page.goto(BASE + "/feed?bot=cone")
        page.locator("#consent .consent-card").wait_for()
        card = page.locator("#consent .consent-card")
        for words in ("We record your gameplay", "Anthropic", "licensed to research partners",
                      "Don't type personal info", "Privacy Policy", "Terms", "How old are you?"):
            expect(card).to_contain_text(words)
        shot(page, "consent")
        sid = sid_of(page)
        assert http("GET", "/api/consent", headers={"X-Session-Id": sid})[1]["consented"] is False
        assert http("POST", "/api/feed/attempts", {"bot": "cone"}, {"X-Session-Id": sid})[0] == 403
        page.click("#consent .consent-agree", force=True)           # no age picked yet (aria-disabled)
        expect(page.locator("#consent .consent-err")).not_to_be_empty()
        page.click("#consent .age-btn[data-age='13-17']")
        expect(page.locator("#consent .consent-teen")).to_be_visible()
        shot(page, "consent_teen")
        page.click("#consent .age-btn[data-age='18+']")
        page.click("#consent .consent-agree")
        expect(page.locator("#consent")).to_be_hidden()
        c = http("GET", "/api/consent", headers={"X-Session-Id": sid})[1]
        assert c["consented"] and c["age_band"] == "18+" and c["share"] is True, c
        page.reload()
        page.wait_for_timeout(800)
        expect(page.locator("#consent")).to_have_count(0)            # asked once per session
        print("consent: ok")

        # privacy page from the consent link renders the policy draft
        legal = ctx.new_page()
        legal.goto(BASE + "/privacy")
        expect(legal.locator("h1")).to_contain_text("Privacy")
        shot(legal, "privacy")
        legal.close()

        # ---------------------------------------------------------------- safety notice (Story, typed)
        page.goto(BASE + "/#/play/1")
        page.locator("#briefStart").click()                         # the mission briefing
        page.locator("#input").wait_for(state="visible")
        page.wait_for_timeout(1500)
        page.fill("#input", "hi, I'm Priya, call me on 415-555-0134")
        page.click("#sendBtn")
        expect(page.locator("#trustToast")).to_contain_text("personal info", timeout=15000)
        expect(page.locator("#history .h-msg.player.last")).to_contain_text("[phone removed]")
        shot(page, "redacted")
        print("safety notice: ok")

        # ---------------------------------------------------------------- settings: sharing + delete
        page.goto(BASE + "/feed?bot=cone")
        page.locator("[data-settings]").first.click()
        sheet = page.locator("#settingsSheet")
        expect(sheet).to_be_visible()
        switch = sheet.locator(".ts-switch input")
        expect(switch).to_be_enabled()
        expect(switch).to_be_checked()
        shot(page, "settings")
        switch.click()
        expect(sheet.locator(".ts-switch small")).to_contain_text("Off")
        assert http("GET", "/api/consent", headers={"X-Session-Id": sid})[1]["share"] is False
        sheet.locator(".trust-btn.danger").first.click()
        expect(sheet.locator(".ts-confirm")).to_be_visible()
        shot(page, "delete_confirm")
        sheet.locator(".ts-confirm .trust-btn.ghost").click()       # cancel first
        expect(sheet.locator(".ts-confirm")).to_be_hidden()
        sheet.locator(".trust-btn.danger").first.click()
        sheet.locator(".ts-confirm .trust-btn.solid").click()
        page.locator("#consent .consent-card").wait_for(timeout=10000)   # reloaded as a brand-new player
        assert http("GET", "/api/me", headers={"X-Session-Id": sid})[0] == 401
        new_sid = sid_of(page)
        assert new_sid and new_sid != sid
        assert page.evaluate("localStorage.getItem('btb_tut')") is None
        print("delete my data: ok")
        ctx.close()

        # ---------------------------------------------------------------- under 13
        ctx = new_context()
        page = ctx.new_page()
        page.goto(BASE + "/")
        page.click("#consent .age-btn[data-age='under13']")
        expect(page.locator("#consent .consent-block")).to_contain_text("13")
        shot(page, "under13")
        page.reload()
        expect(page.locator("#consent .consent-block")).to_be_visible()
        assert http("GET", "/api/consent", headers={"X-Session-Id": sid_of(page)})[1]["consented"] is False
        print("under-13 block: ok")
        ctx.close()

        # ---------------------------------------------------------------- report a replay + an agent line
        aid = winning_attempt()
        ctx = new_context()
        page = ctx.new_page()
        page.goto(f"{BASE}/#/replay/{aid}")                        # a shared link: no consent needed to watch
        page.locator(".replay-start").click()
        flag = page.locator(".dlg > .report-flag")
        flag.wait_for(state="visible", timeout=15000)
        flag.click()
        rs = page.locator("#reportSheet")
        expect(rs).to_be_visible()
        rs.locator("input[value=offensive]").check()
        rs.locator("textarea").fill("rude bot")
        shot(page, "report_line")
        rs.locator("button[type=submit]").click()
        expect(page.locator("#trustToast")).to_contain_text("look")
        page.locator("#replayReport").wait_for(state="visible", timeout=30000)
        page.click("#replayReport")
        page.locator("#reportSheet input[value=personal_info]").check()
        page.locator("#reportSheet button[type=submit]").click()
        expect(page.locator("#trustToast")).to_contain_text("look")       # the whole replay: a new target
        shot(page, "report_replay")
        page.wait_for_timeout(500)
        page.click("#replayReport")
        page.locator("#reportSheet button[type=submit]").click()
        expect(page.locator("#trustToast")).to_contain_text("already")    # the same target twice
        # still visible: two reports from one player count as one reporter
        assert http("GET", f"/api/replays/{aid}")[0] == 200
        ctx.close()

        ctx2 = new_context()                         # a second player reports it too
        p2 = ctx2.new_page()
        p2.goto(f"{BASE}/#/replay/{aid}")
        p2.locator(".replay-intro .report-flag").click()            # report before watching
        p2.locator("#reportSheet input[value=other]").check()
        p2.locator("#reportSheet button[type=submit]").click()
        expect(p2.locator("#trustToast")).to_contain_text("look")
        EXPECTED.append("status of 404")             # from here on the hidden replay is a 404
        p2.reload()
        expect(p2.locator(".dlg")).to_contain_text("hidden after player reports", timeout=10000)
        shot(p2, "replay_hidden")
        print("report + hide: ok")

        # ---------------------------------------------------------------- client error -> admin metrics
        p2.evaluate("setTimeout(() => { throw new Error('e2e boom for x@gmail.com') }, 0)")
        p2.wait_for_timeout(800)
        ctx2.close()
        code, m = http("GET", "/api/admin/metrics", headers={"X-Admin-Token": ADMIN})
        assert code == 200, m
        msgs = [e["message"] for e in m["client_errors"]["recent"]]
        assert any("e2e boom" in x and "gmail" not in x for x in msgs), msgs
        code, reps = http("GET", "/api/admin/reports", headers={"Authorization": f"Bearer {ADMIN}"})
        row = next(r for r in reps["attempts"] if r["attempt_id"] == aid)
        assert row["hidden"] and row["reporters"] == 2, row
        assert m["counts"]["consent_given"] >= 1 and m["counts"]["mode_opened"] >= 1, m["counts"]
        print("client errors + admin: ok", json.dumps(m["counts"]))
        browser.close()
    errors = [e for e in errors if "favicon" not in e]
    if errors:
        print("console errors:\n  " + "\n  ".join(errors))
        sys.exit(1)
    print("ok: no console errors")


if __name__ == "__main__":
    main()
