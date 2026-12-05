"use strict";
// Where the game's API lives. Loaded first on every page.
//   apiBase   ""  = same origin (the web app). The native app build (mobile/scripts/build-www.mjs)
//                   and the server (BTB_API_BASE) rewrite the one line below, nothing else.
//   publicUrl ""  = this page's origin. Used for share links and the clip watermark, so the
//                   app (served from capacitor://localhost) shares https://<the real site> links.
const BTB_CONFIG = {"apiBase": "", "publicUrl": ""};

(function () {
  const trim = (s) => String(s || "").replace(/\/+$/, "");
  const apiBase = trim(BTB_CONFIG.apiBase);
  const web = /^https?:$/.test(location.protocol) && !/^(localhost|127\.|\[::1\])/.test(location.hostname);
  const publicBase = trim(BTB_CONFIG.publicUrl) || (web || !apiBase ? location.origin : apiBase);
  // the native app has no server routing: /feed?bot=x -> /feed.html?bot=x, /#/ladder -> /index.html#/ladder
  const native = !!apiBase && !web && location.origin !== apiBase;
  const page = (url) => {
    const u = String(url || "/");
    if (!native) return u;
    return u.replace(/^\/(feed|trap|gauntlet)(?=[?#]|$)/, "/$1.html").replace(/^\/(?=[?#]|$)/, "/index.html");
  };
  window.BTB = Object.freeze({
    apiBase,
    // BTB.api("/api/levels") -> "https://api.example/api/levels" (or the same path, same-origin)
    api: (path) => apiBase + path,
    // BTB.page("/feed?bot=cone") -> where that page is (the native app's pages are .html files)
    page,
    // BTB.publicUrl("/#/replay/42") -> a link that works outside the app
    publicUrl: (path) => publicBase + (path || ""),
    publicHost: () => { try { return new URL(publicBase).host; } catch (_) { return ""; } },
  });
})();
