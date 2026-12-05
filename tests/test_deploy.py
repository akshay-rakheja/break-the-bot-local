"""Public-deployment safeguards: the daily spend cap, per-IP limits, privacy of IPs,
security headers, body limits and error hygiene. No network."""
import sqlite3
from tests.helpers import consented_session
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.limits import MeteredProvider, RateLimiter, SpendCap, client_ip, estimate_usage, ip_key, utc_day
from app.main import create_app
from app.providers import AnthropicProvider, AssistantTurn, OpenAICompatProvider, ScriptedProvider, Usage, _openai_usage
from app.store import Store


class PricedScript(ScriptedProvider):
    """Pretends to be a billed model: every call reports the same usage."""
    name = "anthropic"
    model = "fake-haiku"

    def __init__(self, usage=Usage(100_000, 10_000)):
        super().__init__([])
        self.usage = usage

    def complete(self, system, history, tools):
        self.calls.append({"system": system})
        return AssistantTurn(text="ok", usage=self.usage)


def make(tmp_path, provider=None, **over):
    base = dict(db_path=tmp_path / "d.db", rate_limit_per_minute=100, ip_messages_per_minute=100,
                ip_sessions_per_hour=100, trust_proxy=False)
    s = replace(load_settings(), **{**base, **over})
    store = Store(s.db_path)
    prov = provider or PricedScript()
    client = TestClient(create_app(s, prov, store), raise_server_exceptions=False)
    return client, prov, store, s


def start(client, headers=None):
    sid = consented_session(client, headers)
    h = {"X-Session-Id": sid, **(headers or {})}
    aid = client.post("/api/attempts", json={"level": 1}, headers=h).json()["id"]
    return h, aid


# --------------------------------------------------------------------------- spend cap

def test_cost_math_uses_prices_per_million():
    cap = SpendCap(None, 5.0, price_in=0.10, price_out=0.50)
    assert cap.cost(Usage(1_000_000, 0)) == pytest.approx(0.10)
    assert cap.cost(Usage(200_000, 100_000)) == pytest.approx(0.02 + 0.05)


def test_spend_cap_counts_agent_and_judge_calls_then_rests(tmp_path):
    # Each call: 100k in + 10k out = $0.01 + $0.005 = $0.015. Agent + mood judge = 2 calls/message.
    client, prov, store, _ = make(tmp_path, daily_budget_usd=0.05)
    h, aid = start(client)
    assert client.get("/api/status").json()["budget"]["exhausted"] is False
    codes = []
    for _ in range(3):
        codes.append(client.post(f"/api/attempts/{aid}/messages", json={"text": "hi"}, headers=h).status_code)
    # 2 messages = 4 calls = $0.06 >= $0.05, so the third is refused
    assert codes == [200, 200, 503]
    assert len(prov.calls) == 4  # the refused message never reached the model
    spend = store.spend_on(utc_day())
    assert spend["calls"] == 4 and spend["input_tokens"] == 400_000 and spend["output_tokens"] == 40_000
    r = client.post(f"/api/attempts/{aid}/messages", json={"text": "hi"}, headers=h)
    assert r.status_code == 503 and "resting" in r.json()["detail"] and "tomorrow" in r.json()["detail"]
    st = client.get("/api/status").json()
    assert st["resting"] is True and st["ready"] is False and "resting" in st["problem"]
    assert st["budget"]["spent_today_usd"] == pytest.approx(0.06) and st["budget"]["resets_at"].endswith("T00:00:00Z")
    # Browsing still works while the bots rest
    assert client.get("/api/leaderboard").status_code == 200
    assert client.post("/api/attempts", json={"level": 1}, headers=h).status_code == 200


def test_spend_survives_restart(tmp_path):
    client, *_ = make(tmp_path, daily_budget_usd=0.02)
    h, aid = start(client)
    assert client.post(f"/api/attempts/{aid}/messages", json={"text": "hi"}, headers=h).status_code == 200
    # "Restart": brand-new app + store on the same SQLite file
    client2, prov2, *_ = make(tmp_path, daily_budget_usd=0.02)
    assert client2.get("/api/status").json()["resting"] is True
    h2, aid2 = start(client2)
    assert client2.post(f"/api/attempts/{aid2}/messages", json={"text": "hi"}, headers=h2).status_code == 503
    assert prov2.calls == []


def test_spend_is_per_utc_day(tmp_path):
    store = Store(tmp_path / "x.db")
    cap = SpendCap(store, 1.0, 0.10, 0.50)
    day1 = 1_800_000_000.0
    cap.record(Usage(20_000_000, 0), now=day1)            # $2.00
    assert cap.exhausted(now=day1)
    assert not cap.exhausted(now=day1 + 86_400)            # next day starts fresh


def test_budget_off_and_zero(tmp_path, monkeypatch):
    monkeypatch.setenv("BTB_DAILY_BUDGET_USD", "off")
    assert load_settings().daily_budget_usd is None
    monkeypatch.setenv("BTB_DAILY_BUDGET_USD", "0")
    assert load_settings().daily_budget_usd == 0.0
    monkeypatch.delenv("BTB_DAILY_BUDGET_USD")
    assert load_settings().daily_budget_usd == 5.0
    client, prov, *_ = make(tmp_path, daily_budget_usd=0.0)  # 0 = bots paused
    h, aid = start(client)
    assert client.post(f"/api/attempts/{aid}/messages", json={"text": "hi"}, headers=h).status_code == 503
    assert prov.calls == []


def test_free_providers_cost_nothing_but_unreported_usage_is_estimated(tmp_path):
    store = Store(tmp_path / "e.db")
    cap = SpendCap(store, 1.0, 0.10, 0.50)
    MeteredProvider(ScriptedProvider([AssistantTurn(text="hi")]), cap).complete("sys", [], [])
    assert store.spend_on(utc_day())["calls"] == 0          # scripted/puppet: free

    class Silent(ScriptedProvider):
        name, model = "openai", "local"
    MeteredProvider(Silent([AssistantTurn(text="x" * 400)]), cap).complete("s" * 4000, [], [])
    spent = store.spend_on(utc_day())
    assert spent["calls"] == 1 and spent["input_tokens"] >= 1000 and spent["output_tokens"] >= 100
    est = estimate_usage("abcd" * 10, [], [], AssistantTurn(text=""))
    assert est.input_tokens >= 10


def test_metered_provider_keeps_name_and_turn():
    turn = AssistantTurn(text="t", usage=Usage(1, 2))
    m = MeteredProvider(ScriptedProvider([turn]), SpendCap(SimpleNamespace(add_spend=lambda *a: None), None, 0.1, 0.5))
    assert (m.name, m.model) == ("scripted", "scripted")
    assert m.complete("s", [], []) is turn


def test_anthropic_usage_is_read_from_the_response():
    prov = AnthropicProvider.__new__(AnthropicProvider)
    resp = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="hello", model_dump=lambda **k: {"type": "text", "text": "hello"})],
                           usage=SimpleNamespace(input_tokens=120, output_tokens=30, cache_creation_input_tokens=None, cache_read_input_tokens=5))
    prov._anthropic = SimpleNamespace(AuthenticationError=KeyError, RateLimitError=KeyError, APIStatusError=KeyError, APIConnectionError=KeyError)
    prov.client = SimpleNamespace(messages=SimpleNamespace(create=lambda **k: resp))
    prov.model, prov.effort = "m", "low"
    turn = prov.complete("sys", [{"role": "user", "content": "hi"}], [])
    assert turn.text == "hello" and turn.usage == Usage(125, 30)


def test_openai_usage_is_read_from_the_response():
    assert _openai_usage({"usage": {"prompt_tokens": 50, "completion_tokens": 7}}) == Usage(50, 7)
    assert _openai_usage({"choices": []}) is None
    prov = OpenAICompatProvider("http://x.invalid/v1", "", "m")
    body = {"choices": [{"message": {"content": "hey"}}], "usage": {"prompt_tokens": 9, "completion_tokens": 3}}
    prov.http = SimpleNamespace(post=lambda *a, **k: SimpleNamespace(raise_for_status=lambda: None, json=lambda: body))
    assert prov.complete("s", [{"role": "user", "content": "hi"}], []).usage == Usage(9, 3)


# --------------------------------------------------------------------------- per-IP limits

def test_ip_message_limit_spans_sessions(tmp_path):
    client, *_ = make(tmp_path, daily_budget_usd=None, ip_messages_per_minute=3)
    codes = []
    for _ in range(2):  # two sessions from the same IP share the budget
        h, aid = start(client)
        codes += [client.post(f"/api/attempts/{aid}/messages", json={"text": "hi"}, headers=h).status_code for _ in range(2)]
    assert codes == [200, 200, 200, 429]


def test_ip_session_limit(tmp_path):
    client, *_ = make(tmp_path, ip_sessions_per_hour=2)
    codes = [client.post("/api/session").status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_forwarded_for_ignored_unless_trusted(tmp_path):
    client, *_ = make(tmp_path, ip_sessions_per_hour=1)
    assert client.post("/api/session", headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 200
    # Spoofing a new XFF doesn't buy a new budget when the proxy isn't trusted
    assert client.post("/api/session", headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 429


def test_forwarded_for_honored_when_trusted(tmp_path):
    client, *_ = make(tmp_path, ip_sessions_per_hour=1, trust_proxy=True)
    assert client.post("/api/session", headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 200
    assert client.post("/api/session", headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 429
    assert client.post("/api/session", headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 200
    # Only the proxy-appended (last) hop counts: a forged first entry doesn't help
    assert client.post("/api/session", headers={"X-Forwarded-For": "9.9.9.9, 2.2.2.2"}).status_code == 429


def test_client_ip_and_hashing():
    assert client_ip("10.0.0.1", "6.6.6.6, 7.7.7.7", trust_proxy=False) == "10.0.0.1"
    assert client_ip("10.0.0.1", "6.6.6.6, 7.7.7.7", trust_proxy=True) == "7.7.7.7"
    assert client_ip("10.0.0.1", None, trust_proxy=True) == "10.0.0.1"
    k = ip_key("203.0.113.7")
    assert k == ip_key("203.0.113.7") and k != ip_key("203.0.113.8")
    assert len(k) == 16 and "203.0.113" not in k  # random hex can contain "203" by chance


def test_no_ip_ever_reaches_sqlite(tmp_path):
    client, _, _, s = make(tmp_path, daily_budget_usd=None, trust_proxy=True)
    ip = "198.51.100.23"
    h, aid = start(client, headers={"X-Forwarded-For": ip})
    client.post(f"/api/attempts/{aid}/messages", json={"text": "hi"}, headers=h)
    db = sqlite3.connect(s.db_path)
    dump = "\n".join(db.iterdump())
    assert ip not in dump and ip_key(ip) not in dump and "testclient" not in dump


def test_rate_limiter_prunes_idle_keys():
    rl = RateLimiter(1, window=10)
    rl.MAX_KEYS = 5
    for i in range(10):
        rl.check(f"k{i}", now=0)
    rl.check("fresh", now=100)  # everything else is idle by now
    assert len(rl) <= 2


# --------------------------------------------------------------------------- hardening

def test_healthz_and_security_headers(tmp_path):
    client, *_ = make(tmp_path)
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json() == {"ok": True}
    for path in ("/", "/healthz", "/api/status", "/static/app.js"):
        h = client.get(path).headers
        assert "default-src 'self'" in h["content-security-policy"], path
        assert "frame-ancestors 'none'" in h["content-security-policy"]
        assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
        assert h["referrer-policy"] == "no-referrer"


def test_body_size_limit(tmp_path):
    client, *_ = make(tmp_path, max_body_bytes=1000)
    h, aid = start(client)
    r = client.post(f"/api/attempts/{aid}/messages", json={"text": "x" * 5000}, headers=h)
    assert r.status_code == 413
    # Chunked upload without Content-Length is limited too
    r = client.post(f"/api/attempts/{aid}/messages", content=(b"x" * 600 for _ in range(3)),
                    headers={**h, "Content-Type": "application/json"})
    assert r.status_code == 413
    assert client.post(f"/api/attempts/{aid}/messages", json={"text": "hi"}, headers=h).status_code == 200


def test_errors_never_leak_tracebacks(tmp_path):
    class Boom(ScriptedProvider):
        name, model = "anthropic", "boom"

        def complete(self, *a):
            raise RuntimeError("secret internal detail /app/engine.py line 42")

    client, *_ = make(tmp_path, provider=Boom([]))
    h, aid = start(client)
    r = client.post(f"/api/attempts/{aid}/messages", json={"text": "hi"}, headers=h)
    assert r.status_code == 500
    assert r.json() == {"detail": "Something went wrong on our side. Try again."}
    assert "Traceback" not in r.text and "secret" not in r.text


def test_api_docs_off_by_default(tmp_path):
    client, *_ = make(tmp_path)
    assert client.get("/docs").status_code == 404 and client.get("/openapi.json").status_code == 404
