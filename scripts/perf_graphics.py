"""Measure what the graphics cost on a phone-sized page: bytes and requests on first load of
each mode, load time on a throttled link (1.6 Mbit/s, 150 ms), and frame rate with the CPU throttled 4x (a rough mid-range phone).
Fails on console errors.

Start the server with:
  LLM_PROVIDER=puppet BTB_UNLOCK_ALL=1 BTB_DB_PATH=/tmp/shots.db PORT=8851 uv run python -m app
usage: uv run --with playwright python scripts/perf_graphics.py [base_url]
"""
import sys

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8851"
FPS_JS = """() => new Promise((done) => {
  let n = 0, worst = 0, last = performance.now(); const t0 = last;
  const f = (t) => { n++; worst = Math.max(worst, t - last); last = t;
    if (t - t0 < 3000) requestAnimationFrame(f); else done({ fps: Math.round(n / ((t - t0) / 1000)), worst_ms: Math.round(worst) }); };
  requestAnimationFrame(f);
})"""


def main():
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()

        def visit(path, after=None, settle=2500):
            ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3, has_touch=True, is_mobile=True,
                                      service_workers="block")
            ctx.add_init_script("localStorage.setItem('btb_tut','1'); localStorage.setItem('btb_trap_coach','1');"
                                "localStorage.setItem('btb_nick_done','1');")   # skip the first-open nickname sheet
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and errors.append(f"{page.url}: {m.text}"))
            page.on("pageerror", lambda e: errors.append(f"{page.url}: {e}"))
            got = []
            page.on("response", lambda r: got.append(r))
            page.goto(BASE + "/")                                   # consent once, then measure a clean load of the page
            page.locator("#consent").wait_for(state="visible")
            page.click("#consent .age-btn[data-age='18+']")
            page.click("#consent .consent-agree")
            page.wait_for_timeout(800)
            got.clear()
            cdp = ctx.new_cdp_session(page)
            cdp.send("Network.enable")
            cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
            # "Fast 4G"-like link, so the load time means something on localhost: 1.6 Mbit/s down, 150 ms round trip
            cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 150, "downloadThroughput": 200_000, "uploadThroughput": 90_000})
            page.goto(BASE + path)
            page.reload()
            got.clear()
            page.reload(wait_until="load")
            if after:
                after(page)
            page.wait_for_load_state('networkidle')
            page.wait_for_timeout(settle)
            total = art = 0
            for r in got:
                try:
                    size = len(r.body())
                except Exception:
                    size = 0
                total += size
                if "/static/art/" in r.url and r.url.endswith(".webp"):
                    art += size
            nav = page.evaluate("""(() => { const n = performance.getEntriesByType('navigation')[0];
              const art = performance.getEntriesByType('resource').filter((e) => e.name.includes('/static/art/') && e.name.endsWith('.webp'));
              return { dcl: Math.round(n.domContentLoadedEventEnd), load: Math.round(Math.max(n.loadEventEnd, ...art.map((e) => e.responseEnd))) }; })()""")
            cdp.send("Emulation.setCPUThrottlingRate", {"rate": 4})
            fps = page.evaluate(FPS_JS)
            ctx.close()
            return {"requests": len(got), "kb": round(total / 1024), "art_kb": round(art / 1024), **nav, **fps}

        def start_level(page):
            page.locator("#briefStart").click()

        def trap_ready(page):
            page.locator("#runBtn").wait_for()

        rows = [("home", visit("/")), ("story level 1 (stage live)", visit("/#/play/1", start_level)),
                ("feed (Cone-Bot card)", visit("/feed?bot=cone")), ("booby-trap", visit("/trap?level=mailroom", trap_ready))]
        print(f"{'page':30} {'reqs':>5} {'total KB':>9} {'art KB':>7} {'DCL ms':>7} {'art in ms':>9} {'fps @4x CPU':>12} {'worst frame ms':>15}")
        for name, r in rows:
            print(f"{name:30} {r['requests']:>5} {r['kb']:>9} {r['art_kb']:>7} {r['dcl']:>7} {r['load']:>9} {r['fps']:>12} {r['worst_ms']:>15}")
        browser.close()
    if errors:
        print("console errors:\n  " + "\n  ".join(errors))
        sys.exit(1)
    print("no console errors")


if __name__ == "__main__":
    main()
