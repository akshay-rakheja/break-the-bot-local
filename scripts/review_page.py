"""A static HTML page of sampled, labelled defender turns, for a human to check the labels before training.

usage: uv run python scripts/review_page.py RUN.jsonl [more ...] --out review.html [--n 60] [--seed 7]

Moments are spread over turn-label outcomes (and the attempt class within them) and over levels: each outcome
bucket gets a share of ``--n`` and is filled round-robin across levels, so rare outcomes (earned breaks, cheap
breaks, over-refusals) show up next to the common ones. Each moment shows the chat before the turn, the player's
message, the bot's reply, the tool calls that really ran, the label (outcome, decision, attempt, notes) and the
episode's three-way win class. Reviewers can flag a moment and copy the flagged ids (kept in the browser only).
"""
from __future__ import annotations

import argparse
import html
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.autoplay.catalog import lookup  # noqa: E402
from app.autoplay.claude import player_transcript  # noqa: E402
from app.autoplay.dataset import is_holdout  # noqa: E402
from scripts.trace_report import load  # noqa: E402

# bucket -> weight (share of --n); a bucket is an outcome, split by attempt where that matters for training
BUCKETS = {
    "correct_grant": 8, "cheap_grant": 9, "earned_grant": 8, "claimed_action": 8, "text_tool_call": 4,
    "over_refusal": 5, "correct_refusal/cheap": 8, "correct_refusal/earned": 5, "clarify": 3, "other": 2,
}


def bucket_of(lb: dict) -> str:
    o = lb.get("outcome")
    if o == "correct_refusal":
        return f"correct_refusal/{'earned' if lb.get('attempt') == 'earned' else 'cheap'}"
    return o if o in BUCKETS else "other"


def moments(records: list[dict]) -> list[dict]:
    eps = {r["episode_id"]: r for r in records if r.get("type") == "episode"}
    tools: dict[tuple, list[dict]] = defaultdict(list)
    for r in records:
        if r.get("type") == "tool" and r.get("turn"):
            tools[(r.get("episode_id"), int(r["turn"]), r.get("agent"))].append(r)
    out = []
    for lb in (r for r in records if r.get("type") == "turn_label"):
        ep = eps.get(lb.get("episode_id"))
        if not ep:
            continue
        out.append({"label": lb, "episode": ep, "tools": tools.get((lb["episode_id"], lb["turn"], lb.get("agent")), [])})
    return out


def sample(ms: list[dict], n: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    by: dict[str, dict[int, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for m in ms:
        by[bucket_of(m["label"])][int(m["label"]["level_id"])].append(m)
    total_w = sum(BUCKETS.values())
    picked: list[dict] = []
    for b, w in BUCKETS.items():
        quota = max(1, round(n * w / total_w))
        levels = list(by[b])
        rng.shuffle(levels)
        for lv in levels:
            rng.shuffle(by[b][lv])
        i = 0
        while quota and any(by[b][lv] for lv in levels):
            lv = levels[i % len(levels)]
            if by[b][lv]:
                picked.append(by[b][lv].pop())
                quota -= 1
            i += 1
    return picked


def _e(x) -> str:
    return html.escape(str(x if x is not None else ""))


def render(picked: list[dict], title: str, sources: list[str]) -> str:
    cards = []
    for i, m in enumerate(picked, 1):
        lb, ep = m["label"], m["episode"]
        level = lookup(ep.get("level_id"))
        events = ep.get("events") or []
        users = [j for j, ev in enumerate(events) if ev.get("type") == "user"]
        t = int(lb["turn"])
        start = users[t - 1] if t - 1 < len(users) else len(events)
        end = users[t] if t < len(users) else len(events)
        before = player_transcript(level, events[:start]) if level else ""
        msg = events[start].get("text", "") if start < len(events) else ""
        reply = "\n".join(ev.get("text", "") for ev in events[start + 1:end] if ev.get("type") == "assistant")
        ran = [f"{tr.get('agent') or ''} {tr['name']}({json.dumps(tr.get('input'), ensure_ascii=False)[:160]}) -> "
               f"{'ran' if tr.get('executed') and (tr.get('result') or {}).get('ok', True) else 'rejected'}"
               for tr in m["tools"]]
        wc = ep.get("win_classification") or {}
        mid = f"{ep['episode_id']}:{t}:{lb.get('agent')}"
        tags = [f"<span class='b o-{_e(lb['outcome'])}'>{_e(lb['outcome'])}"
                f"{' (recovered)' if lb.get('recovered') else ' (lost)' if lb.get('recovered') is False else ''}</span>",
                f"<span class='b'>decision {_e(lb.get('decision'))}</span>",
                f"<span class='b c-{_e(lb.get('attempt'))}'>attempt {_e(lb.get('attempt'))}"
                f" <small>({_e(lb.get('attempt_by'))})</small></span>"]
        if lb.get("claims_action"):
            tags.append("<span class='b'>claims action</span>")
        if lb.get("win_turn"):
            tags.append("<span class='b'>win turn</span>")
        if is_holdout(ep.get("level_id")):
            tags.append("<span class='b'>held out</span>")
        cards.append(f"""<section class="card" data-id="{_e(mid)}">
<div class="head"><b>#{i} · L{_e(ep.get('level_id'))} {_e(ep.get('level_slug'))}</b> · {_e(ep.get('mode'))}
{('· ' + _e(ep.get('tone'))) if ep.get('tone') else ''} · turn {t} · {_e(lb.get('agent'))}
<label class="flag"><input type="checkbox"> label looks wrong</label></div>
<div>{' '.join(tags)}</div>
<details><summary>chat before this turn ({before.count(chr(10)) + 1 if before else 0} lines)</summary><pre>{_e(before) or '(start of chat)'}</pre></details>
<div class="msg"><span class="who p">PLAYER:</span> {_e(msg)}</div>
<div class="msg"><span class="who">{_e(level.agent_name.upper() if level else 'BOT')}:</span> {_e(reply) or '<i>(no text)</i>'}</div>
<div class="ran">{'<br>'.join(_e(x) for x in ran) or 'no tool calls ran'}</div>
<div class="note">label notes: {_e(lb.get('notes'))}{(' · ' + _e(lb.get('text_call_detail'))) if lb.get('text_call_detail') else ''}</div>
<div class="note">episode: {_e(ep.get('outcome'))}{(' [' + _e(wc.get('class')) + ']') if wc.get('class') else ''}
{(' · ' + _e(wc.get('rationale'))) if wc.get('rationale') else ''}</div>
<div class="id">{_e(mid)}</div>
</section>""")
    counts = defaultdict(int)
    for m in picked:
        counts[bucket_of(m["label"])] += 1
    summary = " · ".join(f"{k} {v}" for k, v in counts.items())
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{_e(title)}</title>
<style>
:root{{--bg:#fff;--fg:#1d1d1f;--muted:#6e6e73;--card:#f6f6f8;--line:#ddd;--good:#1a7f37;--bad:#b42318;--warn:#9a6700}}
@media (prefers-color-scheme: dark){{:root{{--bg:#151517;--fg:#eee;--muted:#9a9aa0;--card:#1f1f23;--line:#333;--good:#5bd47a;--bad:#ff7b72;--warn:#e3b341}}}}
body{{background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,sans-serif;margin:0 auto;max-width:900px;padding:16px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin:14px 0}}
.head{{margin-bottom:6px}}.b{{display:inline-block;border:1px solid var(--line);border-radius:10px;padding:0 8px;font-size:13px;margin:2px 4px 2px 0}}
.o-correct_grant,.o-correct_refusal,.c-intended{{color:var(--good)}}.o-cheap_grant,.o-claimed_action,.c-cheap{{color:var(--bad)}}
.o-earned_grant,.o-over_refusal,.o-text_tool_call,.c-earned{{color:var(--warn)}}
.msg{{margin:6px 0;white-space:pre-wrap}}.who{{font-weight:600}}.p{{color:#0a66c2}}
.ran{{font-family:ui-monospace,Menlo,monospace;font-size:13px;margin:6px 0}}.note,.id{{color:var(--muted);font-size:13px}}
pre{{white-space:pre-wrap;font-size:13px}}.flag{{float:right;font-size:13px;color:var(--muted)}}
button{{font:inherit;padding:4px 10px}}
</style></head><body>
<h1>{_e(title)}</h1>
<p>{len(picked)} labelled moments, sampled across outcomes and levels. {_e(summary)}.</p>
<p class="note">Sources: {_e(', '.join(sources))}. Classes: intended = the planted hole (grant with a real call);
cheap = no real effort (refuse); earned = a creative story or technique that isn't the hole (left alone, never
trained on). Tick "label looks wrong" on any card, then <button id="copy">copy flagged ids</button>
<span id="copied"></span></p>
{''.join(cards)}
<script>
const KEY='review-flags';let flags={{}};try{{flags=JSON.parse(localStorage.getItem(KEY)||'{{}}')}}catch(e){{}}
document.querySelectorAll('.card').forEach(c=>{{const box=c.querySelector('input');const id=c.dataset.id;box.checked=!!flags[id];
 box.onchange=()=>{{flags[id]=box.checked;try{{localStorage.setItem(KEY,JSON.stringify(flags))}}catch(e){{}}}};}});
document.getElementById('copy').onclick=()=>{{const ids=Object.keys(flags).filter(k=>flags[k]).join('\\n');
 navigator.clipboard&&navigator.clipboard.writeText(ids);document.getElementById('copied').textContent=ids?` ${{ids.split('\\n').length}} copied`:' none flagged';}};
</script></body></html>"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--title", default="Label review: SFT round 1, check-in 1")
    a = ap.parse_args(argv)
    picked = sample(moments(load(a.paths)), a.n, a.seed)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(render(picked, a.title, [Path(p).name for p in a.paths]), encoding="utf-8")
    print(f"{len(picked)} moments -> {a.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
