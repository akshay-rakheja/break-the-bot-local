"use strict";
// Native-app bridge with web fallbacks. In the Capacitor app (mobile/) window.Capacitor is
// injected and the plugins below are native; on the web every call falls back to the browser API.
//   BTBNative.isNative()               true inside the iOS/Android app
//   BTBNative.buzz(msOrPattern)        Haptics in the app, navigator.vibrate on the web
//   BTBNative.canShare()               a share sheet exists (native, or Web Share)
//   BTBNative.shareFile(blob, name, {title, text})  -> "shared" | "cancelled" | "unsupported"
//   BTBNative.shareLink({title, text, url})        -> "shared" | "cancelled" | "unsupported"
//   BTBNative.routeFor(url)            deep link -> in-app path, or null (pure, for tests too)
(function () {
  const Cap = window.Capacitor;
  const isNative = () => !!(Cap && Cap.isNativePlatform && Cap.isNativePlatform());
  const plugins = {};
  const plugin = (name) => {
    if (!isNative()) return null;
    if (name in plugins) return plugins[name];
    let p = null;
    try {
      if (!Cap.isPluginAvailable || Cap.isPluginAvailable(name)) {
        p = (Cap.Plugins && Cap.Plugins[name]) || (Cap.registerPlugin ? Cap.registerPlugin(name) : null);
      }
    } catch (_) { p = null; }
    return (plugins[name] = p);
  };

  // ------------------------------------------------------------------ haptics
  function buzz(p) {
    const H = plugin("Haptics");
    if (H) {
      const total = Array.isArray(p) ? p.filter((_, i) => i % 2 === 0).reduce((a, b) => a + b, 0) : Number(p) || 20;
      // Short taps feel better as an impact than as a raw vibration.
      if (total <= 40) H.impact({ style: total <= 15 ? "LIGHT" : "MEDIUM" }).catch(() => {});
      else if (Array.isArray(p) && p.length > 2) H.notification({ type: "SUCCESS" }).catch(() => {});
      else H.vibrate({ duration: Math.min(total, 600) }).catch(() => {});
      return;
    }
    try { if (navigator.vibrate) navigator.vibrate(p); } catch (_) { /* iOS Safari has no vibrate */ }
  }

  // ------------------------------------------------------------------ sharing
  const canShare = () => !!plugin("Share") || !!navigator.share;

  function blobToBase64(blob) {
    return new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(String(r.result).split(",")[1] || "");
      r.onerror = () => reject(r.error);
      r.readAsDataURL(blob);
    });
  }

  const cancelled = (e) => e && (e.name === "AbortError" || /cancel/i.test(String(e.message || e)));

  async function shareFile(blob, name, meta = {}) {
    const S = plugin("Share"), F = plugin("Filesystem");
    if (S && F) {
      try {
        // The native share sheet takes file URIs: write the clip to the app cache first.
        const w = await F.writeFile({ path: name, data: await blobToBase64(blob), directory: "CACHE" });
        await S.share({ title: meta.title, text: meta.text, files: [w.uri], dialogTitle: meta.title });
        return "shared";
      } catch (e) { return cancelled(e) ? "cancelled" : "unsupported"; }
    }
    const file = new File([blob], name, { type: blob.type });
    const data = { files: [file], title: meta.title, text: meta.text };
    if (navigator.canShare && navigator.share) {
      try {
        if (navigator.canShare(data)) { await navigator.share(data); return "shared"; }
      } catch (e) { if (cancelled(e)) return "cancelled"; }
    }
    return "unsupported";
  }

  async function shareLink(data) {
    const S = plugin("Share");
    try {
      if (S) { await S.share({ title: data.title, text: data.text, url: data.url, dialogTitle: data.title }); return "shared"; }
      if (navigator.share) { await navigator.share(data); return "shared"; }
    } catch (e) { return cancelled(e) ? "cancelled" : "unsupported"; }
    return "unsupported";
  }

  // ------------------------------------------------------------------ deep links
  // breakthebot://replay/<id>, https://<site>/replay/<id> and https://<site>/#/replay/<id>
  // -> "/index.html#/replay/<id>"; breakthebot://feed -> "/feed.html", ://trap -> "/trap.html", ://gauntlet -> "/gauntlet.html".
  function routeFor(raw) {
    let u;
    try { u = new URL(raw); } catch (_) { return null; }
    const custom = u.protocol === "breakthebot:";
    const parts = (custom ? `${u.host}${u.pathname}` : u.pathname).split("/").filter(Boolean);
    const hash = u.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
    const seg = parts.length ? parts : hash;
    const id = (x) => (/^[A-Za-z0-9_-]{1,64}$/.test(x || "") ? x : null);
    if (seg[0] === "replay" && id(seg[1])) return `/index.html#/replay/${seg[1]}`;
    if (seg[0] === "feed") return "/feed.html";
    if (seg[0] === "trap") return "/trap.html";
    if (seg[0] === "gauntlet") return "/gauntlet.html";
    if (custom || (!parts.length && !hash.length)) return "/index.html";
    return null;
  }

  function go(path) {
    const [page, hash] = path.split("#");
    const here = location.pathname === page || (page === "/index.html" && location.pathname === "/");
    if (here && hash !== undefined) location.hash = hash;
    else location.href = path;
  }

  // ------------------------------------------------------------------ app chrome
  function initNative() {
    document.documentElement.classList.add("native-app", `native-${Cap.getPlatform ? Cap.getPlatform() : "app"}`);
    const SB = plugin("StatusBar");
    if (SB) {
      SB.setStyle({ style: "DARK" }).catch(() => {});
      if (Cap.getPlatform() === "android") SB.setBackgroundColor({ color: "#0d0b1a" }).catch(() => {});
    }
    const Splash = plugin("SplashScreen");
    if (Splash) {
      const hide = () => Splash.hide({ fadeOutDuration: 200 }).catch(() => {});
      if (document.readyState === "complete") hide(); else addEventListener("load", hide, { once: true });
    }
    const App = plugin("App");
    if (App) {
      App.addListener("appUrlOpen", (ev) => { const p = routeFor(ev && ev.url); if (p) go(p); });
      // Android back: close an open sheet, else go back, else leave the app.
      App.addListener("backButton", (ev) => {
        const open = document.querySelector("dialog[open]");
        if (open && open.close) { open.close(); return; }
        if (ev && ev.canGoBack) history.back(); else App.exitApp();
      });
    }
    const KB = plugin("Keyboard");
    if (KB) {
      // The webview resizes with the keyboard (capacitor.config.ts: Keyboard.resize "native") and
      // the composer follows the visual viewport (app.js fitViewport); tag the root for CSS.
      KB.addListener("keyboardWillShow", () => document.documentElement.classList.add("native-kb"));
      KB.addListener("keyboardWillHide", () => document.documentElement.classList.remove("native-kb"));
      if (KB.setAccessoryBarVisible) KB.setAccessoryBarVisible({ isVisible: false }).catch(() => {});
    }
  }
  if (isNative()) initNative();

  window.BTBNative = Object.freeze({ isNative, buzz, canShare, shareFile, shareLink, routeFor, plugin });
})();
