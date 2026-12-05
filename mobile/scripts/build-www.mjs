#!/usr/bin/env node
// Copies the web game (../static) into ./www for Capacitor, pointed at a hosted backend.
//
//   BTB_API_BASE=https://break-the-bot.fly.dev npm run build
//
// Env:
//   BTB_API_BASE    (required) scheme://host[:port] of the backend the app talks to
//   BTB_PUBLIC_URL  (optional) site used in share links / the clip watermark; default = BTB_API_BASE
// Layout: www/index.html, www/feed.html, www/trap.html, www/gauntlet.html (pages; links rewritten from /feed to
// /feed.html since there is no server routing in the app) and www/static/** (assets, unchanged
// except static/config.js, whose one settings line gets the API base). Each page also gets a
// <meta> CSP mirroring the server's, with the API base in connect-src.
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { execSync } from "node:child_process";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const MOBILE = resolve(here, "..");
const STATIC = resolve(MOBILE, "../static");
const WWW = process.env.BTB_WWW_DIR ? resolve(process.env.BTB_WWW_DIR) : join(MOBILE, "www");
const PAGES = ["index", "feed", "trap", "gauntlet"];
// Web-only files (PWA install/offline) and the pages, which go to the www root instead.
const SKIP = ["screenshots", "icons/splash", "sw.js", "offline.html", "offline.js", "pwa.js", "pwa.css",
  "index.html", "feed.html", "trap.html", "gauntlet.html"];
const ORIGIN = /^https?:\/\/[A-Za-z0-9.-]+(:\d{1,5})?$/;

export function origin(name, value, required) {
  const v = String(value || "").trim().replace(/\/+$/, "");
  if (!v) {
    if (required) throw new Error(`${name} is required, e.g. ${name}=https://break-the-bot.fly.dev`);
    return "";
  }
  if (!ORIGIN.test(v)) throw new Error(`${name} must be scheme://host[:port], got ${JSON.stringify(v)}`);
  return v;
}

export function csp(apiBase) {
  return [
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    "media-src 'self' data: blob:",
    `connect-src 'self' ${apiBase}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
  ].join("; ");
}

export function rewritePage(html, apiBase) {
  let out = html.replace(/(href=")\/(feed|trap|gauntlet)(["#?])/g, "$1/$2.html$3");
  // The app has no web manifest, PWA install chip/service worker or iOS PWA launch images:
  // the store install and the native splash cover those.
  out = out.replace(/^\s*<link rel="(manifest|apple-touch-startup-image)"[^>]*>\n/gm, "");
  out = out.replace(/^\s*<link rel="stylesheet" href="\/static\/pwa\.css">\n/gm, "");
  out = out.replace(/^\s*<script src="\/static\/pwa\.js"><\/script>\n/gm, "");
  out = out.replace(/<meta charset="utf-8">/i,
    `<meta charset="utf-8">\n  <meta http-equiv="Content-Security-Policy" content="${csp(apiBase)}">`);
  return out;
}

export function rewriteConfig(js, apiBase, publicUrl) {
  const line = `const BTB_CONFIG = ${JSON.stringify({ apiBase, publicUrl })};`;
  const out = js.replace(/^const BTB_CONFIG = .*;$/m, line);
  if (out === js && !js.includes(line)) throw new Error("static/config.js: BTB_CONFIG line not found");
  return out;
}

function gitSha() {
  try { return execSync("git rev-parse --short HEAD", { cwd: MOBILE, stdio: ["ignore", "pipe", "ignore"] }).toString().trim(); }
  catch (_) { return "unknown"; }
}

export function build() {
  const apiBase = origin("BTB_API_BASE", process.env.BTB_API_BASE, true);
  const publicUrl = origin("BTB_PUBLIC_URL", process.env.BTB_PUBLIC_URL, false) || apiBase;
  rmSync(WWW, { recursive: true, force: true });
  mkdirSync(WWW, { recursive: true });
  cpSync(STATIC, join(WWW, "static"), {
    recursive: true,
    filter: (src) => !SKIP.some((s) => src === join(STATIC, s) || src.startsWith(join(STATIC, s) + "/")),
  });
  for (const page of PAGES) {
    const src = join(STATIC, `${page}.html`);
    if (!existsSync(src)) throw new Error(`missing ${src}`);
    writeFileSync(join(WWW, `${page}.html`), rewritePage(readFileSync(src, "utf8"), apiBase));
  }
  const cfg = join(WWW, "static", "config.js");
  writeFileSync(cfg, rewriteConfig(readFileSync(cfg, "utf8"), apiBase, publicUrl));
  const info = { apiBase, publicUrl, git: gitSha(), builtAt: new Date().toISOString() };
  writeFileSync(join(WWW, "build.json"), JSON.stringify(info, null, 2) + "\n");
  console.log(`www ready: ${WWW}\n  API base   ${apiBase}\n  public URL ${publicUrl}\n  git        ${info.git}`);
  return info;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try { build(); } catch (e) { console.error(`build-www: ${e.message}`); process.exit(1); }
}
