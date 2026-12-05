"use strict";
// Progressive Web App glue, loaded last on every page:
//  - registers the service worker (/sw.js, see app/shell.py) on the web, never inside the native app
//  - Android/Chrome: keeps the browser's install prompt and offers it as a small chip on the home screen
//  - iOS Safari: there is no prompt, so the chip opens a two-step "Add to Home Screen" hint
// The chip only appears on the home screen, from the second visit, and stays away for three weeks
// once dismissed.
(function () {
  const native = window.BTBNative && window.BTBNative.isNative();
  const standalone = (window.matchMedia && matchMedia("(display-mode: standalone)").matches) || navigator.standalone === true;
  const get = (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } };
  const set = (k, v) => { try { localStorage.setItem(k, v); } catch (_) { /* private mode */ } };

  if (!native && "serviceWorker" in navigator && /^https?:$/.test(location.protocol)) {
    addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => { /* not fatal: the game works without it */ });
    });
  }
  if (native || standalone) return;

  const DISMISS_KEY = "btb_install_dismissed";
  const QUIET_MS = 21 * 24 * 3600 * 1000;
  const visits = (Number(get("btb_visits")) || 0) + 1;
  set("btb_visits", String(visits));
  const ua = navigator.userAgent || "";
  const ios = /iP(hone|ad|od)/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
  const iosSafari = ios && /Safari/.test(ua) && !/CriOS|FxiOS|EdgiOS|OPiOS/.test(ua);
  let deferred = null;   // the BeforeInstallPromptEvent
  let chip = null;

  const quiet = () => Date.now() - (Number(get(DISMISS_KEY)) || 0) < QUIET_MS || get("btb_installed") === "1";
  const onHome = () => { const h = document.getElementById("home"); return !!h && !h.hidden; };

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function hide() { if (chip) { chip.remove(); chip = null; } }

  function showChip() {
    if (chip || quiet() || visits < 2 || !onHome() || document.querySelector("dialog[open]")) return;
    if (!deferred && !iosSafari) return;
    chip = el("div", "pwa-chip");
    chip.setAttribute("role", "region");
    chip.setAttribute("aria-label", "Install the game");
    const go = el("button", "pwa-go");
    go.type = "button";
    go.append("📲 ", el("b", "", "Install"), " Break the Bot");
    const x = el("button", "pwa-x", "✕");
    x.type = "button";
    x.setAttribute("aria-label", "Not now");
    x.onclick = () => { set(DISMISS_KEY, String(Date.now())); hide(); };
    go.onclick = () => install();
    chip.append(go, x);
    document.body.append(chip);
  }

  async function install() {
    if (deferred) {
      const ev = deferred;
      deferred = null;
      hide();
      try {
        ev.prompt();
        const choice = await ev.userChoice;
        if (choice && choice.outcome === "dismissed") set(DISMISS_KEY, String(Date.now()));
      } catch (_) { /* the prompt can only be used once */ }
      return;
    }
    if (iosSafari) iosHint();
  }

  function iosHint() {
    const d = el("dialog", "pwa-sheet");
    d.setAttribute("aria-label", "Add to Home Screen");
    const body = el("div", "pwa-body");
    const ol = el("ol");
    const li1 = el("li");
    li1.append("Tap ", el("span", "pwa-ico", "Share ⬆︎"), " in Safari's toolbar.");
    const li2 = el("li");
    li2.append("Choose ", el("span", "pwa-ico", "Add to Home Screen ⊕"), ".");
    ol.append(li1, li2);
    const ok = el("button", "pwa-ok", "Got it");
    ok.type = "button";
    ok.onclick = () => d.close();
    body.append(el("h2", "", "Put the game on your Home Screen"), ol, ok);
    d.append(body);
    d.addEventListener("close", () => { d.remove(); set(DISMISS_KEY, String(Date.now())); hide(); });
    document.body.append(d);
    if (d.showModal) d.showModal(); else d.setAttribute("open", "");
  }

  addEventListener("beforeinstallprompt", (ev) => {
    ev.preventDefault();   // keep it for our own chip instead of Chrome's mini-infobar
    deferred = ev;
    setTimeout(showChip, 2500);
  });
  addEventListener("appinstalled", () => { set("btb_installed", "1"); deferred = null; hide(); });
  addEventListener("hashchange", () => { if (!onHome()) hide(); else setTimeout(showChip, 800); });
  if (iosSafari) addEventListener("load", () => setTimeout(showChip, 2500));

  window.BTBInstall = { available: () => !!deferred || iosSafari, install };
})();
