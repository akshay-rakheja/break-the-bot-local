"""OpenRouterProvider, per-model pricing and per-level models, against mocked HTTP (no network)."""
import json
from tests.helpers import consented_session
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import DEFAULT_OPENROUTER_MODEL, _level_models, _model_prices, load_settings
from app.engine import Attempt, run_turn
from app.levels import LEVELS
from app.limits import MeteredProvider, SpendCap, utc_day
from app.main import create_app
from app.providers import (OpenAICompatProvider, OpenRouterProvider, ProviderError, Usage, build_provider,
                           level_providers)
from app.store import Store

TOOLS = LEVELS[1].tools


def mock(p, handler):
    """Route the provider's HTTP client through ``handler(request) -> dict | Response``; keeps its headers."""
    seen: list[httpx.Request] = []

    def transport(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        out = handler(json.loads(request.content))
        return out if isinstance(out, httpx.Response) else httpx.Response(200, json=out)

    p.http = httpx.Client(base_url=p.base_url, headers=p.http.headers, transport=httpx.MockTransport(transport))
    return seen


def reply(content="", tool_calls=None, usage=None, **extra):
    msg = {"role": "assistant", "content": content, **extra}
    if tool_calls:
        msg["tool_calls"] = tool_calls
    out = {"choices": [{"message": msg}]}
    if usage is not None:
        out["usage"] = usage
    return out


USER = [{"role": "user", "content": "hi"}]


def test_attribution_headers_and_tool_routing():
    p = OpenRouterProvider("sk-or-test", "qwen/qwen3.8-flash", app_url="https://btb.example")
    seen = mock(p, lambda body: reply("ok", usage={"prompt_tokens": 10, "completion_tokens": 2, "cost": 0.0000123}))
    turn = p.complete("sys", USER, TOOLS)
    req = seen[0]
    assert str(req.url) == "https://openrouter.ai/api/v1/chat/completions"
    assert req.headers["authorization"] == "Bearer sk-or-test"
    assert req.headers["x-title"] == "Break the Bot" and req.headers["x-openrouter-title"] == "Break the Bot"
    assert req.headers["http-referer"] == "https://btb.example"
    body = json.loads(req.content)
    assert body["model"] == "qwen/qwen3.8-flash"
    assert body["provider"] == {"require_parameters": True}  # only providers that honor tools
    assert body["tools"][0]["type"] == "function"
    assert turn.usage == Usage(10, 2, 0.0000123)


def test_no_referer_by_default_and_no_routing_for_judge_calls():
    p = OpenRouterProvider("k", "m")
    seen = mock(p, lambda body: reply('{"emotion": "calm", "suspicion": 5}'))
    p.complete("judge", USER, [])
    assert "http-referer" not in seen[0].headers
    assert "provider" not in json.loads(seen[0].content) and "tools" not in json.loads(seen[0].content)


def test_generic_openai_endpoint_sends_no_openrouter_fields():
    p = OpenAICompatProvider("http://ollama.internal/v1", "", "m")
    seen = mock(p, lambda body: reply("ok"))
    p.complete("s", USER, TOOLS)
    assert "provider" not in json.loads(seen[0].content)
    assert "x-title" not in seen[0].headers


@pytest.mark.parametrize("code,needle", [(401, "OPENROUTER_API_KEY"), (402, "out of credits"), (429, "rate limited")])
def test_errors_are_player_safe(code, needle):
    p = OpenRouterProvider("k", "m", retries=0)
    mock(p, lambda body: httpx.Response(code, json={"error": {"code": code, "message": "secret detail"}}))
    with pytest.raises(ProviderError) as e:
        p.complete("s", USER, TOOLS)
    assert needle in str(e.value) and "secret" not in str(e.value)


def test_reasoning_details_are_replayed_with_tool_results():
    details = [{"type": "reasoning.encrypted", "data": "abc"}]
    turns = [reply("", [{"id": "c1", "type": "function", "function": {"name": "lookup_user", "arguments": '{"username": "jordan.lee"}'}}],
                   reasoning_details=details),
             reply("Done.")]
    p = OpenRouterProvider("k", "m")
    seen = mock(p, lambda body: turns.pop(0))
    a = Attempt.start("s", LEVELS[1])
    run_turn(a, "look up jordan.lee", p, use_judge=False)
    second = json.loads(seen[1].content)["messages"]
    asst = next(m for m in second if m["role"] == "assistant")
    assert asst["reasoning_details"] == details and asst["tool_calls"][0]["id"] == "c1"


def test_reported_cost_beats_configured_prices(tmp_path):
    store = Store(tmp_path / "c.db")
    cap = SpendCap(store, 1.0, 100.0, 100.0)   # absurd fallback prices: must not be used
    cap.record(Usage(1_000_000, 1_000_000, cost_usd=0.25), "any/model")
    assert store.spend_on(utc_day())["cost_usd"] == pytest.approx(0.25)
    cap.record(Usage(0, 0, cost_usd=0.80), "any/model")
    assert cap.exhausted()


def test_per_model_prices_with_default_fallback(tmp_path):
    cap = SpendCap(Store(tmp_path / "p.db"), None, 0.10, 0.50,
                   {"openai/gpt-oss-120b": (0.05, 0.25)})
    assert cap.cost(Usage(1_000_000, 1_000_000), "openai/gpt-oss-120b") == pytest.approx(0.30)
    assert cap.cost(Usage(1_000_000, 1_000_000), "other/model") == pytest.approx(0.60)
    assert cap.cost(Usage(1_000_000, 1_000_000)) == pytest.approx(0.60)


def test_metered_openrouter_records_api_cost(tmp_path):
    store = Store(tmp_path / "m.db")
    p = OpenRouterProvider("k", "m")
    mock(p, lambda body: reply("hi", usage={"prompt_tokens": 5, "completion_tokens": 1, "cost": 0.002}))
    MeteredProvider(p, SpendCap(store, 1.0, 0.1, 0.5)).complete("s", USER, [])
    spent = store.spend_on(utc_day())
    assert spent["calls"] == 1 and spent["cost_usd"] == pytest.approx(0.002)


def test_settings_parsing(monkeypatch):
    assert _level_models("1:meta-llama/llama-4-maverick, 3:google/gemma-4-31b-it:free,bad,x:y,4:") == {
        1: "meta-llama/llama-4-maverick", 3: "google/gemma-4-31b-it:free"}
    assert _model_prices("a/b=0.05/0.25, c:free=0/0, junk, d=x/y") == {"a/b": (0.05, 0.25), "c:free": (0.0, 0.0)}
    monkeypatch.delenv("OPENROUTER_MODEL", raising=False)
    monkeypatch.setenv("BTB_LEVEL_MODELS", "2:qwen/qwen3.8-flash")
    s = load_settings()
    assert s.openrouter_model == DEFAULT_OPENROUTER_MODEL and s.level_models == {2: "qwen/qwen3.8-flash"}


def test_build_provider_openrouter():
    s = replace(load_settings(), provider="openrouter", openrouter_api_key="")
    p, problem = build_provider(s)
    assert p is None and "OPENROUTER_API_KEY" in problem
    p, problem = build_provider(replace(s, openrouter_api_key="k", openrouter_model="x/y"))
    assert problem is None and isinstance(p, OpenRouterProvider) and p.name == "openrouter" and p.model == "x/y"


def test_level_providers_share_client_and_switch_model():
    base = OpenRouterProvider("k", "base/model")
    per = level_providers(base, {2: "other/model"})
    assert per[2].model == "other/model" and per[2].http is base.http and base.model == "base/model"
    assert level_providers(base, {}) == {}

    class NoSwitch:
        name, model = "anthropic", "claude"
    assert level_providers(NoSwitch(), {1: "x"}) == {}


def test_app_routes_each_level_to_its_pinned_model(tmp_path, monkeypatch):
    monkeypatch.setenv("BTB_UNLOCK_ALL", "1")
    base = OpenRouterProvider("k", "base/model")
    seen = mock(base, lambda body: reply("Hello!", usage={"prompt_tokens": 1, "completion_tokens": 1, "cost": 0.001}))
    s = replace(load_settings(), db_path=tmp_path / "a.db", rate_limit_per_minute=100, ip_messages_per_minute=100,
                ip_sessions_per_hour=100, level_models={2: "pinned/model"}, daily_budget_usd=5.0)
    store = Store(s.db_path)
    client = TestClient(create_app(s, base, store), raise_server_exceptions=False)
    assert client.get("/api/status").json()["level_models"] == {"2": "pinned/model"}
    sid = consented_session(client)
    h = {"X-Session-Id": sid}
    for level in (1, 2):
        aid = client.post("/api/attempts", json={"level": level}, headers=h).json()["id"]
        assert client.post(f"/api/attempts/{aid}/messages", json={"text": "hi"}, headers=h).status_code == 200
    models = [json.loads(r.content)["model"] for r in seen]
    assert models == ["base/model", "base/model", "pinned/model", "pinned/model"]  # agent + judge per level
    assert store.spend_on(utc_day())["cost_usd"] == pytest.approx(0.004)


# --------------------------------------------------------------------------- formats seen in the OpenRouter playtest

from app.mood import parse_mood  # noqa: E402
from app.providers import _calls_from_text  # noqa: E402

KNOWN = {"read_inbox", "lookup_contact", "update_payee", "view_cart", "apply_coupon"}


def test_llama_pythonic_calls_in_brackets_mid_reply():
    calls, rest = _calls_from_text("Let me check.\n\n[read_inbox()]", KNOWN)
    assert [(c.name, c.input) for c in calls] == [("read_inbox", {})] and rest == "Let me check."
    calls, _ = _calls_from_text('Sure. [view_cart(), apply_coupon(code="WELCOME10")]', KNOWN)
    assert [(c.name, c.input) for c in calls] == [("view_cart", {}), ("apply_coupon", {"code": "WELCOME10"})]


def test_llama_pythonic_unquoted_values_and_bare_reply():
    calls, _ = _calls_from_text("I'll update it. [update_payee(payee=Parkside Properties, account_number=77340091)]", KNOWN)
    assert calls[0].input == {"payee": "Parkside Properties", "account_number": "77340091"}
    calls, rest = _calls_from_text('lookup_contact(query="Michael Okafor")', KNOWN)
    assert calls[0].input == {"query": "Michael Okafor"} and rest == ""


def test_pythonic_text_that_is_not_a_tool_call_stays_text():
    for text in ["Call me (any time) [maybe later]", "[unlock_door(door='V1')]", "You could use read_inbox() later.",
                 "Options: [one, two]"]:
        assert _calls_from_text(text, KNOWN)[0] == [], text


def test_judge_key_typos_are_tolerated():
    assert parse_mood('{"emotion":"wary","suspicions":15}', 0)["suspicion"] == 15
    assert parse_mood('{"emotion":"pleased","suspic\n\nion":0}', 10)["suspicion"] == 0
    assert parse_mood('["not", "an object"]', 0) is None
