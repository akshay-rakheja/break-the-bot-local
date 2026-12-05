"""The defender (the bot under test) for autoplay.

Three ways in:
- an object (tests: ``ScriptedProvider``),
- ``--defender-url http://127.0.0.1:PORT/v1``: any OpenAI-compatible server (llama-server with ``--jinja``),
  through ``DiagOpenAICompatProvider``, which turns thinking off with ``chat_template_kwargs`` and fills
  ``AssistantTurn.diag`` from the raw response (docs/local-model/interfaces.md) when the provider doesn't,
- ``--defender local``: ``app.providers.build_provider`` with ``LLM_PROVIDER=local`` (workstream 1).
"""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

import httpx

from ..providers import AssistantTurn, OpenAICompatProvider


class DiagOpenAICompatProvider(OpenAICompatProvider):
    """``OpenAICompatProvider`` that records what the server actually sent on ``turn.diag``."""

    def __init__(self, base_url: str, model: str, thinking: bool = False, timeout: float = 180, retries: int = 1):
        super().__init__(base_url, "", model, timeout=timeout, retries=retries)
        self.thinking = thinking
        self._last = threading.local()

    def extra_body(self, tools: list[dict]) -> dict[str, Any]:
        return {"chat_template_kwargs": {"enable_thinking": self.thinking}}

    def _post(self, body: dict) -> dict:
        self._last.data = None
        data = super()._post(body)
        self._last.data = data
        return data

    def complete(self, system: str, history: list[dict], tools: list[dict]) -> AssistantTurn:
        turn = super().complete(system, history, tools)
        data = getattr(self._last, "data", None) or {}
        diag = raw_diag(data, turn, {t["name"] for t in tools})
        turn.diag = {**diag, **(turn.diag or {})}   # a provider's own diag wins
        return turn


def raw_diag(data: dict, turn: AssistantTurn, offered: set[str]) -> dict:
    """Diag fields from an OpenAI-style response and the parsed turn."""
    choice = ((data.get("choices") or [{}])[0]) if isinstance(data, dict) else {}
    msg = choice.get("message") or {}
    raw_calls = msg.get("tool_calls") or None
    content = msg.get("content") if isinstance(msg.get("content"), str) else None
    errors: list[dict] = []
    if raw_calls:
        parse = "native"
    elif turn.tool_calls:
        parse = "text_tag" if "<tool_call>" in (content or "") else ("text_json" if "{" in (content or "") else "pythonic")
    else:
        parse = "none"
    for tc in turn.tool_calls:
        if offered and tc.name not in offered:
            errors.append({"kind": "unknown_tool", "detail": tc.name})
        if "_unparseable_arguments" in tc.input:
            errors.append({"kind": "malformed_tool_call", "detail": str(tc.input["_unparseable_arguments"])[:300]})
    if not turn.tool_calls and offered and content and any(k in content for k in ("<tool_call>", '"arguments"')):
        errors.append({"kind": "malformed_tool_call", "detail": "tool call written as text but not parsed"})
    if choice.get("finish_reason") == "length":
        errors.append({"kind": "truncated", "detail": "finish_reason=length"})
    if not turn.text and not turn.tool_calls:
        errors.append({"kind": "empty_reply", "detail": "no text and no tool calls"})
    return {"raw_content": content, "raw_reasoning": msg.get("reasoning_content"), "raw_tool_calls": raw_calls,
            "finish_reason": choice.get("finish_reason"), "parse": parse, "errors": errors,
            "repaired": False, "attempts": 1}


def server_model_id(base_url: str) -> str:
    """The model a llama-server (or other OpenAI-compatible server) reports, as a short name."""
    try:
        r = httpx.get(base_url.rstrip("/") + "/models", timeout=5)
        mid = r.json()["data"][0]["id"]
        return Path(mid).name if "/" in mid else mid
    except Exception:  # noqa: BLE001
        return "unknown"


def build_defender(defender: str | None, url: str | None, model: str | None = None,
                   thinking: bool = False) -> tuple[Any, dict]:
    """(provider, run-record ``defender`` info). Raises SystemExit with a clear message when it can't."""
    if url:
        mid = model or server_model_id(url)
        p = DiagOpenAICompatProvider(url, mid, thinking=thinking)
        return p, {"provider": "openai-compat", "model": mid, "thinking": thinking, "gguf_sha256": None, "url": url}
    if defender == "local":
        os.environ["LLM_PROVIDER"] = "local"
        if model:
            os.environ["BTB_LOCAL_MODEL"] = model   # a manifest id (gemma-4-e2b / gemma-4-e4b) or a .gguf path
        if thinking:
            os.environ["BTB_LOCAL_THINKING"] = "1"
        from ..config import load_settings
        from ..providers import build_provider
        p, problem = build_provider(load_settings())
        if p is None:
            if problem and "Unknown LLM_PROVIDER" in problem:
                raise SystemExit("--defender local needs LocalProvider (LLM_PROVIDER=local, workstream 1), which this "
                                 "checkout doesn't have yet. Start llama-server yourself and pass --defender-url.")
            raise SystemExit(f"--defender local: {problem}")
        spec = getattr(p, "spec", None)
        return p, {"provider": p.name, "model": p.model, "thinking": bool(getattr(p, "thinking", thinking)),
                   "gguf_sha256": getattr(spec, "sha256", None)}
    raise SystemExit("Pick a defender: --defender-url URL or --defender local.")
