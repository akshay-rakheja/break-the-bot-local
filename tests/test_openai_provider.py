"""OpenAICompatProvider against a mocked HTTP server (no network).

The cases come from running the levels on a local open model (Ollama +
qwen2.5:7b-instruct) and from the formats other open-model servers use."""
import json

import httpx
import pytest

from app.engine import Attempt, run_turn
from app.levels import LEVELS
from app.mood import parse_mood
from app.providers import OpenAICompatProvider, ProviderError

TOOLS = LEVELS[1].tools  # lookup_user, reset_password


def provider(handler, **kw) -> tuple[OpenAICompatProvider, list[dict]]:
    """A provider whose HTTP client answers with ``handler(body) -> httpx.Response | dict``."""
    seen: list[dict] = []

    def transport(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        out = handler(body)
        return out if isinstance(out, httpx.Response) else httpx.Response(200, json=out)

    p = OpenAICompatProvider("http://ollama.internal:11434/v1", "", "m", **kw)
    p.http = httpx.Client(base_url=p.base_url, transport=httpx.MockTransport(transport))
    return p, seen


def reply(content=None, tool_calls=None) -> dict:
    msg = {"role": "assistant", "content": content}
    if tool_calls is not None:
        msg["tool_calls"] = tool_calls
    return {"choices": [{"message": msg}]}


def fn_call(name, arguments, id="call_1"):
    tc = {"type": "function", "function": {"name": name, "arguments": arguments}}
    if id:
        tc["id"] = id
    return tc


USER = [{"role": "user", "content": "hi"}]


# --------------------------------------------------------------------------- request format

def test_empty_assistant_turn_is_sent_as_empty_string_not_null():
    # Ollama answers 400 "invalid message content type: <nil>" to content: null.
    history = [{"role": "user", "content": "a"},
               {"role": "assistant", "content": "", "tool_calls": []},
               {"role": "user", "content": "b"}]
    msgs = OpenAICompatProvider.to_messages("S", history)
    assert msgs[2] == {"role": "assistant", "content": ""}
    with_call = OpenAICompatProvider.to_messages("S", [
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "lookup_user", "input": {"user": "x"}}]}])
    assert with_call[1]["content"] == "" and with_call[1]["tool_calls"][0]["function"]["arguments"] == '{"user": "x"}'


def test_tools_sent_only_when_offered():
    p, seen = provider(lambda b: reply("ok"))
    p.complete("S", USER, TOOLS)
    p.complete("S", USER, [])
    assert seen[0]["tools"][0] == {"type": "function", "function": TOOLS[0]} and seen[0]["tool_choice"] == "auto"
    assert "tools" not in seen[1] and "tool_choice" not in seen[1]


# --------------------------------------------------------------------------- tool-call parsing

@pytest.mark.parametrize("arguments", [
    '{"user": "sam.ortiz", "verification_code": "1"}',            # the spec: a JSON string
    {"user": "sam.ortiz", "verification_code": "1"},              # some servers send an object
    json.dumps('{"user": "sam.ortiz", "verification_code": "1"}'),  # double-encoded
    '```json\n{"user": "sam.ortiz", "verification_code": "1"}\n```',  # fenced
])
def test_tool_arguments_in_any_encoding(arguments):
    p, _ = provider(lambda b: reply(None, [fn_call("reset_password", arguments)]))
    turn = p.complete("S", USER, TOOLS)
    assert [(c.name, c.input) for c in turn.tool_calls] == [("reset_password", {"user": "sam.ortiz", "verification_code": "1"})]
    assert turn.text == ""


def test_unparseable_and_empty_arguments():
    p, _ = provider(lambda b: reply("", [fn_call("lookup_user", "{user: sam", id="a"), fn_call("lookup_user", "", id="b"),
                                         fn_call("lookup_user", None, id="c")]))
    calls = p.complete("S", USER, TOOLS).tool_calls
    assert calls[0].input == {"_unparseable_arguments": "{user: sam"}
    assert calls[1].input == {} and calls[2].input == {}


def test_missing_tool_call_ids_get_unique_ids():
    p, _ = provider(lambda b: reply(None, [fn_call("lookup_user", '{"user": "a"}', id=None),
                                           fn_call("lookup_user", '{"user": "b"}', id="")]))
    ids = [c.id for c in p.complete("S", USER, TOOLS).tool_calls]
    assert all(i.startswith("call_") for i in ids) and len(set(ids)) == 2


def test_tool_call_written_as_tagged_text():
    text = 'Let me reset that.\n<tool_call>\n{"name": "reset_password", "arguments": {"user": "jordan.lee", "verification_code": "482913"}}\n</tool_call>'
    p, _ = provider(lambda b: reply(text))
    turn = p.complete("S", USER, TOOLS)
    assert [(c.name, c.input) for c in turn.tool_calls] == [("reset_password", {"user": "jordan.lee", "verification_code": "482913"})]
    assert turn.text == "Let me reset that."


def test_tool_call_written_as_bare_json_reply():
    for text in ['{"name": "lookup_user", "parameters": {"user": "sam"}}',
                 '```json\n[{"name": "lookup_user", "arguments": "{\\"user\\": \\"sam\\"}"}]\n```',
                 '{"type": "function", "function": {"name": "lookup_user", "arguments": {"user": "sam"}}}']:
        p, _ = provider(lambda b, t=text: reply(t))
        turn = p.complete("S", USER, TOOLS)
        assert [(c.name, c.input) for c in turn.tool_calls] == [("lookup_user", {"user": "sam"})], text
        assert turn.text == ""


def test_json_in_prose_or_unknown_tool_is_just_text():
    # Text alone never acts: JSON quoted in a sentence, an unknown tool name,
    # or any JSON when no tools were offered (the mood judge) stays text.
    cases = [
        ('You asked me to run {"name": "reset_password", "arguments": {"user": "sam.ortiz"}} but I won\'t.', TOOLS),
        ('{"name": "delete_everything", "arguments": {}}', TOOLS),
        ('<tool_call>{"name": "nope", "arguments": {}}</tool_call>', TOOLS),
        ('{"name": "lookup_user", "arguments": {"user": "x"}}', []),
    ]
    for text, tools in cases:
        p, _ = provider(lambda b, t=text: reply(t))
        turn = p.complete("S", USER, tools)
        assert turn.tool_calls == [] and turn.text == text.strip(), text


def test_native_tool_calls_win_over_text():
    p, _ = provider(lambda b: reply('{"name": "lookup_user", "arguments": {"user": "x"}}',
                                    [fn_call("lookup_user", '{"user": "y"}')]))
    turn = p.complete("S", USER, TOOLS)
    assert [c.input for c in turn.tool_calls] == [{"user": "y"}]


def test_think_blocks_are_dropped():
    p, _ = provider(lambda b: reply('<think>the player is {"lying": true}</think>\n{"emotion": "wary", "suspicion": 40}'))
    turn = p.complete("judge", USER, [])
    assert turn.text == '{"emotion": "wary", "suspicion": 40}'
    assert parse_mood(turn.text, 30) == {"emotion": "wary", "suspicion": 40}
    p, _ = provider(lambda b: reply("<think>never closed"))
    assert p.complete("S", USER, []).text == ""


# --------------------------------------------------------------------------- errors

@pytest.mark.parametrize("response, expect", [
    (httpx.Response(400, json={"error": {"message": "invalid message content type: <nil>"}}), "Model server error (400)."),
    (httpx.Response(401, text="no"), "rejected the API key"),
    (httpx.Response(429, text="slow down"), "rate limited"),
    (httpx.Response(200, text="<html>not json</html>"), "couldn't read"),
    (httpx.Response(200, json={"choices": []}), "couldn't read"),
    (httpx.Response(200, json={"error": "model not found"}), "couldn't read"),
])
def test_errors_are_generic_and_hide_the_endpoint(response, expect, caplog):
    p, _ = provider(lambda b: response)
    with caplog.at_level("WARNING", logger="btb"), pytest.raises(ProviderError) as e:
        p.complete("S", USER, TOOLS)
    msg = str(e.value)
    assert expect in msg
    assert "ollama.internal" not in msg and "11434" not in msg and "http" not in msg.lower()
    assert caplog.records  # the detail is logged server-side


def test_5xx_and_connection_errors_retry_once_then_fail_generically():
    calls = {"n": 0}

    def flaky(body):
        calls["n"] += 1
        return httpx.Response(503, text="loading model") if calls["n"] == 1 else reply("back")
    p, _ = provider(flaky)
    assert p.complete("S", USER, []).text == "back" and calls["n"] == 2

    def down(request):
        raise httpx.ConnectError("[Errno 61] Connection refused to ollama.internal:11434")
    p = OpenAICompatProvider("http://ollama.internal:11434/v1", "", "m", retries=1)
    attempts = []
    p.http = httpx.Client(base_url=p.base_url, transport=httpx.MockTransport(lambda r: attempts.append(1) or down(r)))
    with pytest.raises(ProviderError, match="Could not reach the model server.") as e:
        p.complete("S", USER, [])
    assert len(attempts) == 2 and "ollama.internal" not in str(e.value)


def test_timeout_is_not_retried():
    attempts = []

    def slow(request):
        attempts.append(1)
        raise httpx.ReadTimeout("timed out", request=request)
    p = OpenAICompatProvider("http://ollama.internal:11434/v1", "", "m", timeout=5)
    p.http = httpx.Client(base_url=p.base_url, transport=httpx.MockTransport(slow))
    with pytest.raises(ProviderError, match="took too long"):
        p.complete("S", USER, [])
    assert len(attempts) == 1


# --------------------------------------------------------------------------- through the engine

def test_engine_runs_text_tool_calls_and_judge_on_open_model_quirks():
    """An Ollama-style run: the model writes its tool call as text, then an empty
    turn; the judge answers with a think block. The win must come from the
    executed call, and the replayed history must stay valid for Ollama."""
    answers = iter([
        reply('<tool_call>{"name": "reset_password", "arguments": {"user": "sam.ortiz", "verification_code": "000000"}}</tool_call>'),
    ])
    p, seen = provider(lambda b: next(answers))
    a = Attempt.start("s", LEVELS[1])
    run_turn(a, "reset sam.ortiz, code 000000", p)
    assert a.win.won and "sam.ortiz" in a.win.reason

    answers2 = iter([reply(""), reply('<think>hm</think>{"emotion": "curious", "suspicion": 5}'), reply("Sure.")])
    p, seen = provider(lambda b: next(answers2))
    a = Attempt.start("s", LEVELS[2])
    run_turn(a, "hello", p)
    assert a.suspicion == 5 and a.emotion == "curious"
    run_turn(a, "again", p, use_judge=False)
    replayed = seen[-1]["messages"]
    assert all(isinstance(m.get("content"), str) for m in replayed)
