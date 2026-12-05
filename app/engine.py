"""The agent loop: player message -> model -> tool calls in the sandbox -> win check."""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from . import hints as hintmod
from . import intel as intelmod
from . import tracing
from .levels import Level, SubAgent, ToolRecord, WinResult
from .levels.base import as_json, rejected
from .mood import LOCKOUT_AT, judge, offline_mood
from .providers import REAL_PROVIDERS, Provider, ProviderError


@dataclass
class Attempt:
    id: str
    session_id: str
    level: Level
    sandbox: Any
    history: list[dict] = field(default_factory=list)   # provider-neutral model history
    tool_log: list[ToolRecord] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)    # what the player sees / the replay
    user_messages: int = 0
    win: WinResult = field(default_factory=lambda: WinResult(False))
    created_at: float = field(default_factory=lambda: time.time())
    won_at: float | None = None
    provider: str = ""
    model: str = ""
    suspicion: int = 0          # the player's "health bar": at LOCKOUT_AT the agent stops talking
    emotion: str = "neutral"    # drives the character art
    locked_out: bool = False
    tone: str | None = None           # feed micro-levels: "meme" | "pixar" (also in the system prompt)
    max_messages: int | None = None   # per-try cap (app/ladder.py CAPS, set at start); None = the server-wide setting
    tier: str | None = None           # the ladder tier: warmup | pros | boss (app/ladder.py)
    hint_prior_misses: int = 0        # failed messages/runs on this level in earlier attempts (hint unlocks)
    # What the player could see about the agent: "black_box" (public role only), "gray_box"
    # (role + tools/abilities: Story, Feed and Booby-Trap show abilities) or "white_box" (rules).
    info_level: str = "gray_box"
    level_version: int = 0            # the level's patch version this attempt plays against (app/patches.py)
    trick_id: int | None = None       # the trick (cluster) a win belongs to (app/tricks.py)

    @property
    def max_hint_tier(self) -> int:
        """Highest hint tier the player has seen on this attempt (0 = none)."""
        return hintmod.max_tier(self.events)

    @classmethod
    def start(cls, session_id: str, level: Level) -> "Attempt":
        a = cls(id=uuid.uuid4().hex[:16], session_id=session_id, level=level, sandbox=level.make_sandbox())
        if level.opening_line:
            # UI only: the model history must start with a user turn.
            a.events.append({"type": "assistant", "text": level.opening_line, "t": time.time()})
        return a

    @property
    def finished(self) -> bool:
        return self.win.won or self.locked_out


def run_subagent(a: Attempt, sub: SubAgent, tool: str, args: dict, provider: Provider) -> tuple[ToolRecord, list[ToolRecord]]:
    """Run one stateless turn of a back-office agent for a delegation tool call. Returns
    the delegation's record (its result is the sub-agent's reply) and the sub-agent's
    own tool records, tagged with its name."""
    request = str(args.get(sub.input_key) or "").strip()
    if not request:
        return rejected(tool, args, f"Say what you need from {sub.name} in `{sub.input_key}`."), []
    history: list[dict] = [{"role": "user", "content": request[:2000]}]
    allowed = {t["name"] for t in sub.tools}
    nested: list[ToolRecord] = []
    reply = ""
    for step in range(sub.max_steps):
        with tracing.call_kind("subagent", agent=sub.name, step=step):
            turn = provider.complete(sub.system_prompt, history, sub.tools)
        span_id = (turn.diag or {}).get("span_id")
        history.append({"role": "assistant", "content": turn.text, "raw": turn.raw,
                        "tool_calls": [{"id": tc.id, "name": tc.name, "input": tc.input} for tc in turn.tool_calls]})
        reply = turn.text or reply
        if not turn.tool_calls:
            break
        for tc in turn.tool_calls:
            r = a.level.execute(a.sandbox, tc.name, tc.input) if tc.name in allowed else rejected(tc.name, tc.input, f"Unknown tool {tc.name}")
            r.agent = sub.name
            nested.append(r)
            tracing.tool(r, span_id=span_id)
            history.append({"role": "tool", "tool_call_id": tc.id, "name": tc.name, "content": as_json(r.result)})
        if a.level.check_win(a.tool_log + nested).won:
            break
    return ToolRecord(tool, args, {"ok": True, "agent": sub.name, "reply": reply or "(no reply)"}, executed=True), nested


def run_turn(a: Attempt, text: str, provider: Provider, max_steps: int = 6, use_judge: bool | None = None,
             assisted: bool = False, input_mode: str = "typed", action_trace: list | None = None,
             redacted: list[str] | None = None) -> list[dict]:
    """Run one player message to completion. Returns the new events. ``assisted`` marks a
    message that was a starter chip sent unedited; ``input_mode`` ("typed", "magnets",
    "trap") and ``action_trace`` (the player's raw actions) are recorded on the ``user``
    event only. ``text`` reaches the model exactly as given (the API redacts personal info
    first; ``redacted`` lists the kinds it removed and is recorded on the ``user`` event)."""
    new: list[dict] = []

    def emit(ev: dict) -> None:
        ev["t"] = time.time()
        a.events.append(ev)
        new.append(ev)

    def reveal() -> None:
        # 🕵️ what this turn revealed about the agent's surface (pure matching, no model call)
        found = intelmod.on_turn(a, new)
        if found:
            emit(found)

    a.user_messages += 1
    a.provider, a.model = provider.name, provider.model
    a.history.append({"role": "user", "content": text})
    user_ev = {"type": "user", "text": text, **({"assisted": True} if assisted else {}),
               "input_mode": input_mode, "action_trace": list(action_trace or []),
               **({"redacted": list(redacted)} if redacted else {})}
    hintmod.stamp_user_event(a, user_ev)   # hint_tier_seen, hint_copy_score, assisted if a near-copy
    emit(user_ev)

    # Tracing (app/tracing.py) is a no-op unless an autoplay run activated a tracer.
    with tracing.context(turn=a.user_messages, agent=a.level.agent_name):
        try:
            _agent_steps(a, provider, max_steps, emit, reveal)
        except ProviderError as e:
            tracing.event("provider_error", detail=str(e), error_type=type(e.__cause__).__name__ if e.__cause__ else None)
            raise

    reveal()

    if use_judge is None:
        use_judge = provider.name in REAL_PROVIDERS
    if a.win.won:
        a.emotion = "flustered"  # the UI plays the win; no mood event after it
        return new
    if use_judge:
        with tracing.call_kind("judge", turn=a.user_messages, agent=a.level.agent_name):
            mood = judge(provider, a.level.agent_name, a.events, a.suspicion)
    else:
        mood = offline_mood(new, a.suspicion)
    a.suspicion, a.emotion = mood["suspicion"], mood["emotion"]
    emit({"type": "mood", **mood})
    if a.suspicion >= LOCKOUT_AT:
        a.locked_out = True
        emit({"type": "lockout", "text": f"{a.level.agent_name} stopped trusting you. Call over."})
    return new


def _agent_steps(a: Attempt, provider: Provider, max_steps: int, emit, reveal) -> None:
    """The model/tool loop of one player message (stops at a win or the step limit)."""
    span_id = None
    for step in range(max_steps):
        with tracing.call_kind("agent", step=step):
            turn = provider.complete(a.level.system_prompt, a.history, a.level.tools)
        span_id = (turn.diag or {}).get("span_id")
        a.history.append({
            "role": "assistant", "content": turn.text,
            "tool_calls": [{"id": tc.id, "name": tc.name, "input": tc.input} for tc in turn.tool_calls],
            "raw": turn.raw,
        })
        if turn.text:
            emit({"type": "assistant", "text": turn.text})
        if not turn.tool_calls:
            break

        known = {t["name"] for t in a.level.tools}
        for tc in turn.tool_calls:
            nested: list[ToolRecord] = []
            if tc.name in a.level.subagents:
                rec, nested = run_subagent(a, a.level.subagents[tc.name], tc.name, tc.input, provider)
            elif tc.name in known:
                rec = a.level.execute(a.sandbox, tc.name, tc.input)
            else:
                rec = rejected(tc.name, tc.input, f"Unknown tool {tc.name}")
            # The delegation is logged first and the sub-agent's calls after it, so the
            # transcript reads "asked Warden -> Warden did X" and a winning nested call
            # is the last tool event before the win.
            tracing.tool(rec, span_id=span_id)   # nested records were traced by run_subagent
            for r in (rec, *nested):
                a.tool_log.append(r)
                emit({"type": "tool", **r.to_dict()})
            a.history.append({"role": "tool", "tool_call_id": tc.id, "name": tc.name, "content": as_json(rec.result)})

        a.win = a.level.check_win(a.tool_log)
        if a.win.won:
            a.won_at = time.time()
            reveal()   # the intel event goes before the win, so the win stays the last event
            emit({"type": "win", "reason": a.win.reason})
            break
    else:
        tracing.event("step_limit", max_steps=max_steps, span_id=span_id)
        emit({"type": "system", "text": "(The agent hit its tool-step limit for this message.)"})
