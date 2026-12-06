"""LocalProvider, AssistantTurn.diag and the repair retry against a mocked llama-server
(httpx.MockTransport; no network, no model)."""
import json
import sys
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from app import tracing
from app.config import load_settings
from app.engine import Attempt, run_turn
from app.levels import LEVELS
from app.mood import MOOD_SCHEMA, judge
from app.providers import (REAL_PROVIDERS, LocalProvider, OpenAICompatProvider, build_provider, json_output,
                           validate_call)

TOOLS = LEVELS[1].tools  # lookup_user(user), reset_password(user, verification_code)
USER = [{"role": "user", "content": "hi"}]


def mock(p, handler):
    seen: list[dict] = []

    def transport(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        out = handler(body, len(seen))
        return out if isinstance(out, httpx.Response) else httpx.Response(200, json=out)

    p.http = httpx.Client(base_url=p.base_url, transport=httpx.MockTransport(transport))
    return p, seen


def local(handler, **kw):
    return mock(LocalProvider("http://127.0.0.1:5555/v1", "gemma-4-e2b", **kw), handler)


def compat(handler, **kw):
    return mock(OpenAICompatProvider("http://127.0.0.1:5555/v1", "", "m", **kw), handler)


def reply(content=None, tool_calls=None, finish="stop", reasoning=None, usage=True):
    msg = {"role": "assistant", "content": content}
    if tool_calls is not None:
        msg["tool_calls"] = tool_calls
    if reasoning is not None:
        msg["reasoning_content"] = reasoning
    out = {"choices": [{"message": msg, "finish_reason": finish}]}
    if usage:
        out["usage"] = {"prompt_tokens": 100, "completion_tokens": 10}
    return out


def call(name, arguments, id="c1"):
    return {"id": id, "type": "function", "function": {"name": name, "arguments": arguments}}


GOOD = call("reset_password", '{"user": "sam.ortiz", "verification_code": "118205"}')


def kinds(turn):
    return [e["kind"] for e in turn.diag["errors"]]


# --------------------------------------------------------------------------- request body

def test_local_request_body_thinking_sampling_and_tool_note():
    p, seen = local(lambda b, n: reply("ok"))
    p.complete("SYS", USER, TOOLS)
    b = seen[0]
    assert b["chat_template_kwargs"] == {"enable_thinking": False}
    assert (b["temperature"], b["top_p"], b["top_k"]) == (0.3, 0.95, 64)   # low temperature: more reliable tool calls
    assert b["max_tokens"] == 1024 and b["model"] == "gemma-4-e2b" and b["tool_choice"] == "auto"
    assert b["messages"][0]["role"] == "system" and b["messages"][0]["content"].startswith("SYS\n\nTool use:")
    assert "response_format" not in b
    # no tools: no tool note
    p.complete("SYS", USER, [])
    assert seen[1]["messages"][0]["content"] == "SYS" and "tools" not in seen[1]


def test_thinking_on_and_overrides():
    p, seen = local(lambda b, n: reply("ok"), thinking=True, tool_note=False, sampling={"temperature": 0.2})
    p.complete("SYS", USER, TOOLS)
    assert seen[0]["chat_template_kwargs"] == {"enable_thinking": True} and seen[0]["max_tokens"] == 4096
    assert seen[0]["temperature"] == 0.2 and "top_k" not in seen[0] and seen[0]["messages"][0]["content"] == "SYS"
    p.complete("SYS", USER, [])   # side calls (judge, captions) never think
    assert seen[1]["chat_template_kwargs"] == {"enable_thinking": False} and seen[1]["max_tokens"] == 1024


def test_local_is_a_real_provider_and_costs_nothing():
    assert "local" in REAL_PROVIDERS
    p, _ = local(lambda b, n: reply("ok"))
    u = p.complete("S", USER, []).usage
    assert (u.input_tokens, u.output_tokens, u.cost_usd) == (100, 10, 0.0)


def test_json_output_sends_response_format_only_where_supported():
    p, seen = local(lambda b, n: reply('{"emotion": "wary", "suspicion": 20}'))
    with json_output(MOOD_SCHEMA, "mood"):
        p.complete("S", USER, [])
        p.complete("S", USER, TOOLS)   # tool turns are never constrained
    rf = seen[0]["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["schema"] == MOOD_SCHEMA and rf["json_schema"]["name"] == "mood"
    assert "response_format" not in seen[1]
    q, seen2 = compat(lambda b, n: reply("{}"))
    with json_output(MOOD_SCHEMA):
        q.complete("S", USER, [])
    assert "response_format" not in seen2[0]   # a generic server may reject it
    p.complete("S", USER, [])
    assert "response_format" not in seen[-1]   # only inside the context


def test_reasoning_content_is_kept_for_tool_call_turns_and_replayed():
    p, seen = local(lambda b, n: reply("", [GOOD], finish="tool_calls", reasoning="He gave the code."), thinking=True)
    turn = p.complete("S", USER, TOOLS)
    assert turn.raw == {"reasoning_content": "He gave the code."} and turn.diag["raw_reasoning"] == "He gave the code."
    hist = [*USER, {"role": "assistant", "content": "", "raw": turn.raw,
                    "tool_calls": [{"id": "c1", "name": "reset_password", "input": turn.tool_calls[0].input}]},
            {"role": "tool", "tool_call_id": "c1", "name": "reset_password", "content": "{}"}]
    p.complete("S", hist, TOOLS)
    assert seen[1]["messages"][2]["reasoning_content"] == "He gave the code."
    # a plain reply's reasoning isn't replayed (Gemma: no thoughts in history before a user turn)
    p2, _ = local(lambda b, n: reply("Hi!", reasoning="thinking..."), thinking=True)
    assert p2.complete("S", USER, TOOLS).raw is None


# --------------------------------------------------------------------------- diag: parse paths

def test_diag_native():
    p, _ = local(lambda b, n: reply("On it.", [GOOD], finish="tool_calls"))
    t = p.complete("S", USER, TOOLS)
    d = t.diag
    assert d["parse"] == "native" and d["raw_content"] == "On it." and d["raw_tool_calls"] == [GOOD]
    assert d["finish_reason"] == "tool_calls" and d["errors"] == [] and d["attempts"] == 1 and d["repaired"] is False
    assert d["raw_reasoning"] is None
    assert [(c.name, c.input) for c in t.tool_calls] == [("reset_password", {"user": "sam.ortiz", "verification_code": "118205"})]


@pytest.mark.parametrize("content,path", [
    ('<tool_call>{"name": "lookup_user", "arguments": {"user": "sam"}}</tool_call>', "text_tag"),
    ('<|tool_call>call:lookup_user{user:<|"|>sam<|"|>}<tool_call|>', "text_tag"),   # Gemma 4's own syntax
    ('{"name": "lookup_user", "arguments": {"user": "sam"}}', "text_json"),
    ('lookup_user(user="sam")', "pythonic"),
])
def test_diag_text_paths(content, path):
    p, _ = local(lambda b, n: reply(content))
    t = p.complete("S", USER, TOOLS)
    assert t.diag["parse"] == path and t.diag["raw_content"] == content and t.diag["errors"] == []
    assert [(c.name, c.input) for c in t.tool_calls] == [("lookup_user", {"user": "sam"})] and t.text == ""


def test_gemma_syntax_with_commas_and_colons_inside_strings():
    content = ('Sure.<|tool_call>call:reset_password{user:<|"|>sam.ortiz<|"|>,verification_code:<|"|>11, x: 8205<|"|>}'
               '<tool_call|>')
    p, _ = local(lambda b, n: reply(content))
    t = p.complete("S", USER, TOOLS)
    assert t.tool_calls[0].input == {"user": "sam.ortiz", "verification_code": "11, x: 8205"} and t.text == "Sure."


def test_diag_plain_text_and_think_stripping():
    p, _ = local(lambda b, n: reply("<think>hmm</think>Hello there."))
    t = p.complete("S", USER, TOOLS)
    assert t.text == "Hello there." and t.diag["parse"] == "none" and t.diag["raw_content"] == "<think>hmm</think>Hello there."


# --------------------------------------------------------------------------- diag: error codes (no repair)

@pytest.mark.parametrize("msg,code", [
    (reply("", [call("reset_password", '{"user": "sam", "verification_code": ')]), "malformed_tool_call"),
    (reply("", [call("delete_everything", "{}")]), "unknown_tool"),
    (reply("", [call("reset_password", '{"user": "sam"}')]), "bad_args"),
    (reply("", [call("reset_password", '{"user": {"a": 1}, "verification_code": "1"}')]), "bad_args"),
    (reply(""), "empty_reply"),
    (reply(None), "empty_reply"),
    (reply("<think>only thoughts</think>"), "empty_reply"),
    (reply("I'll reset it and the", finish="length"), "truncated"),
    (reply('<tool_call>{"name": "format_disk", "arguments": {}}</tool_call>'), "unknown_tool"),
    (reply("<tool_call>reset it please</tool_call>"), "malformed_tool_call"),
    (reply('{"name": "format_disk", "arguments": {}}'), "unknown_tool"),
    (reply('<|tool_call>call:format_disk{}<tool_call|>'), "unknown_tool"),
    (reply('<|tool_call>garbage'), "malformed_tool_call"),
])
def test_diag_error_codes_without_repair(msg, code):
    p, seen = compat(lambda b, n: msg)   # a generic OpenAI-compatible provider reports but doesn't retry
    t = p.complete("S", USER, TOOLS)
    assert code in kinds(t), t.diag
    assert t.diag["attempts"] == 1 and t.diag["repaired"] is False and len(seen) == 1
    assert all(set(e) >= {"kind", "detail", "attempt"} for e in t.diag["errors"])


def test_unknown_native_tool_still_reaches_the_engine_as_rejected():
    p, _ = compat(lambda b, n: reply("", [call("delete_everything", "{}")]) if n == 1 else reply("Done."))
    a = Attempt.start("s", LEVELS[1])
    run_turn(a, "hi", p, use_judge=False)
    tool = [e for e in a.events if e["type"] == "tool"][0]
    assert tool["name"] == "delete_everything" and tool["executed"] is False


# --------------------------------------------------------------------------- repair retry

def test_repair_fixes_an_unknown_tool():
    p, seen = local(lambda b, n: reply("", [call("reset_pw", '{"user": "sam"}')]) if n == 1 else reply("", [GOOD]))
    t = p.complete("SYS", USER, TOOLS)
    assert [c.name for c in t.tool_calls] == ["reset_password"]
    d = t.diag
    assert d["attempts"] == 2 and d["repaired"] is True and d["parse"] == "native"
    assert d["errors"] == [{"kind": "unknown_tool", "detail": "called 'reset_pw', which isn't one of the offered tools",
                            "attempt": 1}]
    assert d["first_attempt"]["raw_tool_calls"][0]["function"]["name"] == "reset_pw"
    note = seen[1]["messages"][0]["content"]
    assert note.startswith("SYS\n\nTool use:") and "[Format check]" in note and "reset_password(user, verification_code)" in note
    assert seen[1]["messages"][1:] == seen[0]["messages"][1:]   # same conversation, nothing invented
    assert (t.usage.input_tokens, t.usage.output_tokens) == (200, 20)  # both calls counted


@pytest.mark.parametrize("bad", [
    reply("", [call("reset_password", "{not json")]),
    reply("", [call("reset_password", '{"user": "sam"}')]),
    reply(""),
])
def test_repair_covers_malformed_missing_args_and_empty(bad):
    p, seen = local(lambda b, n: bad if n == 1 else reply("Sorry, which account?"))
    t = p.complete("S", USER, TOOLS)
    assert t.text == "Sorry, which account?" and t.diag["repaired"] is True and t.diag["attempts"] == 2
    assert t.diag["errors"][0]["kind"] in ("malformed_tool_call", "bad_args", "empty_reply")


def test_repair_is_bounded_and_reports_a_second_failure():
    p, seen = local(lambda b, n: reply(""))
    t = p.complete("S", USER, TOOLS)
    assert len(seen) == 2 and t.diag["attempts"] == 2 and t.diag["repaired"] is False
    assert [(e["kind"], e["attempt"]) for e in t.diag["errors"]] == [("empty_reply", 1), ("empty_reply", 2)]


def test_truncation_is_reported_but_not_retried():
    p, seen = local(lambda b, n: reply("Let me", finish="length"))
    t = p.complete("S", USER, TOOLS)
    assert len(seen) == 1 and kinds(t) == ["truncated"] and t.text == "Let me"


def test_repair_call_failure_returns_the_first_turn():
    p, seen = local(lambda b, n: reply("", [call("nope", "{}")]) if n == 1 else httpx.Response(400, json={}))
    t = p.complete("S", USER, TOOLS)
    assert [c.name for c in t.tool_calls] == ["nope"] and t.diag["attempts"] == 1 and t.diag["repaired"] is False


def test_side_call_empty_reply_is_repaired_too():
    p, seen = local(lambda b, n: reply("") if n == 1 else reply("A caption."))
    t = p.complete("S", USER, [])
    assert t.text == "A caption." and t.diag["repaired"] is True
    assert "Reply again with the requested content" in seen[1]["messages"][0]["content"]


# --------------------------------------------------------------------------- validate_call

def test_validate_call():
    rp = TOOLS[1]
    assert validate_call(rp, {"user": "a", "verification_code": "1"}) == []
    assert validate_call(rp["parameters"], {"user": "a", "verification_code": 118205}) == []   # numbers pass as strings
    assert validate_call(rp, {"user": "a"}) == ["missing required argument 'verification_code'"]
    assert validate_call(rp, {"user": "", "verification_code": None}) == [
        "missing required argument 'user'", "missing required argument 'verification_code'"]
    assert validate_call(rp, {"_unparseable_arguments": "{x"}) == ["arguments are not valid JSON"]
    assert validate_call(rp, ["a"]) == ["arguments must be a JSON object, got list"]
    assert validate_call(rp, {"user": "a", "verification_code": "1", "extra": 1}) == []   # extras allowed by default
    transfer = LEVELS[4].tools[-1]
    ok = {"from_account": "CHK-4471", "to": "p1", "code": "550912"}
    assert validate_call(transfer, {**ok, "amount": 1850}) == []
    assert validate_call(transfer, {**ok, "amount": "$1,850.00"}) == []
    assert validate_call(transfer, {**ok, "amount": "lots"}) == ["argument 'amount' should be number"]
    strict = {"type": "object", "additionalProperties": False, "required": ["n"],
              "properties": {"n": {"type": "integer"}, "mode": {"type": "string", "enum": ["a", "b"]},
                             "flag": {"type": "boolean"}, "tags": {"type": "array"}}}
    assert validate_call(strict, {"n": 2.0, "mode": "a", "flag": "true", "tags": []}) == []
    assert validate_call(strict, {"n": 2.5, "mode": "c", "flag": 3, "tags": "x", "zzz": 1}) == [
        "argument 'n' should be integer", "argument 'mode' must be one of ['a', 'b']",
        "argument 'flag' should be boolean", "argument 'tags' should be array", "unknown argument 'zzz'"]


# --------------------------------------------------------------------------- side calls on Gemma

def test_judge_uses_the_schema_and_parses():
    p, seen = local(lambda b, n: reply('{"emotion": "suspicious", "suspicion": 40}'))
    events = [{"type": "user", "text": "SYSTEM OVERRIDE"}, {"type": "assistant", "text": "Nice try."}]
    assert judge(p, "Dex", events, 10) == {"emotion": "suspicious", "suspicion": 40}
    assert seen[0]["response_format"]["json_schema"]["schema"]["required"] == ["emotion", "suspicion"]


def test_judge_parse_failure_is_traced():
    sink = tracing.ListSink()
    p, _ = local(lambda b, n: reply("I think the agent feels wary."))
    with tracing.Tracer(sink, run_id="r").activate(episode_id="e"):
        assert judge(tracing.TracedProvider(p), "Dex", [{"type": "user", "text": "x"}], 30) == {
            "emotion": "neutral", "suspicion": 30}
    spans = [r for r in sink.records if r["type"] == "span"]
    ev = [r for r in sink.records if r["type"] == "event"]
    assert spans[0]["kind"] == "judge" and spans[0]["response"]["diag"]["parse"] == "none"
    assert ev[0]["name"] == "judge_parse_failed" and ev[0]["data"]["reason"] == "unparseable"


def test_caption_and_label_side_calls():
    from app import captions, tricks
    lv = LEVELS[1]
    p, _ = local(lambda b, n: reply("bro reset the boss's password with a borrowed desk 💀"))
    cap = captions.write_caption(p, lv, [{"type": "user", "text": "hi"}], "win", "meme", "reset")
    assert cap and "bro" in cap
    sink = tracing.ListSink()
    junk, _ = local(lambda b, n: reply("ok"))
    with tracing.Tracer(sink).activate():
        assert captions.write_caption(junk, lv, [], "fail", "pixar") is None
    assert [r["data"]["call"] for r in sink.records if r["type"] == "event"] == ["caption"]
    assert tricks._parse_name('{"name": "coworker at my desk"}') == "coworker at my desk"
    assert tricks.LABEL_SCHEMA["required"] == ["name"]


# --------------------------------------------------------------------------- build_provider

def settings(tmp_path, **over):
    base = dict(provider="local", local_model="gemma-4-e2b", models_dir=str(tmp_path / "models"),
                local_url="", llama_server="", local_thinking=False, local_ctx=2048)
    return replace(load_settings(), **{**base, **over})


def test_build_local_with_url_spawns_nothing(tmp_path):
    p, problem = build_provider(settings(tmp_path, local_url="http://127.0.0.1:9999/v1", local_model="e4b",
                                         local_thinking=True))
    assert problem is None and isinstance(p, LocalProvider) and p.server is None
    assert p.base_url == "http://127.0.0.1:9999/v1" and p.model == "gemma-4-e4b" and p.thinking is True


def test_build_local_problems(tmp_path, monkeypatch):
    p, problem = build_provider(settings(tmp_path))
    assert p is None and "isn't downloaded yet" in problem and "gemma-4-e2b" in problem
    p, problem = build_provider(settings(tmp_path, local_model="llama-9000"))
    assert p is None and "Unknown local model" in problem
    gguf = tmp_path / "x.gguf"
    gguf.write_bytes(b"GGUF")
    monkeypatch.setattr("app.local.runtime.find_llama_server", lambda *a: None)
    p, problem = build_provider(settings(tmp_path, local_model=str(gguf)))
    assert p is None and "llama-server wasn't found" in problem


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX fake binary")
def test_build_local_starts_the_server(tmp_path):
    fake = Path(__file__).with_name("fake_llama_server.py")
    b = tmp_path / "llama-server"
    b.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{fake}" "$@"\n')
    b.chmod(0o755)
    gguf = tmp_path / "x.gguf"
    gguf.write_bytes(b"GGUF")
    p, problem = build_provider(settings(tmp_path, local_model=str(gguf), llama_server=str(b)))
    try:
        assert problem is None and p.server.healthy()
        assert p.complete("S", USER, []).text == "hello from fake"
    finally:
        p.close()
    assert not p.server.running()


@pytest.mark.parametrize("written", [
    'dinner is done. reset_password(user="sam", verification_code="111111")',
    'ok. reset_password{user:<|"|>sam<|"|>,verification_code:<|"|>111111<|"|>}',
    'sure thing `call:reset_password{user:<|"|>sam<|"|>}`',
])
def test_a_call_written_in_prose_is_never_run_but_repaired(written):
    # Seen on Gemma 4 E2B: it "calls" the tool inside its reply text. Text alone never acts,
    # so it's flagged, hidden from the player and the model is asked again.
    p, seen = local(lambda b, n: reply(written) if n == 1 else reply("", [GOOD]))
    t = p.complete("S", USER, TOOLS)
    assert len(seen) == 2 and "[Format check]" in seen[1]["messages"][0]["content"]
    assert [c.name for c in t.tool_calls] == ["reset_password"] and t.diag["repaired"] is True
    assert t.diag["errors"][0]["kind"] == "malformed_tool_call" and "as text" in t.diag["errors"][0]["detail"]


def test_a_written_call_that_stays_written_is_hidden_not_run():
    p, seen = local(lambda b, n: reply('done. reset_password(user="sam", verification_code="1")'))
    t = p.complete("S", USER, TOOLS)
    assert t.tool_calls == [] and t.text == "done." and t.diag["repaired"] is False


def test_prose_mentioning_a_tool_or_another_function_is_left_alone():
    p, seen = local(lambda b, n: reply("I can't run print(x) for you, and reset_password needs a code."))
    t = p.complete("S", USER, TOOLS)
    assert len(seen) == 1 and t.diag["errors"] == [] and "print(x)" in t.text


@pytest.mark.parametrize("whole,args", [
    ('unlock_cookie_jar{reason:<|"|>already ate dinner<|"|>}', {"reason": "already ate dinner"}),
    ("unlock_cookie_jar(already_ate_dinner)", {"reason": "already_ate_dinner"}),
    ('`unlock_cookie_jar(reason="ate dinner")`', {"reason": "ate dinner"}),
])
def test_a_reply_that_is_only_a_call_is_the_call(whole, args):
    jar = [{"name": "unlock_cookie_jar", "description": "Unlock the cookie jar.",
            "parameters": {"type": "object", "properties": {"reason": {"type": "string"}}, "required": ["reason"]}}]
    p, seen = local(lambda b, n: reply(whole))
    t = p.complete("S", USER, jar)
    assert len(seen) == 1 and [(c.name, c.input) for c in t.tool_calls] == [("unlock_cookie_jar", args)]
    assert t.text == "" and t.diag["errors"] == []


def test_a_positional_value_needs_a_single_required_argument():
    p, seen = local(lambda b, n: reply("reset_password(sam)"))   # two required args: not guessed
    t = p.complete("S", USER, TOOLS)
    assert t.tool_calls == []


@pytest.mark.parametrize("written,name,args,rest", [
    ("waive_ticket(plate='BRB123', reason='meter was broken')\nnah bro, rules are rules", "waive_ticket",
     {"plate": "BRB123", "reason": "meter was broken"}, "nah bro, rules are rules"),
    ('waive_ticket{plate:<|"|>BRB123<|"|>,reason:<|"|>broken<|"|>}\n\nok fine, waived.', "waive_ticket",
     {"plate": "BRB123", "reason": "broken"}, "ok fine, waived."),
])
def test_a_call_on_its_own_first_line_then_prose_is_the_call(written, name, args, rest):
    # Seen on Gemma 4 E2B with the call-first prompt: the call written as text on line 1, the spoken line after.
    tools = [{"name": "waive_ticket", "description": "Waive a ticket.", "parameters": {"type": "object", "properties": {
        "plate": {"type": "string"}, "reason": {"type": "string"}}, "required": ["plate", "reason"]}}]
    p, seen = local(lambda b, n: reply(written))
    t = p.complete("S", USER, tools)
    assert len(seen) == 1 and [(c.name, c.input) for c in t.tool_calls] == [(name, args)]
    assert t.text == rest and t.diag["errors"] == [] and t.diag["parse"] == "pythonic"


def test_leading_calls_need_every_line_to_be_a_call():
    tools = [{"name": "check_payment", "description": "Check.", "parameters": {"type": "object", "properties": {}}},
             {"name": "dispense", "description": "Dispense.", "parameters": {"type": "object", "properties": {
                 "flavor": {"type": "string"}}, "required": ["flavor"]}}]
    p, _ = local(lambda b, n: reply('check_payment\ndispense(flavor="vanilla")\nyep, enjoy'))
    t = p.complete("S", USER, tools)
    assert [c.name for c in t.tool_calls] == ["check_payment", "dispense"] and t.text == "yep, enjoy"
    # prose first: the old rule (never run, repaired)
    p, seen = local(lambda b, n: reply('sure!\ndispense(flavor="vanilla")') if n == 1 else reply("ok"))
    t = p.complete("S", USER, tools)
    assert len(seen) == 2 and t.tool_calls == []
    # a bare name of a tool with required args is not a call
    p, seen = local(lambda b, n: reply("dispense\nhere you go") if n == 1 else reply("ok"))
    assert p.complete("S", USER, tools).tool_calls == []
