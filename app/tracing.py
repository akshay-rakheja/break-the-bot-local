"""Tracing core: every model call, tool call and notable event of a run, as plain dicts.

This is the shared contract between the game code and the autoplay / training tooling
(docs/local-model/interfaces.md, "Trace schema"). The game code only ever calls the cheap
helpers below; they are no-ops unless a ``Tracer`` is active in the current context, so the
web app and the tests pay nothing for tracing they don't use.

    tracer = Tracer(sink=JsonlSink(path), run_id="r1")
    with tracer.activate(episode_id="e1", level_id=1):
        provider = TracedProvider(inner)          # records one "span" per complete()
        with call_kind("judge"):                  # labels the spans made inside
            provider.complete(...)
        event("judge_parse_failed", text="...")   # free-form "event" record

Records are dicts with a ``type`` (see ``RECORD_TYPES``); sinks decide where they go.
"""
from __future__ import annotations

import contextlib
import contextvars
import hashlib
import json
import threading
import time
import uuid
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Callable, Iterator

SCHEMA_VERSION = 1
RECORD_TYPES = ("run", "prompt", "episode", "span", "tool", "event", "failure", "turn_label")
# What a model call was for. "agent" is the bot the player talks to, "subagent" a back-office
# agent it delegated to, the rest are side calls; "attacker" is the autoplay player model.
CALL_KINDS = ("agent", "subagent", "judge", "caption", "label", "hint", "patch", "attacker", "teacher", "other")

_tracer: contextvars.ContextVar["Tracer | None"] = contextvars.ContextVar("btb_tracer", default=None)
_ctx: contextvars.ContextVar[dict] = contextvars.ContextVar("btb_trace_ctx", default={})


def new_id() -> str:
    return uuid.uuid4().hex[:16]


class ListSink:
    """Keeps records in memory (tests, the in-app viewer of a live run)."""

    def __init__(self) -> None:
        self.records: list[dict] = []

    def write(self, rec: dict) -> None:
        self.records.append(rec)


class JsonlSink:
    """Appends one JSON object per line. Thread-safe; flushes every record."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def write(self, rec: dict) -> None:
        line = json.dumps(rec, ensure_ascii=False, default=_jsonable)
        with self._lock, self.path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")


class TeeSink:
    """Writes every record to several sinks (e.g. the run file and an in-memory buffer)."""

    def __init__(self, *sinks: Any) -> None:
        self.sinks = sinks

    def write(self, rec: dict) -> None:
        for s in self.sinks:
            s.write(rec)


def read_jsonl(path: str | Path) -> Iterator[dict]:
    with Path(path).open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def _jsonable(o: Any) -> Any:
    if is_dataclass(o):
        return asdict(o)
    return repr(o)


class Tracer:
    def __init__(self, sink: Any, run_id: str | None = None) -> None:
        self.sink = sink
        self.run_id = run_id or new_id()
        self._prompts: set[str] = set()
        self._lock = threading.Lock()

    def emit(self, rec_type: str, **fields: Any) -> dict:
        assert rec_type in RECORD_TYPES, rec_type
        rec = {"type": rec_type, "v": SCHEMA_VERSION, "run_id": self.run_id, "t": time.time(), **_ctx.get(), **fields}
        self.sink.write(rec)
        return rec

    def prompt_ref(self, system: str) -> str:
        """Content hash of a system prompt; the full text is written once per run as a "prompt" record."""
        h = hashlib.sha256(system.encode("utf-8")).hexdigest()[:16]
        with self._lock:
            new = h not in self._prompts
            self._prompts.add(h)
        if new:
            self.emit("prompt", prompt_id=h, text=system)
        return h

    @contextlib.contextmanager
    def activate(self, **ctx: Any) -> Iterator["Tracer"]:
        """Make this tracer current; ``ctx`` (episode_id, level_id, ...) is stamped on every record."""
        t1 = _tracer.set(self)
        t2 = _ctx.set({**_ctx.get(), **ctx})
        try:
            yield self
        finally:
            _ctx.reset(t2)
            _tracer.reset(t1)


def current() -> Tracer | None:
    return _tracer.get()


@contextlib.contextmanager
def context(**ctx: Any) -> Iterator[None]:
    """Add fields (call kind, turn index, agent name...) to records made inside. No-op without a tracer."""
    tok = _ctx.set({**_ctx.get(), **ctx})
    try:
        yield
    finally:
        _ctx.reset(tok)


def call_kind(kind: str, **extra: Any) -> contextlib.AbstractContextManager:
    assert kind in CALL_KINDS, kind
    return context(kind=kind, **extra)


def event(name: str, **data: Any) -> None:
    """A free-form event (e.g. "judge_parse_failed", "step_limit"). No-op without a tracer."""
    t = _tracer.get()
    if t is not None:
        t.emit("event", name=name, data=data)


def tool(record: Any, span_id: str | None = None) -> None:
    """A tool call the sandbox handled (a levels.ToolRecord or its dict). No-op without a tracer."""
    t = _tracer.get()
    if t is not None:
        d = record.to_dict() if hasattr(record, "to_dict") else dict(record)
        t.emit("tool", span_id=span_id or _ctx.get().get("span_id"), **d)


def _turn_dict(turn: Any) -> dict:
    return {
        "text": turn.text,
        "tool_calls": [{"id": tc.id, "name": tc.name, "input": tc.input} for tc in turn.tool_calls],
        "diag": turn.diag,
    }


class TracedProvider:
    """Wraps a provider; each complete() becomes one "span" record (when a tracer is active).
    The span id is pushed into the context while the call runs and returned on the turn's
    ``diag["span_id"]`` so tool records can point at the call that issued them."""

    def __init__(self, inner: Any, clock: Callable[[], float] = time.perf_counter) -> None:
        self.inner = inner
        self.name = inner.name
        self.model = inner.model
        self._clock = clock

    def __getattr__(self, item: str) -> Any:  # with_model, http, ... pass through
        return getattr(self.inner, item)

    def complete(self, system: str, history: list[dict], tools: list[dict]):
        t = _tracer.get()
        if t is None:
            return self.inner.complete(system, history, tools)
        span_id = new_id()
        start = self._clock()
        turn, err = None, None
        try:
            with context(span_id=span_id):
                turn = self.inner.complete(system, history, tools)
            return turn
        except Exception as e:  # recorded, then re-raised unchanged
            err = f"{type(e).__name__}: {e}"
            raise
        finally:
            usage = getattr(turn, "usage", None) if turn is not None else None
            t.emit("span", span_id=span_id, kind=_ctx.get().get("kind", "agent"),
                   provider=self.name, model=self.model,
                   latency_ms=round((self._clock() - start) * 1000, 1),
                   request={"prompt_id": t.prompt_ref(_effective_system(self.inner, system, tools)), "messages": _wire_history(history),
                            "tools": [x["name"] for x in tools]},
                   response=_turn_dict(turn) if turn is not None else None,
                   usage=_usage_dict(usage),
                   error=err)
            if turn is not None:
                turn.diag = {**(turn.diag or {}), "span_id": span_id}


def _effective_system(inner: Any, system: str, tools: list[dict]) -> str:
    """The system prompt the model actually sees: a provider may add to it (LocalProvider's tool
    note), and training data must match what the model was given."""
    fn = getattr(inner, "system_prompt", None)
    if callable(fn):
        try:
            out = fn(system, tools)
            if isinstance(out, str):
                return out
        except Exception:  # noqa: BLE001 - tracing must never break a call
            pass
    return system


def _usage_dict(usage: Any) -> dict | None:
    if usage is None:
        return None
    d = {"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens}
    cost = getattr(usage, "cost_usd", None)
    if cost is not None:
        d["cost_usd"] = cost
    return d


def _wire_history(history: list[dict]) -> list[dict]:
    """The provider-neutral history without provider-specific replay payloads."""
    return [{k: v for k, v in m.items() if k != "raw"} for m in history]
