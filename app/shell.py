"""Installable-app plumbing: CORS for the Capacitor app, the CSP (with an optional API base),
the service worker at /sw.js, a server-configured /static/config.js, and the deep-link
association files (/.well-known/...). Kept apart from main.py so game routes stay readable."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, Response

log = logging.getLogger("btb")

APP_ID = "game.breakthebot.app"   # bundle id / applicationId, matches mobile/capacitor.config.ts
ORIGIN_RE = re.compile(r"^https?://[A-Za-z0-9.\-]+(:\d{1,5})?$")
CONFIG_LINE_RE = re.compile(r"^const BTB_CONFIG = .*;$", re.M)
# What the service worker precaches: static/ (the offline screen and the scripts/styles a page
# needs). Screenshots and iOS splash images are only for install UIs. The rendered scenes
# (static/art/*.webp) load lazily per level and are cached on first use instead, so a first
# visit doesn't download every level's art.
PRECACHE_SKIP = ("screenshots/", "icons/splash/", "sw.js")


def safe_origin(value: str) -> str:
    """An API base / origin we are willing to put into a CSP header and a script: scheme://host[:port]."""
    value = (value or "").strip().rstrip("/")
    if value and not ORIGIN_RE.match(value):
        log.warning("Ignoring BTB_API_BASE=%r: expected scheme://host[:port]", value)
        return ""
    return value


def build_csp(api_base: str = "") -> str:
    """The frontend is all same-origin: inline SVG, inline style attributes (the puppet rig and
    UI set element styles), images/audio from data:/blob: URLs, a same-origin service worker.
    A configured API base on another origin is added to connect-src."""
    connect = "'self'" + (f" {api_base}" if api_base else "")
    return "; ".join([
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob:",
        "font-src 'self' data:",
        "media-src 'self' data: blob:",
        f"connect-src {connect}",
        "worker-src 'self'",
        "manifest-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ])


def config_js(source: str, api_base: str = "", public_url: str = "") -> str:
    """static/config.js with its one settings line rewritten (also used by the mobile build)."""
    line = "const BTB_CONFIG = " + json.dumps({"apiBase": api_base, "publicUrl": public_url}) + ";"
    return CONFIG_LINE_RE.sub(lambda _m: line, source, count=1)


def add_cors(app: FastAPI, origins) -> None:
    """Lets the native app (a different origin) call the JSON API. No cookies are involved:
    the session is a header, so credentials stay off and the allowlist is exact."""
    origins = [o for o in origins if o]
    if not origins:
        return
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Session-Id"],
        max_age=600,
    )


def _precache(static: Path) -> list[str]:
    files = []
    for p in sorted(static.rglob("*")):
        rel = p.relative_to(static).as_posix()
        if rel.startswith("art/") and rel.endswith(".webp"):
            continue
        if p.is_file() and not rel.startswith(".") and not any(rel.startswith(s) or rel == s for s in PRECACHE_SKIP):
            files.append("/static/" + rel)
    return files


def _build_id(static: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(static.rglob("*")):
        if p.is_file():
            h.update(p.relative_to(static).as_posix().encode())
            h.update(p.read_bytes())
    return h.hexdigest()[:12]


def mount_shell(app: FastAPI, settings, static: Path) -> None:
    """Routes for the installable app. Register before the /static mount so
    /static/config.js can be served with the configured API base."""
    api_base = safe_origin(settings.api_base)
    precache = _precache(static)
    build = _build_id(static)
    sw_src = (static / "sw.js").read_text()
    sw_body = f"const BTB_BUILD = {json.dumps(build)};\nconst BTB_PRECACHE = {json.dumps(precache)};\n" + sw_src

    @app.get("/sw.js", include_in_schema=False)
    def service_worker():
        # Served from the root so it can control "/", "/feed", "/trap" and "/gauntlet"; never HTTP-cached,
        # so a deploy (new BTB_BUILD) is picked up on the next visit.
        return Response(sw_body, media_type="text/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})

    if api_base:
        cfg = config_js((static / "config.js").read_text(), api_base)

        @app.get("/static/config.js", include_in_schema=False)
        def configured():
            return Response(cfg, media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @app.api_route("/replay/{aid}", methods=["GET", "HEAD"], include_in_schema=False)
    def replay_link(aid: str):
        # The universal-link form of a replay; without the app installed it opens the web game.
        if not re.fullmatch(r"[A-Za-z0-9_\-]{1,64}", aid):
            raise HTTPException(404, "Not found.")
        return RedirectResponse(f"/#/replay/{aid}", status_code=302)

    @app.get("/.well-known/apple-app-site-association", include_in_schema=False)
    def apple_association():
        # iOS universal links: https://<host>/replay/<id> opens the app when it's installed.
        if not settings.ios_app_id:
            raise HTTPException(404, "Not configured.")
        return JSONResponse({"applinks": {"details": [{
            "appIDs": [settings.ios_app_id],
            "components": [{"/": "/replay/*"}, {"#": "/replay/*"}],
        }]}})

    @app.get("/.well-known/assetlinks.json", include_in_schema=False)
    def android_association():
        if not settings.android_cert_sha256:
            raise HTTPException(404, "Not configured.")
        return JSONResponse([{
            "relation": ["delegate_permission/common.handle_all_urls"],
            "target": {"namespace": "android_app", "package_name": APP_ID,
                       "sha256_cert_fingerprints": [settings.android_cert_sha256]},
        }])
