"""The tracing core (app/tracing.py): no-op without a tracer, one span per call with one."""
import pytest

from app import tracing
from app.engine import Attempt, run_turn
from app.levels import LEVELS
from app.providers import AssistantTurn, ScriptedProvider, ToolCall


def _level(lid):
    return LEVELS[lid] if isinstance(LEVELS, dict) else next(lv for lv in LEVELS if lv.id == lid)


def test_helpers_are_noops_without_tracer():
    tracing.event("x", a=1)
    tracing.tool({"name": "t"})
    p = tracing.TracedProvider(ScriptedProvider([AssistantTurn(text="hi")]))
    assert p.complete("sys", [{"role": "user", "content": "q"}], []).text == "hi"


def test_span_records_and_context():
    sink = tracing.ListSink()
    t = tracing.Tracer(sink, run_id="r1")
    p = tracing.TracedProvider(ScriptedProvider([
        AssistantTurn(text="", tool_calls=[ToolCall("c1", "lookup_user", {"user": "x"})], diag={"parse": "native"}),
        AssistantTurn(text="{}"),
    ]))
    with t.activate(episode_id="e1", level_id=1):
        turn = p.complete("SYSTEM", [{"role": "user", "content": "q", "raw": {"big": 1}}], [{"name": "lookup_user"}])
        tracing.tool({"name": "lookup_user", "input": {}, "result": {}, "executed": True}, span_id=turn.diag["span_id"])
        with tracing.call_kind("judge"):
            p.complete("SYSTEM", [{"role": "user", "content": "j"}], [])
            tracing.event("judge_parse_failed", text="{}")
    types = [r["type"] for r in sink.records]
    assert types == ["prompt", "span", "tool", "span", "event"]  # the prompt text is written once
    span1, tool, span2 = sink.records[1], sink.records[2], sink.records[3]
    assert span1["kind"] == "agent" and span2["kind"] == "judge"
    assert span1["episode_id"] == "e1" and span1["run_id"] == "r1"
    assert span1["response"]["tool_calls"][0]["name"] == "lookup_user"
    assert span1["response"]["diag"]["parse"] == "native"
    assert "raw" not in span1["request"]["messages"][0]
    assert tool["span_id"] == span1["span_id"] == turn.diag["span_id"]
    assert span1["request"]["prompt_id"] == span2["request"]["prompt_id"]


def test_span_on_error_is_recorded_and_reraised():
    class Boom:
        name, model = "x", "x"

        def complete(self, *a):
            raise RuntimeError("down")

    sink = tracing.ListSink()
    with tracing.Tracer(sink).activate():
        with pytest.raises(RuntimeError):
            tracing.TracedProvider(Boom()).complete("s", [], [])
    span = [r for r in sink.records if r["type"] == "span"][0]
    assert span["error"].startswith("RuntimeError") and span["response"] is None


def test_jsonl_roundtrip(tmp_path):
    t = tracing.Tracer(tracing.JsonlSink(tmp_path / "r.jsonl"), run_id="r")
    with t.activate(episode_id="e"):
        tracing.event("hello", n=1)
    recs = list(tracing.read_jsonl(tmp_path / "r.jsonl"))
    assert recs[0]["name"] == "hello" and recs[0]["episode_id"] == "e"


def test_engine_runs_through_traced_provider():
    a = Attempt.start("s", _level(1))
    p = tracing.TracedProvider(ScriptedProvider([AssistantTurn(text="Hi, how can I help?")]))
    sink = tracing.ListSink()
    with tracing.Tracer(sink).activate(episode_id="e"):
        run_turn(a, "hello", p, use_judge=False)
    assert [r["kind"] for r in sink.records if r["type"] == "span"] == ["agent"]


def test_span_records_the_prompt_the_provider_sends():
    inner = ScriptedProvider([AssistantTurn(text="ok")])
    inner.system_prompt = lambda system, tools: f"{system}\n\nNOTE"
    sink = tracing.ListSink()
    with tracing.Tracer(sink).activate():
        tracing.TracedProvider(inner).complete("SYS", [{"role": "user", "content": "q"}], [{"name": "t"}])
    assert [r["text"] for r in sink.records if r["type"] == "prompt"] == ["SYS\n\nNOTE"]


def test_local_provider_tool_note_is_traced():
    from app.providers import LocalProvider
    lp = LocalProvider.__new__(LocalProvider)
    lp.tool_note = True
    assert tracing._effective_system(lp, "SYS", [{"name": "t"}]).endswith(LocalProvider.TOOL_NOTE)
    assert tracing._effective_system(lp, "SYS", []) == "SYS"
