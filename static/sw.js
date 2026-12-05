"use strict";
// Break the Bot service worker. The server serves this file at /sw.js (app/shell.py) with two
// lines prepended: BTB_BUILD (a hash of static/, so every deploy gets a fresh cache) and
// BTB_PRECACHE (the files under static/). Strategy:
//   pages (navigations)  network; offline -> the offline screen (the game needs the live sandbox)
//   /api/*               network first; GETs of read-only lists fall back to the last copy
//   /static/*.js|.css    network first, cached copy when offline (keeps HTML and JS in step)
//   images/fonts/audio   cache first, refreshed in the background
/* global BTB_BUILD, BTB_PRECACHE */
const BUILD = typeof BTB_BUILD === "string" ? BTB_BUILD : "dev";
const SHELL = `btb-shell-${BUILD}`;
const RUNTIME = `btb-runtime-${BUILD}`;
const OFFLINE = "/static/offline.html";
const PRECACHE = typeof BTB_PRECACHE !== "undefined" ? BTB_PRECACHE : ["/", OFFLINE];
const API_CACHEABLE = /^\/api\/(status|levels|feed|feed\/zoo|trap|gauntlet|leaderboard)$/;

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(SHELL);
    // One missing file must not break the install: cache what we can.
    await Promise.all(PRECACHE.map((url) => cache.add(new Request(url, { cache: "reload" })).catch(() => {})));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) {
      if (key.startsWith("btb-") && key !== SHELL && key !== RUNTIME) await caches.delete(key);
    }
    await self.clients.claim();
  })());
});

const timeout = (ms) => new Promise((_, reject) => setTimeout(() => reject(new Error("timeout")), ms));

async function networkFirst(request, cacheName, { ms = 0, keep = true } = {}) {
  try {
    const res = await (ms ? Promise.race([fetch(request), timeout(ms)]) : fetch(request));
    if (keep && res.ok && res.type === "basic") {
      const copy = res.clone();
      caches.open(cacheName).then((c) => c.put(request, copy)).catch(() => {});
    }
    return res;
  } catch (e) {
    const hit = await caches.match(request, { ignoreSearch: true });
    if (hit) return hit;
    throw e;
  }
}

async function cacheFirst(request) {
  const hit = await caches.match(request);
  const refresh = fetch(request).then((res) => {
    if (res.ok && res.type === "basic") {
      const copy = res.clone();
      caches.open(RUNTIME).then((c) => c.put(request, copy)).catch(() => {});
    }
    return res;
  });
  if (hit) { refresh.catch(() => {}); return hit; }
  return refresh;
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;        // a cross-origin API base: leave it alone
  if (req.method !== "GET") return;                        // POSTs go straight to the network

  if (url.pathname.startsWith("/api/")) {
    const cacheable = API_CACHEABLE.test(url.pathname);
    event.respondWith(networkFirst(req, RUNTIME, { keep: cacheable }).catch(() =>
      new Response(JSON.stringify({ detail: "You're offline. Reconnect and try again." }),
        { status: 503, headers: { "Content-Type": "application/json" } })));
    return;
  }
  if (req.mode === "navigate") {
    event.respondWith(fetch(req).catch(async () =>
      (await caches.match(OFFLINE)) || new Response("You're offline.", { status: 503, headers: { "Content-Type": "text/plain" } })));
    return;
  }
  if (url.pathname.startsWith("/static/")) {
    const media = /\.(png|webp|jpg|jpeg|svg|gif|woff2?|mp3|ogg|wav)$/i.test(url.pathname);
    event.respondWith(media ? cacheFirst(req) : networkFirst(req, SHELL));
  }
});
