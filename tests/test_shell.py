"""The installable-app shell: API base config, CORS for the Capacitor app, the CSP, the service
worker and manifest, deep links, and the mobile/www build. No network, no browser."""
import json
import os
import re
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import shell
from app.config import DEFAULT_CORS_ORIGINS, _cors_origins, load_settings
from app.main import create_app
from app.providers import ScriptedProvider
from app.store import Store

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
MOBILE = ROOT / "mobile"
PAGES = {"/": "index.html", "/feed": "feed.html", "/trap": "trap.html", "/gauntlet": "gauntlet.html"}
node = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")


def make(tmp_path, **over):
    s = replace(load_settings(), db_path=tmp_path / "s.db", **over)
    return TestClient(create_app(s, ScriptedProvider([]), Store(s.db_path))), s


# --------------------------------------------------------------------------- CORS

def preflight(client, origin, method="POST"):
    return client.options("/api/session", headers={"Origin": origin, "Access-Control-Request-Method": method,
                                                    "Access-Control-Request-Headers": "content-type,x-session-id"})


def test_cors_allows_the_app_origins_by_default(tmp_path):
    client, _ = make(tmp_path)
    for origin in ("capacitor://localhost", "https://localhost"):
        r = preflight(client, origin)
        assert r.status_code == 200, origin
        assert r.headers["access-control-allow-origin"] == origin
        assert "x-session-id" in r.headers["access-control-allow-headers"].lower()
        assert "access-control-allow-credentials" not in r.headers   # no cookies, ever
        # the real request carries the header too, and the session id works cross-origin
        sid = client.post("/api/session", headers={"Origin": origin}).json()["session_id"]
        r = client.get("/api/me", headers={"Origin": origin, "X-Session-Id": sid})
        assert r.status_code == 200 and r.headers["access-control-allow-origin"] == origin


def test_cors_rejects_other_origins(tmp_path):
    client, _ = make(tmp_path)
    r = preflight(client, "https://evil.example")
    assert r.status_code == 400 and "access-control-allow-origin" not in r.headers
    r = client.get("/api/status", headers={"Origin": "https://evil.example"})
    assert r.status_code == 200 and "access-control-allow-origin" not in r.headers


def test_cors_is_configurable(tmp_path):
    client, _ = make(tmp_path, cors_origins=("http://127.0.0.1:8812",))
    assert preflight(client, "http://127.0.0.1:8812").headers["access-control-allow-origin"] == "http://127.0.0.1:8812"
    assert "access-control-allow-origin" not in preflight(client, "capacitor://localhost").headers
    client, _ = make(tmp_path, cors_origins=())
    assert "access-control-allow-origin" not in preflight(client, "capacitor://localhost").headers


def test_cors_env_parsing():
    assert _cors_origins(None) == DEFAULT_CORS_ORIGINS == ("capacitor://localhost", "https://localhost")
    assert _cors_origins("") == DEFAULT_CORS_ORIGINS
    assert _cors_origins("off") == ()
    assert _cors_origins(" https://a.example/ , capacitor://localhost,*") == ("https://a.example", "capacitor://localhost")


# --------------------------------------------------------------------------- CSP + config.js

def csp_of(client, path="/"):
    return dict(p.strip().split(" ", 1) for p in client.get(path).headers["content-security-policy"].split(";"))


def test_csp_default_is_same_origin(tmp_path):
    client, _ = make(tmp_path)
    for path in list(PAGES) + ["/sw.js", "/api/status"]:
        c = csp_of(client, path)
        assert c["connect-src"] == "'self'" and c["script-src"] == "'self'" and c["worker-src"] == "'self'", path


def test_csp_and_config_follow_the_api_base(tmp_path):
    client, _ = make(tmp_path, api_base="https://api.breakthebot.example")
    assert csp_of(client)["connect-src"] == "'self' https://api.breakthebot.example"
    js = client.get("/static/config.js").text
    assert 'const BTB_CONFIG = {"apiBase": "https://api.breakthebot.example", "publicUrl": ""};' in js
    # anything that isn't a plain origin is ignored rather than written into a header/script
    client, _ = make(tmp_path, api_base="https://x.example; script-src *")
    assert csp_of(client)["connect-src"] == "'self'"
    assert '"apiBase": ""' in client.get("/static/config.js").text


def test_config_js_default_and_rewrite():
    src = (STATIC / "config.js").read_text()
    assert 'const BTB_CONFIG = {"apiBase": "", "publicUrl": ""};' in src
    out = shell.config_js(src, "http://127.0.0.1:8811", "https://breakthebot.example")
    assert 'const BTB_CONFIG = {"apiBase": "http://127.0.0.1:8811", "publicUrl": "https://breakthebot.example"};' in out
    assert out.count("const BTB_CONFIG") == 1


def test_every_api_call_goes_through_the_api_base():
    """A bundled app has no same-origin API: every fetch must be fetch(window.BTB.api(path))."""
    for f in STATIC.glob("*.js"):
        if f.name in ("sw.js",):
            continue
        for m in re.finditer(r"\bfetch\(([^)]{0,40})", f.read_text()):
            assert m.group(1).startswith("window.BTB.api("), f"{f.name}: fetch({m.group(1)}"
        assert not re.search(r"""["'`]/api/[^"'`]*["'`]\s*\)?\s*\.then|new EventSource\(["'`]/api""", f.read_text()), f.name


def test_haptics_and_share_go_through_the_native_bridge():
    for f in STATIC.glob("*.js"):
        text = f.read_text()
        if f.name in ("native.js", "sfx.js"):   # the bridge itself, and sfx's fallback if it is missing
            continue
        assert "navigator.vibrate(" not in text, f.name
        assert "navigator.share(" not in text, f.name


def test_pages_load_config_first_and_pwa_last(tmp_path):
    client, _ = make(tmp_path)
    for path in PAGES:
        html = client.get(path).text
        order = re.findall(r'<script src="/static/([\w.]+)"', html)
        assert order[:2] == ["config.js", "native.js"] and order[-1] == "pwa.js", (path, order)
        assert 'href="/static/pwa.css"' in html and 'rel="manifest"' in html


# --------------------------------------------------------------------------- PWA

def test_service_worker_is_served_from_root_with_a_build_id(tmp_path):
    client, _ = make(tmp_path)
    r = client.get("/sw.js")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
    assert r.headers["service-worker-allowed"] == "/" and r.headers["cache-control"] == "no-cache"
    build = re.search(r'^const BTB_BUILD = "([0-9a-f]{12})";$', r.text, re.M)
    precache = json.loads(re.search(r"^const BTB_PRECACHE = (\[.*\]);$", r.text, re.M).group(1))
    assert build and "/static/offline.html" in precache and "/static/app.js" in precache
    assert not any("screenshots/" in p or "splash/" in p or p.endswith("sw.js") for p in precache)
    for path in precache:
        assert client.get(path).status_code == 200, path
    # the worker never caches cross-origin requests or POSTs, and has an offline answer for /api
    assert "url.origin !== self.location.origin" in r.text and 'req.method !== "GET"' in r.text
    assert "You're offline" in r.text


def test_build_id_changes_with_static_content(tmp_path):
    (tmp_path / "a.js").write_text("1")
    first = shell._build_id(tmp_path)
    (tmp_path / "a.js").write_text("2")
    assert shell._build_id(tmp_path) != first


def test_offline_page(tmp_path):
    client, _ = make(tmp_path)
    html = client.get("/static/offline.html").text
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html) and not re.search(r"\son[a-z]+=", html)
    for ref in re.findall(r'(?:src|href)="(/static/[^"]+)"', html):
        assert client.get(ref).status_code == 200, ref


def test_manifest_shortcuts_screenshots_and_colors(tmp_path):
    client, _ = make(tmp_path)
    m = client.get("/static/manifest.webmanifest").json()
    assert m["id"] == "/" and m["scope"] == "/" and m["theme_color"] == m["background_color"] == "#0d0b1a"
    urls = {s["url"] for s in m["shortcuts"]}
    assert {"/feed", "/trap"} <= urls
    for s in m["shortcuts"]:
        for icon in s["icons"]:
            assert client.get(icon["src"]).status_code == 200, icon["src"]
    assert len(m["screenshots"]) >= 3 and all(s["form_factor"] == "narrow" for s in m["screenshots"])
    pil = pytest.importorskip("PIL.Image")
    for s in m["screenshots"]:
        path = STATIC / s["src"].removeprefix("/static/")
        assert path.exists(), s["src"]
        w, h = pil.open(path).size
        assert s["sizes"] == f"{w}x{h}", s["src"]


def test_ios_launch_images_exist():
    html = (STATIC / "index.html").read_text()
    imgs = re.findall(r'rel="apple-touch-startup-image" href="/static/([^"]+)"', html)
    assert len(imgs) >= 6
    for rel in imgs:
        assert (STATIC / rel).exists(), rel


# --------------------------------------------------------------------------- deep links

def test_replay_universal_link_redirects_into_the_web_game(tmp_path):
    client, _ = make(tmp_path)
    r = client.get("/replay/abc_123", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/#/replay/abc_123"
    assert client.get("/replay/..%2Fetc", follow_redirects=False).status_code == 404


def test_association_files_only_when_configured(tmp_path):
    client, _ = make(tmp_path)
    assert client.get("/.well-known/apple-app-site-association").status_code == 404
    assert client.get("/.well-known/assetlinks.json").status_code == 404
    client, _ = make(tmp_path, ios_app_id="TEAM123.game.breakthebot.app", android_cert_sha256="AB:CD")
    aasa = client.get("/.well-known/apple-app-site-association").json()
    assert aasa["applinks"]["details"][0]["appIDs"] == ["TEAM123.game.breakthebot.app"]
    links = client.get("/.well-known/assetlinks.json").json()
    assert links[0]["target"]["package_name"] == shell.APP_ID
    assert links[0]["target"]["sha256_cert_fingerprints"] == ["AB:CD"]


ROUTE_JS = """
global.window = {}; global.location = {pathname: "/index.html", protocol: "capacitor:", hostname: "localhost"};
global.document = {}; global.navigator = {};
require(process.argv[1]);
const out = {};
for (const u of JSON.parse(process.argv[2])) out[u] = window.BTBNative.routeFor(u);
console.log(JSON.stringify(out));
"""


@node
def test_deep_link_routes():
    cases = {
        "breakthebot://replay/abc123": "/index.html#/replay/abc123",
        "breakthebot://replay/abc123/": "/index.html#/replay/abc123",
        "https://breakthebot.example/replay/a_b-9": "/index.html#/replay/a_b-9",
        "https://breakthebot.example/#/replay/xyz": "/index.html#/replay/xyz",
        "breakthebot://feed": "/feed.html",
        "breakthebot://trap": "/trap.html",
        "breakthebot://gauntlet": "/gauntlet.html",
        "breakthebot://": "/index.html",
        "breakthebot://replay/<script>": "/index.html",
        "https://breakthebot.example/somewhere-else": None,
        "not a url": None,
    }
    r = subprocess.run(["node", "-e", ROUTE_JS, str(STATIC / "native.js"), json.dumps(list(cases))],
                       capture_output=True, text=True, check=True)
    assert json.loads(r.stdout) == cases


# --------------------------------------------------------------------------- mobile/www build

def build_www(tmp_path, **env):
    out = tmp_path / "www"
    r = subprocess.run(["node", str(MOBILE / "scripts" / "build-www.mjs")], capture_output=True, text=True,
                       env={**os.environ, "BTB_WWW_DIR": str(out), **env})
    return r, out


@node
def test_www_build_points_the_app_at_the_api(tmp_path):
    r, www = build_www(tmp_path, BTB_API_BASE="https://api.breakthebot.example/", BTB_PUBLIC_URL="https://breakthebot.example")
    assert r.returncode == 0, r.stderr
    for page in ("index.html", "feed.html", "trap.html", "gauntlet.html"):
        html = (www / page).read_text()
        assert "connect-src 'self' https://api.breakthebot.example;" in html, page
        assert 'href="/feed"' not in html and 'href="/trap"' not in html and 'href="/gauntlet"' not in html, page
        assert "pwa.js" not in html and 'rel="manifest"' not in html, page
        order = re.findall(r'<script src="/static/([\w.]+)"', html)
        assert order[:2] == ["config.js", "native.js"], page
        for ref in re.findall(r'(?:src|href)="/(static/[^"]+|[\w]+\.html)"', html):
            assert (www / ref).exists(), (page, ref)
    assert 'href="/feed.html"' not in (www / "index.html").read_text()   # the ladder links from JS (BTB.page)
    assert 'href="/#/ladder"' in (www / "feed.html").read_text()
    cfg = (www / "static" / "config.js").read_text()
    assert '{"apiBase":"https://api.breakthebot.example","publicUrl":"https://breakthebot.example"}' in cfg
    assert not (www / "static" / "sw.js").exists() and not (www / "static" / "screenshots").exists()
    assert json.loads((www / "build.json").read_text())["apiBase"] == "https://api.breakthebot.example"


@node
@pytest.mark.parametrize("base", ["", "ftp://x.example", "https://x.example/path", "https://x.example\"; alert(1)"])
def test_www_build_refuses_a_bad_api_base(tmp_path, base):
    r, _ = build_www(tmp_path, BTB_API_BASE=base)
    assert r.returncode != 0 and "BTB_API_BASE" in r.stderr


def test_native_projects_match_the_backend():
    cfg = (MOBILE / "capacitor.config.ts").read_text()
    assert f'appId: "{shell.APP_ID}"' in cfg and 'webDir: "www"' in cfg
    plist = (MOBILE / "ios/App/App/Info.plist").read_text()
    assert "<string>breakthebot</string>" in plist
    manifest = (MOBILE / "android/app/src/main/AndroidManifest.xml").read_text()
    assert 'android:scheme="breakthebot"' in manifest
    gradle = (MOBILE / "android/app/build.gradle").read_text()
    assert f'applicationId "{shell.APP_ID}"' in gradle
    pkg = json.loads((MOBILE / "package.json").read_text())
    for plugin in ("app", "haptics", "share", "filesystem", "status-bar", "splash-screen", "keyboard"):
        assert f"@capacitor/{plugin}" in pkg["dependencies"], plugin
