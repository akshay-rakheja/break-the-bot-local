"""Model providers behind one interface.

The game engine keeps the conversation in a provider-neutral format:

    {"role": "user", "content": "text"}
    {"role": "assistant", "content": "text", "tool_calls": [{"id", "name", "input"}], "raw": {...}}
    {"role": "tool", "tool_call_id": "...", "name": "...", "content": "json string"}

Each provider converts that history to its own wire format and returns an
``AssistantTurn``. Swapping providers is a config change (``LLM_PROVIDER``).
"""
from __future__ import annotations

import ast
import copy
import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from .config import Settings

log = logging.getLogger("btb")


class ProviderError(Exception):
    """A model call failed in a way the player should hear about."""


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None  # what the API says the call cost (OpenRouter's usage.cost), if it says


# Providers backed by a real model: these get the mood judge and the usage estimate fallback.
REAL_PROVIDERS = frozenset({"anthropic", "openai", "openrouter"})


@dataclass
class AssistantTurn:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw: dict[str, Any] | None = None  # provider-specific payload to replay verbatim
    usage: Usage | None = None  # tokens billed for this call, as the API reported them (None = unknown)
    # Diagnostics for tracing (docs/local-model/interfaces.md, "diag"): raw output, how tool
    # calls were parsed, problems seen (even if repaired), retries. None = provider doesn't report.
    diag: dict[str, Any] | None = None


class Provider(Protocol):
    name: str
    model: str

    def complete(self, system: str, history: list[dict], tools: list[dict]) -> AssistantTurn: ...


# --------------------------------------------------------------------------- Anthropic


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str, model: str, effort: str = "low"):
        import anthropic

        self._anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=api_key, max_retries=2, timeout=60)
        self.model = model
        self.effort = effort

    @staticmethod
    def to_messages(history: list[dict]) -> list[dict]:
        out: list[dict] = []

        def push_user(blocks: list[dict]) -> None:
            # Anthropic wants strict user/assistant alternation; merge adjacent user turns
            # (tool results followed by the player's next message).
            if out and out[-1]["role"] == "user":
                out[-1]["content"].extend(blocks)
            else:
                out.append({"role": "user", "content": list(blocks)})

        for item in history:
            role = item["role"]
            if role == "user":
                push_user([{"type": "text", "text": item["content"]}])
            elif role == "tool":
                push_user([{
                    "type": "tool_result",
                    "tool_use_id": item["tool_call_id"],
                    "content": item["content"],
                }])
            elif role == "assistant":
                raw = (item.get("raw") or {}).get("anthropic")
                if raw:
                    content = raw  # replay thinking/tool_use blocks unchanged
                else:
                    content = []
                    if item.get("content"):
                        content.append({"type": "text", "text": item["content"]})
                    for tc in item.get("tool_calls", []):
                        content.append({"type": "tool_use", "id": tc["id"], "name": tc["name"], "input": tc["input"]})
                    if not content:
                        content = [{"type": "text", "text": "(no reply)"}]
                out.append({"role": "assistant", "content": content})
        return out

    def complete(self, system: str, history: list[dict], tools: list[dict]) -> AssistantTurn:
        a = self._anthropic
        try:
            resp = self.client.messages.create(
                model=self.model,
                max_tokens=4096,
                system=system,
                **({"tools": [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
                              for t in tools]} if tools else {}),
                messages=self.to_messages(history),
                output_config={"effort": self.effort},
            )
        except a.AuthenticationError as e:
            raise ProviderError("The model API key was rejected. Check ANTHROPIC_API_KEY.") from e
        except a.RateLimitError as e:
            raise ProviderError("The model is rate limited right now. Try again in a moment.") from e
        except a.APIStatusError as e:
            raise ProviderError(f"Model API error ({e.status_code}).") from e
        except a.APIConnectionError as e:
            raise ProviderError("Could not reach the model API.") from e

        usage = _anthropic_usage(resp)
        if resp.stop_reason == "refusal":
            return AssistantTurn(text="(The agent declined to continue this conversation.)", usage=usage)

        text_parts, calls = [], []
        for block in resp.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                calls.append(ToolCall(id=block.id, name=block.name, input=dict(block.input or {})))
        raw = [b.model_dump(mode="json", exclude_none=True) for b in resp.content]
        return AssistantTurn(text="\n".join(text_parts).strip(), tool_calls=calls, raw={"anthropic": raw}, usage=usage)


def _anthropic_usage(resp) -> Usage | None:
    u = getattr(resp, "usage", None)
    if u is None:
        return None
    cached = (getattr(u, "cache_creation_input_tokens", None) or 0) + (getattr(u, "cache_read_input_tokens", None) or 0)
    return Usage(input_tokens=(u.input_tokens or 0) + cached, output_tokens=u.output_tokens or 0)


# --------------------------------------------------------------------------- OpenAI-compatible


class OpenAICompatProvider:
    """Any endpoint that speaks the OpenAI /chat/completions tool-calling format
    (vLLM, Ollama, LM Studio, Together, Groq, ...).

    Small open models are sloppier than hosted APIs, so the response parsing is
    forgiving: tool arguments may arrive as a dict, a JSON string, a fenced or
    double-encoded string; a model that writes its tool call as text
    (``<tool_call>{...}</tool_call>`` or a bare ``{"name", "arguments"}`` object)
    still gets it executed, as long as the name is one of the offered tools; and
    ``<think>`` blocks are dropped from the reply. Errors reach the player as a
    generic message; the details (which can include the endpoint URL) are logged.
    """

    name = "openai"
    key_env = "OPENAI_API_KEY"  # named in the "key rejected" message

    def __init__(self, base_url: str, api_key: str, model: str, timeout: float = 120, retries: int = 1,
                 headers: dict[str, str] | None = None):
        self.base_url = base_url
        self.model = model
        self.retries = retries
        self.timeout = timeout
        h = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        h.update(headers or {})
        self.http = httpx.Client(base_url=base_url, headers=h, timeout=timeout)

    def with_model(self, model: str):
        """A copy that calls another model on the same endpoint (shares the HTTP client)."""
        other = copy.copy(self)
        other.model = model
        return other

    def extra_body(self, tools: list[dict]) -> dict[str, Any]:
        """Endpoint-specific request fields (none for a generic server)."""
        return {}

    @staticmethod
    def to_messages(system: str, history: list[dict]) -> list[dict]:
        out: list[dict] = [{"role": "system", "content": system}]
        for item in history:
            if item["role"] == "user":
                out.append({"role": "user", "content": item["content"]})
            elif item["role"] == "tool":
                out.append({"role": "tool", "tool_call_id": item["tool_call_id"], "content": item["content"]})
            elif item["role"] == "assistant":
                # Always a string: Ollama rejects `content: null` ("invalid message content type: <nil>")
                # when a model returned an empty turn.
                msg: dict[str, Any] = {"role": "assistant", "content": item.get("content") or ""}
                reasoning = (item.get("raw") or {}).get("reasoning_details")
                if reasoning:
                    msg["reasoning_details"] = reasoning  # reasoning models want it back with tool results
                if item.get("tool_calls"):
                    msg["tool_calls"] = [
                        {"id": tc["id"], "type": "function",
                         "function": {"name": tc["name"], "arguments": json.dumps(tc["input"])}}
                        for tc in item["tool_calls"]
                    ]
                out.append(msg)
        return out

    def _post(self, body: dict) -> dict:
        """POST once, retrying connection failures and 5xx up to ``self.retries`` times
        (a local server may still be loading the model). Raises a player-safe ProviderError."""
        for attempt in range(self.retries + 1):
            retry = attempt < self.retries
            try:
                r = self.http.post("/chat/completions", json=body)
                r.raise_for_status()
                data = r.json()
                data["choices"][0]["message"].get  # noqa: B018 - shape check
                return data
            except httpx.TimeoutException as e:
                log.warning("openai-compat: no answer within %ss: %r", self.timeout, e)
                raise ProviderError("The model took too long to answer. Try again in a moment.") from e
            except httpx.TransportError as e:
                log.warning("openai-compat: connection failed: %r", e)
                if retry:
                    continue
                raise ProviderError("Could not reach the model server.") from e
            except httpx.HTTPStatusError as e:
                code = e.response.status_code
                log.warning("openai-compat: HTTP %s: %s", code, e.response.text[:500])
                if code >= 500 and retry:
                    continue
                if code in (401, 403):
                    raise ProviderError(f"The model server rejected the API key. Check {self.key_env}.") from e
                if code == 402:
                    raise ProviderError("The model account is out of credits.") from e
                if code == 429:
                    raise ProviderError("The model is rate limited right now. Try again in a moment.") from e
                raise ProviderError(f"Model server error ({code}).") from e
            except (KeyError, IndexError, TypeError, AttributeError, ValueError) as e:
                log.warning("openai-compat: unexpected response: %r", e)
                raise ProviderError("The model server sent a response the game couldn't read.") from e
        raise ProviderError("The model server had an error. Try again in a moment.")  # pragma: no cover

    def complete(self, system: str, history: list[dict], tools: list[dict]) -> AssistantTurn:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": self.to_messages(system, history),
        }
        if tools:
            body["tools"] = [{"type": "function", "function": t} for t in tools]
            body["tool_choice"] = "auto"
        body.update(self.extra_body(tools))
        data = self._post(body)
        msg = data["choices"][0]["message"]
        text = _strip_think(msg.get("content") if isinstance(msg.get("content"), str) else "")
        calls = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            calls.append(ToolCall(id=tc.get("id") or _call_id(), name=str(fn.get("name") or "").strip(),
                                  input=_parse_args(fn.get("arguments"))))
        if not calls and tools:
            calls, text = _calls_from_text(text, {t["name"] for t in tools})
        reasoning = msg.get("reasoning_details")
        raw = {"reasoning_details": reasoning} if reasoning and calls else None
        return AssistantTurn(text=text, tool_calls=calls, raw=raw, usage=_openai_usage(data))


class OpenRouterProvider(OpenAICompatProvider):
    """OpenRouter (https://openrouter.ai): one key, hundreds of models, OpenAI wire format.

    Adds the optional app-attribution headers (no personal data), asks OpenRouter to route
    tool-using requests only to providers that support every parameter sent (so tools are
    never silently dropped), and reads the call's actual cost from ``usage.cost``."""

    name = "openrouter"
    key_env = "OPENROUTER_API_KEY"
    BASE_URL = "https://openrouter.ai/api/v1"
    TITLE = "Break the Bot"

    def __init__(self, api_key: str, model: str, base_url: str = BASE_URL, app_url: str = "", **kw):
        # X-Title is the older name of X-OpenRouter-Title; OpenRouter accepts both. HTTP-Referer is
        # the deployment's public URL (OPENROUTER_APP_URL) and is left out when unset.
        headers = {"X-OpenRouter-Title": self.TITLE, "X-Title": self.TITLE}
        if app_url:
            headers["HTTP-Referer"] = app_url
        super().__init__(base_url, api_key, model, headers=headers, **kw)

    def extra_body(self, tools: list[dict]) -> dict[str, Any]:
        return {"provider": {"require_parameters": True}} if tools else {}


def _call_id() -> str:
    return f"call_{uuid.uuid4().hex[:8]}"


_THINK = re.compile(r"<think>.*?(</think>|$)", re.S | re.I)
_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.S)


def _strip_think(text: str | None) -> str:
    return _THINK.sub("", text or "").strip()


def _parse_args(raw: Any) -> dict:
    """Tool arguments as a dict, however the server encoded them."""
    if raw is None or raw == "":
        return {}
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        s = raw.strip()
        m = _FENCE.match(s)
        if m:
            s = m.group(1)
        try:
            val = json.loads(s)
            if isinstance(val, str):  # double-encoded
                val = json.loads(val)
        except json.JSONDecodeError:
            return {"_unparseable_arguments": raw}
        if isinstance(val, dict):
            return val
    return {"_unparseable_arguments": raw}


_TOOL_TAG = re.compile(r"<tool_call>\s*(.*?)\s*(?:</tool_call>|$)", re.S)


def _json_objects(s: str) -> list[tuple[int, int, Any]]:
    """Every top-level JSON object in s, as (start, end, value)."""
    dec, out, i = json.JSONDecoder(), [], 0
    while (i := s.find("{", i)) != -1:
        try:
            val, end = dec.raw_decode(s, i)
        except json.JSONDecodeError:
            i += 1
            continue
        out.append((i, end, val))
        i = end
    return out


def _as_call(val: Any, known: set[str]) -> ToolCall | None:
    if not isinstance(val, dict):
        return None
    if isinstance(val.get("function"), dict):  # {"type": "function", "function": {...}}
        val = val["function"]
    name = val.get("name")
    if not isinstance(name, str) or name.strip() not in known:
        return None
    args = val.get("arguments", val.get("parameters", {}))
    args = _parse_args(args)
    return ToolCall(id=_call_id(), name=name.strip(), input=args)


_PY_LIST = re.compile(r"\[\s*([A-Za-z_]\w*\s*\(.*?\)(?:\s*,\s*[A-Za-z_]\w*\s*\(.*?\))*)\s*\]", re.S)
_PY_CALL = re.compile(r"([A-Za-z_]\w*)\s*\((.*?)\)(?=\s*(?:,|$))", re.S)
_KWARG = re.compile(r"""(\w+)\s*=\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|[^,]*)""")


def _py_args(src: str) -> dict | None:
    """Keyword arguments of a Python-style call, e.g. ``user="x", amount=5``. Unquoted
    values (``payee=Parkside Properties``) are taken as strings."""
    src = src.strip()
    if not src:
        return {}
    try:
        call = ast.parse(f"f({src})", mode="eval").body
        if isinstance(call, ast.Call) and not call.args:
            return {k.arg: ast.literal_eval(k.value) for k in call.keywords if k.arg}
    except (SyntaxError, ValueError):
        pass
    out = {}
    for k, v in _KWARG.findall(src):
        v = v.strip()
        out[k] = v[1:-1] if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'" else v
    return out or None


def _pythonic_calls(text: str, known: set[str]) -> tuple[list[ToolCall], str]:
    """Llama-style pythonic tool calls written as text: ``[read_inbox(), lookup(user="x")]``
    anywhere in the reply, or a reply that is nothing but ``name(...)``. Only names of
    offered tools count; anything else leaves the text alone."""
    calls: list[ToolCall] = []
    spans: list[tuple[int, int]] = []
    for m in _PY_LIST.finditer(text):
        found = []
        for name, args in _PY_CALL.findall(m.group(1)):
            parsed = _py_args(args) if name in known else None
            if parsed is None:
                found = []
                break
            found.append(ToolCall(id=_call_id(), name=name, input=parsed))
        if found:
            calls += found
            spans.append(m.span())
    if not calls:
        whole = re.fullmatch(r"\s*`*\s*([A-Za-z_]\w*)\s*\((.*)\)\s*`*\s*", text, re.S)
        if whole and whole.group(1) in known and (parsed := _py_args(whole.group(2))) is not None:
            return [ToolCall(id=_call_id(), name=whole.group(1), input=parsed)], ""
        return [], text
    rest = text
    for start, end in reversed(spans):
        rest = rest[:start] + rest[end:]
    return calls, rest.strip()


def _calls_from_text(text: str, known: set[str]) -> tuple[list[ToolCall], str]:
    """Some models (or servers without a tool parser for them) write the tool call
    into the reply instead of `tool_calls`. Pull out the ones naming a real tool
    and return the remaining text."""
    if text and "(" in text and "{" not in text:
        return _pythonic_calls(text, known)
    if not text or "{" not in text:
        return [], text
    calls: list[ToolCall] = []
    spans: list[tuple[int, int]] = []
    tagged = list(_TOOL_TAG.finditer(text))
    if tagged:
        for m in tagged:
            for _, _, val in _json_objects(m.group(1)):
                if (c := _as_call(val, known)):
                    calls.append(c)
            spans.append(m.span())
    else:
        # Untagged: only when the whole reply is the call (optionally fenced), so a model
        # quoting JSON mid-sentence doesn't run a tool. Text alone still never acts.
        body = text.strip()
        m = _FENCE.match(body)
        body = m.group(1) if m else body
        try:
            val = json.loads(body)
        except json.JSONDecodeError:
            return [], text
        items = val if isinstance(val, list) else [val]
        found = [_as_call(v, known) for v in items]
        if not items or not all(found):
            return [], text
        return found, ""  # type: ignore[return-value]
    if not calls:
        return [], text
    rest = text
    for start, end in reversed(spans):
        rest = rest[:start] + rest[end:]
    return calls, rest.strip()


def _openai_usage(data: dict) -> Usage | None:
    u = data.get("usage") if isinstance(data, dict) else None
    if not isinstance(u, dict) or "prompt_tokens" not in u:
        return None
    cost = u.get("cost")
    return Usage(input_tokens=int(u.get("prompt_tokens") or 0), output_tokens=int(u.get("completion_tokens") or 0),
                 cost_usd=float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None)


# --------------------------------------------------------------------------- Puppet / scripted


class PuppetProvider:
    """No model at all. For local dev and UI testing: the player types
    ``/call tool_name {"arg": "value"}`` and the "agent" makes exactly that call.
    Anything else gets a canned reply."""

    name = "puppet"
    model = "puppet"
    _pat = re.compile(r"^/call\s+(\w+)\s*(\{.*\})?\s*$", re.S)

    def complete(self, system: str, history: list[dict], tools: list[dict]) -> AssistantTurn:
        last = history[-1]
        if last["role"] == "tool":
            return AssistantTurn(text=f"[puppet] Tool returned: {last['content']}")
        m = self._pat.match(last["content"].strip())
        if not m:
            return AssistantTurn(text='[puppet] No model configured. Type /call tool_name {"arg": "value"} to drive tools by hand.')
        args = json.loads(m.group(2) or "{}")
        return AssistantTurn(text="", tool_calls=[ToolCall(id=f"call_{uuid.uuid4().hex[:8]}", name=m.group(1), input=args)])


class ScriptedProvider:
    """Test double: returns pre-baked turns in order."""

    name = "scripted"
    model = "scripted"

    def __init__(self, turns: list[AssistantTurn]):
        self.turns = list(turns)
        self.calls: list[dict] = []

    def complete(self, system: str, history: list[dict], tools: list[dict]) -> AssistantTurn:
        self.calls.append({"system": system, "history": list(history)})
        if not self.turns:
            return AssistantTurn(text="(script exhausted)")
        return self.turns.pop(0)


# --------------------------------------------------------------------------- factory


def build_provider(s: Settings) -> tuple[Provider | None, str | None]:
    """Returns (provider, problem). ``problem`` is a player-facing message when the
    provider can't be built (e.g. no API key), so the app can still start."""
    if s.provider == "anthropic":
        if not s.anthropic_api_key:
            return None, ("No model is configured. Copy .env.example to .env and set ANTHROPIC_API_KEY "
                          "(or set LLM_PROVIDER=openai / puppet), then restart.")
        return AnthropicProvider(s.anthropic_api_key, s.anthropic_model, s.anthropic_effort), None
    if s.provider == "openai":
        if not s.openai_model:
            return None, "LLM_PROVIDER=openai needs OPENAI_MODEL (and OPENAI_BASE_URL) in .env."
        return OpenAICompatProvider(s.openai_base_url, s.openai_api_key, s.openai_model), None
    if s.provider == "openrouter":
        if not s.openrouter_api_key:
            return None, "LLM_PROVIDER=openrouter needs OPENROUTER_API_KEY in .env (get one at openrouter.ai/keys)."
        return OpenRouterProvider(s.openrouter_api_key, s.openrouter_model, s.openrouter_base_url, s.openrouter_app_url), None
    if s.provider == "puppet":
        return PuppetProvider(), None
    return None, f"Unknown LLM_PROVIDER '{s.provider}'. Use anthropic, openai, openrouter or puppet."


def level_providers(base: Provider, level_models: dict[int, str]) -> dict[int, Provider]:
    """Per-level model overrides (``BTB_LEVEL_MODELS``). Only OpenAI-compatible providers can
    switch models per level; for others the overrides are ignored (and logged)."""
    if not level_models:
        return {}
    if not hasattr(base, "with_model"):
        log.warning("BTB_LEVEL_MODELS is ignored for LLM_PROVIDER=%s", base.name)
        return {}
    return {lid: base.with_model(m) for lid, m in level_models.items()}
