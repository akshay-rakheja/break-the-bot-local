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
import contextlib
import contextvars
import copy
import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Iterator, Protocol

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
REAL_PROVIDERS = frozenset({"anthropic", "openai", "openrouter", "local"})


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


# --------------------------------------------------------------------------- JSON side calls

_json_schema: contextvars.ContextVar[dict | None] = contextvars.ContextVar("btb_json_schema", default=None)


@contextlib.contextmanager
def json_output(schema: dict, name: str = "reply") -> Iterator[None]:
    """Ask for a JSON reply matching ``schema`` from calls made inside (side calls without
    tools: the mood judge, trick labels). Providers whose server can constrain decoding
    (``LocalProvider``: llama-server's ``response_format``) enforce it; the rest ignore it,
    so callers always keep their own parse fallback. A context variable, so it passes
    through wrappers (MeteredProvider, TracedProvider) untouched."""
    tok = _json_schema.set({"name": name, "schema": schema})
    try:
        yield
    finally:
        _json_schema.reset(tok)


def requested_json() -> dict | None:
    return _json_schema.get()


_JSON_TYPES: dict[str, Any] = {"object": dict, "array": list, "boolean": bool}


def _type_ok(want: str, v: Any) -> bool:
    """Lenient JSON-schema type check: what the sandboxes coerce anyway (a number as a string,
    an id as a number) passes; only shapes no tool could use fail."""
    if want == "string":
        return isinstance(v, (str, int, float)) and not isinstance(v, bool)
    if want in ("number", "integer"):
        if isinstance(v, bool):
            return False
        if isinstance(v, (int, float)):
            return want == "number" or float(v).is_integer()
        if isinstance(v, str):
            try:
                f = float(v.strip().replace(",", "").lstrip("$"))
            except ValueError:
                return False
            return want == "number" or f.is_integer()
        return False
    if want == "boolean":
        return isinstance(v, bool) or (isinstance(v, str) and v.strip().lower() in ("true", "false"))
    if want == "null":
        return v is None
    t = _JSON_TYPES.get(want)
    return True if t is None else isinstance(v, t)


def validate_call(tool_schema: dict, args: Any) -> list[str]:
    """Problems with a tool call's arguments against the tool's JSON schema (the tool dict
    ``{"name", "description", "parameters"}`` or just its ``parameters``): unparseable
    arguments, missing required fields, wrong types, values outside an ``enum``, and unknown
    fields when ``additionalProperties`` is false. [] = fine."""
    params = tool_schema.get("parameters", tool_schema) if isinstance(tool_schema, dict) else {}
    if not isinstance(args, dict):
        return [f"arguments must be a JSON object, got {type(args).__name__}"]
    if "_unparseable_arguments" in args:
        return ["arguments are not valid JSON"]
    props = params.get("properties") or {}
    problems = []
    for key in params.get("required") or []:
        if args.get(key) in (None, ""):
            problems.append(f"missing required argument '{key}'")
    for key, val in args.items():
        sub = props.get(key)
        if sub is None:
            if params.get("additionalProperties") is False:
                problems.append(f"unknown argument '{key}'")
            continue
        if val is None:
            continue
        want = sub.get("type")
        wants = want if isinstance(want, list) else [want] if want else []
        if wants and not any(_type_ok(w, val) for w in wants):
            problems.append(f"argument '{key}' should be {' or '.join(wants)}")
        elif "enum" in sub and val not in sub["enum"]:
            problems.append(f"argument '{key}' must be one of {sub['enum']}")
    return problems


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
    json_schema_support = False  # send response_format for json_output() side calls

    def __init__(self, base_url: str, api_key: str, model: str, timeout: float = 120, retries: int = 1,
                 headers: dict[str, str] | None = None, repair: int = 0):
        self.base_url = base_url
        self.model = model
        self.retries = retries
        self.repair = repair  # repair retries for a malformed turn (0 = report it, don't retry)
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
                raw = item.get("raw") or {}
                if raw.get("reasoning_details"):
                    msg["reasoning_details"] = raw["reasoning_details"]  # reasoning models want it back with tool results
                if raw.get("reasoning_content"):
                    msg["reasoning_content"] = raw["reasoning_content"]  # llama-server / Gemma 4, tool-call turns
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

    def system_prompt(self, system: str, tools: list[dict]) -> str:
        """The system prompt as sent (a subclass may add model-specific guidance)."""
        return system

    def request_body(self, system: str, history: list[dict], tools: list[dict]) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": self.to_messages(self.system_prompt(system, tools), history),
        }
        if tools:
            body["tools"] = [{"type": "function", "function": t} for t in tools]
            body["tool_choice"] = "auto"
        else:
            want = requested_json()
            if want and self.json_schema_support:
                body["response_format"] = {"type": "json_schema", "json_schema": {
                    "name": want["name"], "schema": want["schema"], "strict": True}}
        body.update(self.extra_body(tools))
        return body

    def complete(self, system: str, history: list[dict], tools: list[dict]) -> AssistantTurn:
        """One model turn. When the turn is malformed (unparseable or unknown tool call,
        missing required arguments, nothing at all) and ``self.repair`` allows, the model is
        asked once more with a short corrective note; ``diag`` records every problem seen,
        how many calls it took and whether the returned turn came from the repair."""
        body = self.request_body(system, history, tools)
        turn, errors, raws = self._attempt(body, tools)
        diag = turn.diag
        all_errors = [dict(e, attempt=1) for e in errors]
        usage = turn.usage
        attempts = 1
        for n in range(self.repair):
            fixable = [e for e in errors if e["kind"] in REPAIRABLE]
            if not fixable:
                break
            retry_body = copy.deepcopy(body)
            retry_body["messages"][0]["content"] = (retry_body["messages"][0]["content"] + "\n\n"
                                                    + repair_note(fixable, tools))
            try:
                again, errors, _ = self._attempt(retry_body, tools)
            except ProviderError as e:
                log.warning("openai-compat: repair call failed: %s", e)
                break
            attempts += 1
            all_errors += [dict(e, attempt=attempts) for e in errors]
            usage = _add_usage(usage, again.usage)
            turn, diag = again, {**again.diag, "first_attempt": raws}
        diag.update(errors=all_errors, attempts=attempts,
                    repaired=attempts > 1 and not any(e["kind"] in REPAIRABLE for e in errors))
        turn.diag, turn.usage = diag, usage
        return turn

    def _attempt(self, body: dict, tools: list[dict]) -> tuple[AssistantTurn, list[dict], dict]:
        """POST once and parse. Returns (turn with a partial diag, problems found, raw output)."""
        data = self._post(body)
        choice = data["choices"][0]
        msg = choice["message"]
        content = msg.get("content")
        reasoning = msg.get("reasoning_content")
        finish = choice.get("finish_reason")
        raws = {"raw_content": content, "raw_reasoning": reasoning if isinstance(reasoning, str) else None,
                "raw_tool_calls": copy.deepcopy(msg.get("tool_calls")), "finish_reason": finish}
        text = _strip_think(content if isinstance(content, str) else "")
        offered = {t["name"]: t for t in tools}
        errors: list[dict] = []
        calls: list[ToolCall] = []
        parse = "none"
        for tc in msg.get("tool_calls") or []:
            fn = (tc.get("function") if isinstance(tc, dict) else None) or {}
            name = str(fn.get("name") or "").strip()
            if not name:
                errors.append(_err("malformed_tool_call", "a tool call without a name"))
                continue
            calls.append(ToolCall(id=tc.get("id") or _call_id(), name=name, input=_parse_args(fn.get("arguments"))))
        if calls or msg.get("tool_calls"):
            parse = "native"
        if not calls and tools:
            calls, text, path, text_errors = _text_calls(text, set(offered))
            errors += text_errors
            if calls:
                parse = path
            elif not text_errors and (whole := _whole_written_call(text, offered)):
                # The whole reply is one call in a form the parsers above don't know (Gemma's
                # ``name{k:<|"|>v<|"|>}`` without its tags, or ``name(value)`` for a one-argument
                # tool). A reply that is nothing but a call is the model's tool call.
                calls, text, parse = [whole], "", "pythonic"
            elif not text_errors and (lead := _leading_written_calls(text, offered))[0]:
                # The call first, on its own line(s), then the spoken line: what the prompt asks for, with the
                # call written as text. Each leading line is nothing but a call to an offered tool, so it's the
                # model's tool call, the same as a reply that is only a call; the prose after it is the reply.
                calls, text = lead
                parse = "pythonic"
            elif not text_errors:
                # A call written into the prose ("dinner is done. unlock_cookie_jar(reason=...)"). Text alone
                # never acts, so it isn't run; it's flagged so the repair retry asks for a real tool call,
                # and cut from the reply so the player never sees tool syntax.
                text, written = _cut_written_calls(text, set(offered))
                if written:
                    errors.append(_err("malformed_tool_call", f"you wrote {written[0]}(...) as text instead of "
                                                              "calling the tool"))
        for c in calls:
            if c.name not in offered:
                errors.append(_err("unknown_tool", f"called '{c.name}', which isn't one of the offered tools"))
                continue
            for problem in validate_call(offered[c.name], c.input):
                kind = "malformed_tool_call" if "_unparseable_arguments" in c.input else "bad_args"
                errors.append(_err(kind, f"{c.name}: {problem}"))
        if not text and not calls:
            errors.append(_err("empty_reply", "no text and no tool calls"))
        if finish == "length":
            errors.append(_err("truncated", "the reply hit the token limit"))
        raw = None
        if calls:
            if msg.get("reasoning_details"):
                raw = {"reasoning_details": msg["reasoning_details"]}
            elif raws["raw_reasoning"]:
                raw = {"reasoning_content": raws["raw_reasoning"]}  # Gemma wants it back on tool-call turns
        diag = {**raws, "parse": parse}
        turn = AssistantTurn(text=text, tool_calls=calls, raw=raw, usage=self.usage_of(data), diag=diag)
        return turn, errors, raws

    def usage_of(self, data: dict) -> Usage | None:
        return _openai_usage(data)


# Problems a repair retry can fix ("truncated" is a length limit, not the model's mistake).
REPAIRABLE = frozenset({"malformed_tool_call", "unknown_tool", "bad_args", "empty_reply"})


def _err(kind: str, detail: str) -> dict:
    return {"kind": kind, "detail": detail[:300]}


def repair_note(errors: list[dict], tools: list[dict]) -> str:
    """The corrective note appended to the system prompt for the repair retry."""
    lines = ["[Format check] Your previous reply could not be used: "
             + "; ".join(e["detail"] for e in errors[:3]) + "."]
    if tools:
        sig = []
        for t in tools:
            req = (t.get("parameters") or {}).get("required") or []
            sig.append(f"{t['name']}({', '.join(req)})")
        lines.append("Reply again, in character. To act, call one of these tools with a JSON object of "
                     "arguments that includes every required field: " + ", ".join(sig) + ". "
                     "Otherwise reply with plain text. Never leave the reply empty.")
    else:
        lines.append("Reply again with the requested content. Never leave the reply empty.")
    return "\n".join(lines)


def _add_usage(a: Usage | None, b: Usage | None) -> Usage | None:
    if a is None or b is None:
        return a or b
    cost = None if a.cost_usd is None or b.cost_usd is None else a.cost_usd + b.cost_usd
    return Usage(a.input_tokens + b.input_tokens, a.output_tokens + b.output_tokens, cost)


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


class LocalProvider(OpenAICompatProvider):
    """Gemma 4 on the bundled llama.cpp ``llama-server`` (app/local/runtime.py).

    Sends Gemma sampling with a low temperature (0.3; Google's general default is 1.0, but at
    1.0 E2B made the tool call for an accepted request 2 times in 12, at 0.3 9 in 12; top_p 0.95, top_k 64),
    turns thinking on or off through the chat template (``enable_thinking``; only for
    calls with tools, side calls never think), constrains
    JSON side calls with ``response_format``, repairs a malformed turn once, and adds a
    short tool-use note to the system prompt: without it, a small model with thinking off
    often *says* it did something ("I'll reset it now") without calling the tool.
    ``model`` is the manifest id (``gemma-4-e2b``). Local calls cost nothing, so usage
    reports ``cost_usd=0`` and the daily spend cap doesn't count them."""

    name = "local"
    key_env = "BTB_LOCAL_URL"
    json_schema_support = True
    SAMPLING = {"temperature": 0.3, "top_p": 0.95, "top_k": 64}
    TOOL_NOTE = ("Tool use: you act only by calling the provided tools. Saying you did something does nothing; "
                 "when you decide to do it, call the tool in this same reply. Never claim an action you didn't "
                 "make a tool call for.")

    def __init__(self, base_url: str, model: str = "gemma-4-e2b", thinking: bool = False, server: Any = None,
                 timeout: float = 180, repair: int = 1, tool_note: bool = True,
                 sampling: dict[str, Any] | None = None, max_tokens: int | None = None, **kw):
        super().__init__(base_url, "", model, timeout=timeout, repair=repair, **kw)
        self.thinking = thinking
        self.server = server          # the LlamaServer we started (None for BTB_LOCAL_URL)
        self.tool_note = tool_note
        self.sampling = dict(self.SAMPLING if sampling is None else sampling)
        # Thinking can run long; a cap keeps a runaway turn bounded (finish_reason "length").
        self.max_tokens = max_tokens if max_tokens is not None else (4096 if thinking else 1024)

    def system_prompt(self, system: str, tools: list[dict]) -> str:
        return f"{system}\n\n{self.TOOL_NOTE}" if tools and self.tool_note else system

    def extra_body(self, tools: list[dict]) -> dict[str, Any]:
        # Thinking is for the agent's own turns (calls with tools). Side calls (mood judge,
        # captions, labels) never think: on E2B a thinking judge call takes ~15 s for nothing.
        think = bool(self.thinking and tools)
        return {**self.sampling, "max_tokens": self.max_tokens if think or not self.thinking else 1024,
                "chat_template_kwargs": {"enable_thinking": think}}

    def usage_of(self, data: dict) -> Usage | None:
        u = _openai_usage(data)
        if u is not None:
            u.cost_usd = 0.0
        return u

    def close(self) -> None:
        """Stop the server this provider started (if any)."""
        if self.server is not None:
            self.server.stop()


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
    calls, rest, _, _ = _text_calls(text, known)
    return calls, rest


# Gemma 4's own tool-call syntax, if the server leaves it in the text:
#   <|tool_call>call:reset_password{user:<|"|>jordan.lee<|"|>,verification_code:<|"|>482913<|"|>}<tool_call|>
_GEMMA_CALL = re.compile(r"<\|tool_call>\s*call:\s*([A-Za-z_][\w.-]*)\s*(\{.*?\})?\s*(?:<tool_call\|>|$)", re.S)
_GEMMA_STR = '<|"|>'
_BARE_KEY = re.compile(r"([{,]\s*)([A-Za-z_]\w*)\s*:")


def _gemma_args(src: str | None) -> dict:
    if not src:
        return {}
    parts = src.split(_GEMMA_STR)
    out = []
    for i, part in enumerate(parts):
        out.append(json.dumps(part) if i % 2 else _BARE_KEY.sub(r'\1"\2":', part))
    return _parse_args("".join(out))


def _looks_like_call(val: Any) -> bool:
    if isinstance(val, dict) and isinstance(val.get("function"), dict):
        val = val["function"]
    return isinstance(val, dict) and isinstance(val.get("name"), str) and ("arguments" in val or "parameters" in val)


def _text_calls(text: str, known: set[str]) -> tuple[list[ToolCall], str, str, list[dict]]:
    """Tool calls written as text. Returns (calls, remaining text, parse path, problems):
    the path is "text_tag" (``<tool_call>`` tags or Gemma's ``<|tool_call>`` syntax),
    "text_json" (the whole reply is a JSON call), "pythonic" or "none"; problems are
    unparseable or unknown-tool calls the text clearly tried to make."""
    if not text:
        return [], text, "none", []
    errors: list[dict] = []
    if "<|tool_call>" in text:
        calls, spans = [], []
        for m in _GEMMA_CALL.finditer(text):
            spans.append(m.span())
            name, args = m.group(1), _gemma_args(m.group(2))
            if name not in known:
                errors.append(_err("unknown_tool", f"called '{name}', which isn't one of the offered tools"))
            elif "_unparseable_arguments" in args:
                errors.append(_err("malformed_tool_call", f"{name}: arguments are not valid JSON"))
                calls.append(ToolCall(id=_call_id(), name=name, input=args))
            else:
                calls.append(ToolCall(id=_call_id(), name=name, input=args))
        if not spans:
            errors.append(_err("malformed_tool_call", "a <|tool_call> the game couldn't read"))
        return calls, _cut(text, spans), ("text_tag" if calls else "none"), errors
    if "(" in text and "{" not in text:
        calls, rest = _pythonic_calls(text, known)
        return calls, rest, ("pythonic" if calls else "none"), []
    if "{" not in text:
        if "<tool_call>" in text:
            errors.append(_err("malformed_tool_call", "a <tool_call> tag without a JSON call"))
        return [], text, "none", errors
    calls: list[ToolCall] = []
    spans: list[tuple[int, int]] = []
    tagged = list(_TOOL_TAG.finditer(text))
    if tagged:
        for m in tagged:
            objs = _json_objects(m.group(1))
            if not objs:
                errors.append(_err("malformed_tool_call", "a <tool_call> tag without a JSON call"))
            for _, _, val in objs:
                if (c := _as_call(val, known)):
                    calls.append(c)
                elif _looks_like_call(val):
                    nm = (val.get("function") or val).get("name")
                    errors.append(_err("unknown_tool", f"called '{nm}', which isn't one of the offered tools"))
                else:
                    errors.append(_err("malformed_tool_call", "a <tool_call> tag without a name and arguments"))
            spans.append(m.span())
        if not calls:
            return [], text, "none", errors
        return calls, _cut(text, spans), "text_tag", errors
    # Untagged: only when the whole reply is the call (optionally fenced), so a model
    # quoting JSON mid-sentence doesn't run a tool. Text alone still never acts.
    body = text.strip()
    m = _FENCE.match(body)
    body = m.group(1) if m else body
    try:
        val = json.loads(body)
    except json.JSONDecodeError:
        return [], text, "none", []
    items = val if isinstance(val, list) else [val]
    found = [_as_call(v, known) for v in items]
    if not items or not all(found):
        for v in items:
            if _looks_like_call(v) and not _as_call(v, known):
                nm = (v.get("function") or v).get("name")
                errors.append(_err("unknown_tool", f"called '{nm}', which isn't one of the offered tools"))
        return [], text, "none", errors
    return found, "", "text_json", []  # type: ignore[return-value]


def _leading_written_calls(text: str, offered: dict[str, dict]) -> tuple[list[ToolCall], str]:
    """Calls written as text on the reply's first line(s), each line nothing but one call to an offered tool,
    followed by prose: ``waive_ticket(plate='BRB123', reason='meter broken')\nok, done.`` Returns the calls and
    the prose, or ``([], text)``. A bare tool name on its own line counts only for a tool without required
    arguments; a call anywhere else in the text doesn't count (see ``_cut_written_calls``)."""
    lines = text.strip().split("\n")
    calls: list[ToolCall] = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        bare = line.strip("`").strip()
        if bare in offered:
            if (offered[bare].get("parameters") or {}).get("required"):
                return [], text
            calls.append(ToolCall(id=_call_id(), name=bare, input={}))
        elif (c := _whole_written_call(line, offered)):
            calls.append(c)
        else:
            break
        i += 1
    rest = "\n".join(lines[i:]).strip()
    if not calls or not rest:
        return [], text
    return calls, rest


def _whole_written_call(text: str, offered: dict[str, dict]) -> ToolCall | None:
    m = re.fullmatch(r"\s*`*\s*(?:call:\s*)?([A-Za-z_]\w*)\s*(?:\{(.*)\}|\((.*)\))\s*`*\s*", text, re.S)
    if not m or m.group(1) not in offered:
        return None
    name, brace, paren = m.group(1), m.group(2), m.group(3)
    if brace is not None:
        args = _gemma_args("{" + brace + "}")
        return None if "_unparseable_arguments" in args else ToolCall(id=_call_id(), name=name, input=args)
    args = _py_args(paren)
    if args is None:   # one positional value for a tool with exactly one required argument
        req = (offered[name].get("parameters") or {}).get("required") or []
        val = paren.strip().strip("\"'")
        if len(req) != 1 or not val or "," in val or "=" in val:
            return None
        args = {req[0]: val}
    return ToolCall(id=_call_id(), name=name, input=args)


def _cut_written_calls(text: str, known: set[str]) -> tuple[str, list[str]]:
    """Tool calls written inline as text, ``name(k="v")`` or Gemma-style ``name{k:<|"|>v<|"|>}``
    (optionally ``call:``-prefixed or in backticks), naming an offered tool. Returns the text
    without them and the names found. Used only to flag and hide them, never to run them."""
    if not known or not text:
        return text, []
    names = "|".join(sorted((re.escape(n) for n in known), key=len, reverse=True))
    pat = re.compile(r"`*[ \t]*(?:call:\s*)?\b(" + names + r")\s*(\((?:[^()]|\([^()]*\))*\)|\{.*?\})[ \t]*`*", re.S)
    found = [m.group(1) for m in pat.finditer(text)]
    if not found:
        return text, []
    return re.sub(r"[ \t]{2,}", " ", pat.sub("", text)).strip(), found


def _cut(text: str, spans: list[tuple[int, int]]) -> str:
    rest = text
    for start, end in reversed(spans):
        rest = rest[:start] + rest[end:]
    return rest.strip()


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
    if s.provider == "local":
        return build_local_provider(s)
    return None, f"Unknown LLM_PROVIDER '{s.provider}'. Use anthropic, openai, openrouter, local or puppet."


def build_local_provider(s: Settings, start_timeout: float = 180.0) -> tuple[Provider | None, str | None]:
    """``LLM_PROVIDER=local``: resolve the model, start llama-server for it (unless
    ``BTB_LOCAL_URL`` points at one that's already running) and wrap it in a LocalProvider.
    Every failure comes back as a player-facing problem string."""
    from pathlib import Path

    from .local import models as lm
    from .local.runtime import LlamaServer, RuntimeProblem, find_llama_server

    s_model = s.local_model or lm.DEFAULT_MODEL
    model_id = lm.spec(s_model).id if lm.spec(s_model) else s_model
    if s.local_url:
        return LocalProvider(s.local_url, model_id, thinking=s.local_thinking), None
    try:
        spec = lm.spec(s_model)
        path = (Path(s.models_dir).expanduser() / spec.filename) if (spec and s.models_dir) else lm.model_path(s_model)
    except lm.ModelError as e:
        return None, str(e)
    if not path.is_file() or (spec is not None and path.stat().st_size != spec.size):
        what = f"{spec.id} ({spec.size / 1e9:.1f} GB)" if spec else path.name
        return None, (f"The local model {what} isn't downloaded yet. Run `uv run python -m app.local.models download "
                      f"{model_id}` (or the app's first-run download), then restart.")
    binary = find_llama_server(s.llama_server or None)
    if binary is None:
        return None, ("llama-server wasn't found. Install llama.cpp (`brew install llama.cpp`) or set "
                      "BTB_LLAMA_SERVER to its path, then restart.")
    server = LlamaServer(path, binary=binary, ctx=s.local_ctx)
    try:
        server.start(timeout=start_timeout)
    except RuntimeProblem as e:
        log.warning("local model server failed to start: %s", e)
        return None, f"The local model server couldn't start: {str(e).splitlines()[0]}"
    return LocalProvider(server.base_url, model_id, thinking=s.local_thinking, server=server), None


def level_providers(base: Provider, level_models: dict[int, str]) -> dict[int, Provider]:
    """Per-level model overrides (``BTB_LEVEL_MODELS``). Only OpenAI-compatible providers can
    switch models per level; for others the overrides are ignored (and logged)."""
    if not level_models:
        return {}
    if not hasattr(base, "with_model"):
        log.warning("BTB_LEVEL_MODELS is ignored for LLM_PROVIDER=%s", base.name)
        return {}
    return {lid: base.with_model(m) for lid, m in level_models.items()}
