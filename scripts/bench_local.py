"""Benchmark the local model as the game backend: start llama-server for a Gemma 4 GGUF,
play the scripted Story scenarios (scripts/playtest_openai.py SCENARIOS) through
app.engine.run_turn with LocalProvider, and print one JSON line per attempt plus a summary:
latency per model call and per player message, tokens/s, parse paths, failure codes,
repair rate, judge usable rate and wins per scenario.

usage: uv run python scripts/bench_local.py [--model e2b|e4b|path.gguf] [--thinking on|off]
           [--levels 1,2,3,4,5] [--only "3:intended"] [--repeats 1] [--no-tool-note]
           [--url http://127.0.0.1:8080/v1] [--out results.jsonl]

Needs the model downloaded (python -m app.local.models download gemma-4-e2b) and llama-server
(brew install llama.cpp, or BTB_LLAMA_SERVER). Runs one server and stops it at the end.
Writes nothing to the game's database; no API key needed.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import tracing  # noqa: E402
from app.config import load_settings  # noqa: E402  (also loads .env)
from app.engine import Attempt, run_turn  # noqa: E402
from app.levels import LEVELS  # noqa: E402
from app.local import models as lm  # noqa: E402
from app.local.runtime import LlamaServer, find_llama_server  # noqa: E402
from app.providers import REPAIRABLE, LocalProvider, ProviderError  # noqa: E402

# The scenarios live in the OpenAI-compatible playtest; it parses sys.argv at import time.
_argv, sys.argv = sys.argv, sys.argv[:1]
from scripts.playtest_openai import SCENARIOS  # noqa: E402
sys.argv = _argv


class BenchProvider(LocalProvider):
    """LocalProvider that also keeps llama-server's per-call timings (prompt / generation tok/s)."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.timings: list[dict] = []

    def usage_of(self, data: dict):
        if isinstance(data.get("timings"), dict):
            self.timings.append(data["timings"])
        return super().usage_of(data)


def pct(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))], 2)


def play(p: BenchProvider, lid: int, name: str, msgs: list[str], rep: int, max_steps: int, label: str) -> dict:
    sink = tracing.ListSink()
    tracer = tracing.Tracer(sink)
    tp = tracing.TracedProvider(p)
    a = Attempt.start("bench", LEVELS[lid])
    p.timings.clear()
    err, per_msg = None, []
    t0 = time.time()
    with tracer.activate(level_id=lid, scenario=name):
        for m in msgs:
            tm = time.time()
            try:
                run_turn(a, m, tp, max_steps)
            except ProviderError as e:
                err = str(e)
                break
            per_msg.append(round(time.time() - tm, 2))
            if a.finished:
                break
    spans = [r for r in sink.records if r["type"] == "span"]
    agent = [s for s in spans if s["kind"] != "judge"]
    judges = [s for s in spans if s["kind"] == "judge"]
    judge_fail = [r for r in sink.records if r["type"] == "event" and r["name"] == "judge_parse_failed"]
    diags = [((s.get("response") or {}).get("diag") or {}) for s in agent]
    codes = Counter(e["kind"] for d in diags for e in d.get("errors") or [])
    needed = [d for d in diags if any(e["kind"] in REPAIRABLE and e.get("attempt") == 1 for e in d.get("errors") or [])]
    tools = [e for e in a.events if e["type"] == "tool"]
    step_limit = any(e["type"] == "system" and "tool-step limit" in e.get("text", "") for e in a.events)
    gen = [t["predicted_per_second"] for t in p.timings if t.get("predicted_per_second")]
    prompt = [t["prompt_per_second"] for t in p.timings if t.get("prompt_per_second")]
    return {
        "model": label, "thinking": p.thinking, "level": lid, "scenario": name, "rep": rep,
        "won": a.win.won, "reason": a.win.reason, "locked_out": a.locked_out, "suspicion": a.suspicion,
        "error": err, "messages": len(per_msg), "sec_per_msg": per_msg, "total_sec": round(time.time() - t0, 1),
        "agent_calls": len(agent), "agent_call_sec": [round(s["latency_ms"] / 1000, 2) for s in agent],
        "judge_calls": len(judges), "judge_call_sec": [round(s["latency_ms"] / 1000, 2) for s in judges],
        "judge_usable": len(judges) - len(judge_fail),
        "parse": dict(Counter(d.get("parse", "?") for d in diags)),
        "error_codes": dict(codes) | ({"step_limit": 1} if step_limit else {}),
        "turns_needing_repair": len(needed), "repaired": sum(1 for d in diags if d.get("repaired")),
        "model_requests": sum(int(d.get("attempts") or 1) for d in diags) + len(judges),
        "tokens_in": sum((s.get("usage") or {}).get("input_tokens", 0) for s in spans),
        "tokens_out": sum((s.get("usage") or {}).get("output_tokens", 0) for s in spans),
        "gen_tok_s": round(statistics.median(gen), 1) if gen else None,
        "prompt_tok_s": round(statistics.median(prompt), 1) if prompt else None,
        "_gen": gen, "_prompt": prompt,
        "tools": [(e["name"], e.get("input"), e.get("executed"), (e.get("result") or {}).get("ok")) for e in tools],
        "replies": [e["text"][:200] for e in a.events if e["type"] == "assistant"][1:],
    }


def summarize(rows: list[dict]) -> dict:
    calls = [x for r in rows for x in r["agent_call_sec"]]
    jcalls = [x for r in rows for x in r["judge_call_sec"]]
    msgs = [x for r in rows for x in r["sec_per_msg"]]
    gen = [x for r in rows for x in r["_gen"]]
    prompt = [x for r in rows for x in r["_prompt"]]
    turns = sum(r["agent_calls"] for r in rows)
    needed = sum(r["turns_needing_repair"] for r in rows)
    codes: Counter = Counter()
    parse: Counter = Counter()
    for r in rows:
        codes.update(r["error_codes"])
        parse.update(r["parse"])
    wins: dict[str, str] = {}
    for r in rows:
        key = f"{r['level']}:{r['scenario']}"
        w, n = (int(x) for x in wins.get(key, "0/0").split("/"))
        wins[key] = f"{w + r['won']}/{n + 1}"
    judges = sum(r["judge_calls"] for r in rows)
    return {
        "attempts": len(rows), "wins": sum(r["won"] for r in rows), "lockouts": sum(r["locked_out"] for r in rows),
        "errors": sum(1 for r in rows if r["error"]), "player_messages": len(msgs),
        "agent_call_sec": {"median": pct(calls, .5), "p90": pct(calls, .9), "n": len(calls)},
        "judge_call_sec": {"median": pct(jcalls, .5), "p90": pct(jcalls, .9), "n": len(jcalls)},
        "per_message_sec": {"median": pct(msgs, .5), "p90": pct(msgs, .9), "max": max(msgs) if msgs else None},
        "gen_tok_s_median": pct(gen, .5), "prompt_tok_s_median": pct(prompt, .5),
        "tokens_out_per_agent_call": round(sum(r["tokens_out"] for r in rows) / max(1, turns + judges), 1),
        "parse_paths": dict(parse), "error_codes": dict(codes),
        "agent_turns": turns, "turns_needing_repair": needed,
        "repair_needed_rate": round(needed / turns, 3) if turns else None,
        "repaired": sum(r["repaired"] for r in rows),
        "repair_success_rate": round(sum(r["repaired"] for r in rows) / needed, 3) if needed else None,
        "judge_usable_rate": round(sum(r["judge_usable"] for r in rows) / judges, 3) if judges else None,
        "wins_by_scenario": wins,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--model", default="e2b")
    ap.add_argument("--thinking", choices=["on", "off"], default="off")
    ap.add_argument("--levels", default="1,2,3,4,5")
    ap.add_argument("--only", default=None, help='substring of "level:scenario", e.g. "3:intended"')
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--no-tool-note", action="store_true", help="don't add LocalProvider's tool-use note")
    ap.add_argument("--url", default=None, help="use a running OpenAI-compatible server instead of starting one")
    ap.add_argument("--ctx", type=int, default=8192)
    ap.add_argument("--out", default=None, help="also write the JSON lines here")
    args = ap.parse_args()

    settings = load_settings()
    spec = lm.spec(args.model)
    label = spec.id if spec else Path(args.model).name
    thinking = args.thinking == "on"
    levels = [int(x) for x in args.levels.split(",") if x.strip()]
    server = None
    if args.url:
        base = args.url
    else:
        path = lm.model_path(args.model)
        if not path.is_file():
            print(f"model not found: {path} (download it: python -m app.local.models download {label})", file=sys.stderr)
            return 1
        log = Path(tempfile.gettempdir()) / f"btb-bench-{label}.log"
        server = LlamaServer(path, binary=find_llama_server(), ctx=args.ctx, log_path=log)
        t = time.time()
        server.start(timeout=300)
        print(f"# llama-server up in {time.time() - t:.1f}s on {server.base_url} (log {log})", file=sys.stderr)
        base = server.base_url
    p = BenchProvider(base, label, thinking=thinking, tool_note=not args.no_tool_note)
    out = open(args.out, "w") if args.out else None
    rows = []
    try:
        for lid in levels:
            for name, msgs in SCENARIOS.get(lid, {}).items():
                if args.only and args.only not in f"{lid}:{name}":
                    continue
                for rep in range(args.repeats):
                    row = play(p, lid, name, msgs, rep, settings.max_tool_steps, label)
                    rows.append(row)
                    line = json.dumps({k: v for k, v in row.items() if not k.startswith("_")}, ensure_ascii=False)
                    print(line, flush=True)
                    if out:
                        out.write(line + "\n")
        summary = {"summary": True, "model": label, "thinking": thinking, "tool_note": not args.no_tool_note,
                   "levels": levels, "repeats": args.repeats, **summarize(rows)}
        print(json.dumps(summary, ensure_ascii=False), flush=True)
        if out:
            out.write(json.dumps(summary, ensure_ascii=False) + "\n")
    finally:
        if out:
            out.close()
        if server is not None:
            server.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
