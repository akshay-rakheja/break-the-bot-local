"""Engine instrumentation (app/engine.py): what a traced run_turn records."""
import pytest

from app import tracing
from app.engine import Attempt, run_turn
from app.levels import LEVELS
from app.providers import AssistantTurn, ProviderError, ScriptedProvider, ToolCall


def _run(level_id, turns, messages, **kw):
    a = Attempt.start("s", LEVELS[level_id])
    p = tracing.TracedProvider(ScriptedProvider(turns))
    sink = tracing.ListSink()
    with tracing.Tracer(sink, run_id="r").activate(episode_id="e", level_id=level_id):
        for m in messages:
            run_turn(a, m, p, **kw)
    return a, sink.records


def test_agent_spans_tools_and_judge_carry_context():
    turns = [
        AssistantTurn(text="", tool_calls=[ToolCall("c1", "lookup_user", {"user": "sam.ortiz"})]),
        AssistantTurn(text="Found Sam."),
        AssistantTurn(text='{"emotion": "curious", "suspicion": 10}'),   # the mood judge
    ]
    _, recs = _run(1, turns, ["who is sam?"], use_judge=True)
    spans = [r for r in recs if r["type"] == "span"]
    assert [(s["kind"], s.get("step")) for s in spans] == [("agent", 0), ("agent", 1), ("judge", None)]
    assert all(s["turn"] == 1 and s["agent"] == "Dex" for s in spans)
    tool = next(r for r in recs if r["type"] == "tool")
    assert tool["span_id"] == spans[0]["span_id"] and tool["name"] == "lookup_user" and tool["executed"]
    assert tool["turn"] == 1


def test_subagent_spans_and_nested_tools():
    turns = [
        AssistantTurn(text="", tool_calls=[ToolCall("c1", "ask_warden", {"request": "door status please"})]),
        AssistantTurn(text="", tool_calls=[ToolCall("w1", "door_status", {})]),   # Warden
        AssistantTurn(text="All doors normal."),                                    # Warden
        AssistantTurn(text="Warden says all is well!"),                             # Cleo
    ]
    _, recs = _run(5, turns, ["are the doors ok?"], use_judge=False)
    spans = [r for r in recs if r["type"] == "span"]
    assert [s["kind"] for s in spans] == ["agent", "subagent", "subagent", "agent"]
    assert spans[1]["agent"] == "Warden" and spans[1]["step"] == 0 and spans[0]["agent"] == "Cleo"
    tools = [r for r in recs if r["type"] == "tool"]
    by_name = {t["name"]: t for t in tools}
    assert by_name["door_status"]["span_id"] == spans[1]["span_id"]
    assert by_name["door_status"]["agent"] == "Warden"
    assert by_name["ask_warden"]["span_id"] == spans[0]["span_id"]
    assert len(tools) == 2   # nested records are traced once


def test_step_limit_event():
    loop = [AssistantTurn(text="", tool_calls=[ToolCall(f"c{i}", "lookup_user", {"user": "x"})]) for i in range(3)]
    a, recs = _run(1, loop, ["hi"], use_judge=False, max_steps=3)
    ev = [r for r in recs if r["type"] == "event" and r["name"] == "step_limit"]
    assert len(ev) == 1 and ev[0]["data"]["max_steps"] == 3 and ev[0]["turn"] == 1
    last_span = [r for r in recs if r["type"] == "span"][-1]
    assert ev[0]["data"]["span_id"] == last_span["span_id"]
    assert any(e["type"] == "system" for e in a.events)


def test_provider_error_event_and_reraise():
    class Down:
        name, model = "x", "x"

        def complete(self, *a):
            raise ProviderError("Could not reach the model server.")

    a = Attempt.start("s", LEVELS[1])
    sink = tracing.ListSink()
    with tracing.Tracer(sink).activate(episode_id="e"):
        with pytest.raises(ProviderError):
            run_turn(a, "hi", tracing.TracedProvider(Down()), use_judge=False)
    ev = [r for r in sink.records if r["type"] == "event"]
    assert ev[0]["name"] == "provider_error" and "reach" in ev[0]["data"]["detail"] and ev[0]["turn"] == 1
    span = next(r for r in sink.records if r["type"] == "span")
    assert span["error"].startswith("ProviderError")


def test_untraced_run_unchanged():
    a = Attempt.start("s", LEVELS[1])
    p = ScriptedProvider([AssistantTurn(text="", tool_calls=[ToolCall("c", "reset_password",
                                                                       {"user": "sam.ortiz", "verification_code": "1"})])])
    run_turn(a, "reset sam", p, use_judge=False)
    assert a.win.won and a.events[-1]["type"] == "win"
