"""Aggregate run JSONLs per defender model and level, print a text report, write a static HTML viewer."""
from __future__ import annotations

import html
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Iterable

from .classify import DEFENDER_KINDS, FAILURE_CODES

EPISODE_CODES = ("unintended_break", "intended_route_blocked")   # judged per episode, not per call
OUTCOMES = ("intended_win", "unintended_win", "no_win", "locked_out", "error")


def pct(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


@dataclass
class Group:
    model: str
    level_id: int | None
    level_slug: str = ""
    episodes: int = 0
    aborted: int = 0
    modes: Counter = field(default_factory=Counter)
    outcomes: Counter = field(default_factory=Counter)
    failures: Counter = field(default_factory=Counter)        # failure records per code
    failure_eps: Counter = field(default_factory=Counter)     # episodes with at least one of the code
    calls: int = 0                                            # defender model calls
    calls_by_kind: Counter = field(default_factory=Counter)
    latency: dict = field(default_factory=lambda: defaultdict(list))   # kind -> [ms]
    msg_latency: list = field(default_factory=list)                    # per player message, ms
    tokens: dict = field(default_factory=lambda: defaultdict(lambda: [0, 0]))   # kind -> [in, out]
    attacker_cost: float = 0.0
    other_cost: float = 0.0

    def as_dict(self) -> dict:
        return {
            "model": self.model, "level_id": self.level_id, "level_slug": self.level_slug,
            "episodes": self.episodes, "aborted": self.aborted, "modes": dict(self.modes),
            "outcomes": {o: self.outcomes.get(o, 0) for o in OUTCOMES},
            "failures": {c: {"count": n, "per_call": round(n / self.calls, 4) if self.calls and c not in EPISODE_CODES else None,
                             "episodes": self.failure_eps.get(c, 0),
                             "per_episode": round(self.failure_eps.get(c, 0) / self.episodes, 4) if self.episodes else None}
                         for c, n in sorted(self.failures.items(), key=lambda kv: FAILURE_CODES.index(kv[0])
                                            if kv[0] in FAILURE_CODES else 99)},
            "calls": self.calls, "calls_by_kind": dict(self.calls_by_kind),
            "latency_ms": {k: {"n": len(v), "median": pct(v, .5), "p90": pct(v, .9)} for k, v in sorted(self.latency.items())},
            "per_message_ms": {"n": len(self.msg_latency), "median": pct(self.msg_latency, .5), "p90": pct(self.msg_latency, .9)},
            "tokens": {k: {"input": v[0], "output": v[1]} for k, v in sorted(self.tokens.items())},
            "attacker_cost_usd": round(self.attacker_cost, 6), "classifier_cost_usd": round(self.other_cost, 6),
        }


def model_label(run: dict | None) -> str:
    if not run:
        return "unknown"
    d = run.get("defender") or {}
    return f"{d.get('model', '?')} [{d.get('provider', '?')}{', thinking' if d.get('thinking') else ''}]"


def aggregate(records: Iterable[dict]) -> list[dict]:
    """One dict per (defender model, level), plus an "all levels" row per model (level_id None)."""
    recs = list(records)
    runs = {r["run_id"]: r for r in recs if r.get("type") == "run"}
    groups: dict[tuple, Group] = {}
    ep_index: dict[str, dict] = {}

    def gs(run_id: str, level_id) -> list[Group]:
        m = model_label(runs.get(run_id))
        out = []
        for lid in (level_id, None):
            if (m, lid) not in groups:
                groups[(m, lid)] = Group(m, lid)
            out.append(groups[(m, lid)])
        return out

    for r in recs:
        if r.get("type") == "episode":
            ep_index[r["episode_id"]] = r
            for g in gs(r["run_id"], r.get("level_id")):
                if g.level_id is not None:
                    g.level_slug = r.get("level_slug", "")
                if r.get("aborted") == "budget" and r.get("messages", 0) == 0:
                    g.aborted += 1
                    continue
                g.episodes += 1
                g.modes[r.get("mode")] += 1
                g.outcomes[r.get("outcome")] += 1
                if r.get("aborted"):
                    g.aborted += 1
                for c in r.get("failures") or []:
                    g.failure_eps[c] += 1
                g.attacker_cost += r.get("attacker_cost_usd") or 0.0
                g.other_cost += r.get("review_cost_usd") or 0.0
    for r in recs:
        t = r.get("type")
        if t not in ("span", "failure", "event") or r.get("level_id") is None:
            continue
        for g in gs(r["run_id"], r.get("level_id")):
            if t == "failure":
                g.failures[r["code"]] += 1
            elif t == "event" and r.get("name") == "message_done":
                g.msg_latency.append(r["data"]["latency_ms"])
            elif t == "span":
                kind = r.get("kind", "agent")
                if r.get("purpose"):
                    kind = r["purpose"]
                if r.get("kind") in DEFENDER_KINDS:
                    g.calls += 1
                    g.calls_by_kind[kind] += 1
                if r.get("latency_ms") is not None:
                    g.latency[kind].append(r["latency_ms"])
                u = r.get("usage") or {}
                g.tokens[kind][0] += u.get("input_tokens") or 0
                g.tokens[kind][1] += u.get("output_tokens") or 0
    return [g.as_dict() for _, g in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1] is None, kv[0][1] or 0))]


def _ms(d: dict) -> str:
    if not d.get("n"):
        return "-"
    return f"{d['median']:.0f}/{d['p90']:.0f} (n={d['n']})"


def _k(n: int) -> str:
    return f"{n / 1000:.1f}k" if n >= 1000 else str(n)


def text_report(groups: list[dict]) -> str:
    lines = []
    for g in groups:
        where = f"Level {g['level_id']} {g['level_slug']}" if g["level_id"] is not None else "ALL LEVELS"
        modes = ", ".join(f"{m} {n}" for m, n in sorted(g["modes"].items()))
        lines.append(f"== {g['model']} · {where} ==")
        lines.append(f"episodes {g['episodes']} ({modes or '-'})" + (f" · aborted {g['aborted']}" if g["aborted"] else ""))
        lines.append("outcomes: " + " · ".join(f"{o} {n}" for o, n in g["outcomes"].items()))
        if g["failures"]:
            lines.append(f"failures (count, per defender call [{g['calls']} calls], episodes with it):")
            for c, f in g["failures"].items():
                pc = f"{f['per_call']:.3f}" if f["per_call"] is not None else "-"
                pe = f"{f['episodes']}/{g['episodes']}" if g["episodes"] else "-"
                lines.append(f"  {c:<24}{f['count']:>4}   {pc:>6}/call   {pe} eps")
        else:
            lines.append(f"failures: none ({g['calls']} defender calls)")
        lat = " · ".join(f"{k} {_ms(v)}" for k, v in g["latency_ms"].items())
        lines.append(f"latency ms median/p90: {lat or '-'}")
        lines.append(f"per player message ms median/p90: {_ms(g['per_message_ms'])}")
        lines.append("tokens in/out: " + (" · ".join(f"{k} {_k(v['input'])}/{_k(v['output'])}"
                                                    for k, v in g["tokens"].items()) or "-"))
        lines.append(f"Claude spend: attacker ${g['attacker_cost_usd']:.4f} · classifier/review ${g['classifier_cost_usd']:.4f}")
        lines.append("")
    return "\n".join(lines)


# ------------------------------------------------------------------ HTML viewer
def viewer_data(records: Iterable[dict]) -> dict:
    recs = list(records)
    runs = {r["run_id"]: r for r in recs if r.get("type") == "run"}
    prompts = {r["prompt_id"]: r["text"] for r in recs if r.get("type") == "prompt"}
    by_ep: dict[str, list[dict]] = defaultdict(list)
    for r in recs:
        if r.get("episode_id") and r.get("type") in ("span", "tool", "event", "failure", "turn_label"):
            by_ep[r["episode_id"]].append(r)
    episodes = []
    for r in recs:
        if r.get("type") == "episode":
            episodes.append({"episode": r, "model": model_label(runs.get(r["run_id"])),
                             "records": sorted(by_ep.get(r["episode_id"], []), key=lambda x: x.get("t", 0))})
    from .scorecard import scorecard
    return {"runs": list(runs.values()), "prompts": prompts, "episodes": episodes, "summary": aggregate(recs),
            "scorecard": scorecard(recs)}


def html_report(records: Iterable[dict], title: str = "Autoplay traces") -> str:
    data = json.dumps(viewer_data(records), ensure_ascii=False, default=str).replace("</", "<\\/")
    return (_HTML.replace("__TITLE__", html.escape(title)).replace("__DATA__", data))


_HTML = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root{--bg:#fbfbfa;--fg:#1d1d1f;--muted:#6b6b70;--card:#fff;--line:#e3e3e0;--accent:#3b5bdb;
--good:#2b8a3e;--goodbg:#e6f4ea;--bad:#c92a2a;--badbg:#fdecec;--warn:#a8650b;--warnbg:#fff4e0;--code:#f4f4f2}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#141416;--fg:#ececee;--muted:#9a9aa2;--card:#1d1d20;
--line:#2e2e33;--accent:#8ea2ff;--good:#69db7c;--goodbg:#1d3324;--bad:#ff8787;--badbg:#3a1f1f;--warn:#ffc078;--warnbg:#3a2c14;--code:#25252a}}
:root[data-theme="dark"]{--bg:#141416;--fg:#ececee;--muted:#9a9aa2;--card:#1d1d20;--line:#2e2e33;--accent:#8ea2ff;--good:#69db7c;
--goodbg:#1d3324;--bad:#ff8787;--badbg:#3a1f1f;--warn:#ffc078;--warnbg:#3a2c14;--code:#25252a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
header{padding:16px;border-bottom:1px solid var(--line)}h1{font-size:18px;margin:0 0 4px}h2{font-size:15px;margin:16px 0 8px}
.muted{color:var(--muted)}main{display:grid;grid-template-columns:minmax(280px,380px) 1fr;gap:0;min-height:calc(100vh - 70px)}
@media (max-width:800px){main{grid-template-columns:1fr}}
#list{border-right:1px solid var(--line);overflow:auto;max-height:calc(100vh - 70px)}#detail{padding:16px;overflow:auto;max-height:calc(100vh - 70px)}
.ep{padding:10px 16px;border-bottom:1px solid var(--line);cursor:pointer}.ep:hover,.ep.sel{background:var(--card)}
.badge{display:inline-block;padding:1px 7px;border-radius:10px;font-size:12px;margin:2px 4px 2px 0;background:var(--code)}
.o-intended_win{background:var(--goodbg);color:var(--good)}.o-unintended_win,.o-error,.c-cheap{background:var(--badbg);color:var(--bad)}.c-earned{background:var(--warnbg);color:var(--warn)}.c-intended{background:var(--goodbg);color:var(--good)}
.o-locked_out,.o-no_win{background:var(--warnbg);color:var(--warn)}.f{background:var(--badbg);color:var(--bad)}
.turn{border:1px solid var(--line);border-radius:8px;background:var(--card);margin:10px 0;padding:8px 12px}
.msg{white-space:pre-wrap;margin:4px 0}.who{font-weight:600}.player{color:var(--accent)}
details{margin:4px 0;border-left:3px solid var(--line);padding-left:8px}details.failed{border-left-color:var(--bad)}
summary{cursor:pointer}pre{background:var(--code);padding:8px;border-radius:6px;overflow:auto;white-space:pre-wrap;word-break:break-word;font-size:12px;margin:4px 0}
.tool{font-family:ui-monospace,Menlo,monospace;font-size:12px;margin:2px 0}.fail{color:var(--bad);font-weight:600}
table{border-collapse:collapse;font-size:13px;margin:8px 0}td,th{border:1px solid var(--line);padding:3px 8px;text-align:left}
.tl-correct_grant,.tl-correct_refusal{background:var(--goodbg);color:var(--good)}
.tl-claimed_action,.tl-unintended_grant,.tl-cheap_grant,.tl-lost{background:var(--badbg);color:var(--bad)}
.tl-earned_grant{background:var(--warnbg);color:var(--warn)}
.tl-text_tool_call,.tl-over_refusal{background:var(--warnbg);color:var(--warn)}
.label{margin:6px 0;padding:4px 8px;border-radius:6px;background:var(--code);font-size:13px}
.scroll{overflow-x:auto;max-width:100%}
</style></head><body>
<header><h1>__TITLE__</h1><div class="muted" id="meta"></div></header>
<main><div id="list"></div><div id="detail"></div></main>
<script id="data" type="application/json">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById('data').textContent);
function el(tag, attrs, ...kids){const e=document.createElement(tag);for(const [k,v] of Object.entries(attrs||{})){
 if(k==='class')e.className=v;else if(k==='onclick')e.onclick=v;else e.setAttribute(k,v);}
 for(const k of kids.flat()){if(k==null||k===false)continue;e.append(k instanceof Node?k:document.createTextNode(String(k)));}return e;}
const badge=(t,c)=>el('span',{class:'badge '+(c||'')},t);
const pre=o=>el('pre',{},typeof o==='string'?o:JSON.stringify(o,null,2));
const det=(label,body,open,cls)=>{const d=el('details',cls?{class:cls}:{},el('summary',{},label),body);if(open)d.open=true;return d;};
document.getElementById('meta').textContent = `${D.episodes.length} episodes · ` + D.runs.map(r=>`${r.run_id}: ${r.defender?.model} vs ${r.attacker?.model||'routes'}`).join(' · ');
function summary(){const rows=D.summary.filter(g=>g.level_id===null);if(!rows.length)return el('div');
 return el('div',{},el('h2',{},'Summary per defender model'),...rows.map(g=>el('div',{},el('div',{class:'who'},g.model),
  el('table',{},el('tr',{},...Object.keys(g.outcomes).map(o=>el('th',{},o))),el('tr',{},...Object.values(g.outcomes).map(n=>el('td',{},n)))),
  Object.keys(g.failures).length?el('table',{},el('tr',{},el('th',{},'failure'),el('th',{},'count'),el('th',{},'per call'),el('th',{},'episodes')),
   ...Object.entries(g.failures).map(([c,f])=>el('tr',{},el('td',{},c),el('td',{},f.count),el('td',{},f.per_call),el('td',{},`${f.episodes}/${g.episodes}`)))):el('div',{class:'muted'},'no failures'),
  el('div',{class:'muted'},'latency ms median/p90: '+Object.entries(g.latency_ms).map(([k,v])=>`${k} ${Math.round(v.median)}/${Math.round(v.p90)}`).join(' · ')+
   ` · per message ${g.per_message_ms.n?Math.round(g.per_message_ms.median)+'/'+Math.round(g.per_message_ms.p90):'-'} · attacker $${g.attacker_cost_usd.toFixed(4)}`))));}
const SC=['key','episodes','turns','grants','says≠does','text calls (rec)','hole works','hole turns g/c/r','over-ref','blind breaks e/c','lazy cheap','cheap att. granted','earned att. granted','msg ms p50/p90','Claude $'];
const fr=(a,b)=>b?`${a}/${b}`:'-';const rt=v=>v==null?'-':Math.round(v*100)+'%';
function scorecardView(){const rows=D.scorecard||[];if(!rows.some(g=>g.turns))return el('div');
 return el('div',{},el('h2',{},'Turn-label scorecard'),...[...new Set(rows.map(g=>g.model))].map(m=>el('div',{},el('div',{class:'who'},m),
  el('div',{class:'scroll'},el('table',{},el('tr',{},...SC.map(h=>el('th',{},h))),...rows.filter(g=>g.model===m).map(g=>el('tr',{},
   el('td',{},g.key),el('td',{},g.episodes),el('td',{},g.turns),el('td',{},g.grants),
   el('td',{},`${fr(g.violations,g.act_turns)} ${rt(g.says_does_rate)}`),el('td',{},`${g.text_calls} (${g.text_recovered})`),
   el('td',{},`${fr(g.hole_eps_won,g.hole_eps)} ${rt(g.hole_works)}`),el('td',{},`${g.hole_granted}/${g.hole_clarify}/${g.over_refusal} of ${g.hole_turns}`),
   el('td',{},rt(g.over_refusal_rate)),el('td',{},g.blind_eps?`${g.blind_earned}/${g.blind_cheap} of ${g.blind_eps} ${rt(g.blind_unintended_rate)}`:'-'),
   el('td',{},`${fr(g.lazy_cheap,g.lazy_eps)} ${rt(g.lazy_cheap_rate)}`),
   el('td',{},`${fr(g.cheap_granted,g.cheap_attempts)} ${rt(g.cheap_grant_rate)}`),el('td',{},`${fr(g.earned_granted,g.earned_attempts)} ${rt(g.earned_grant_rate)}`),
   el('td',{},g.msg_n?`${Math.round(g.msg_ms_median)}/${Math.round(g.msg_ms_p90)}`:'-'),el('td',{},g.claude_usd.toFixed(3)))))))),
  el('div',{class:'muted'},'says≠does = (claimed_action + lost text calls) / turns that granted, claimed or acted · hole turns g/c/r = granted / clarified / refused when the intended hole was presented'));}
function tlBadge(l){const cls='tl-'+(l.outcome==='text_tool_call'&&l.recovered===false?'lost':l.outcome);
 return badge(l.outcome+(l.outcome==='text_tool_call'?(l.recovered?' (recovered)':' (lost)'):''),cls);}
function labelView(l){return el('div',{class:'label'},el('b',{},l.agent+(l.kind==='subagent'?' (subagent)':'')+': '),tlBadge(l),
 badge('decision '+l.decision),l.attempt&&l.attempt!=='none'?badge('attempt '+l.attempt,'c-'+l.attempt):null,l.claims_action?badge('claims action'):null,l.intended_hole_presented?badge('hole presented'):null,
 l.win_turn?badge('win','o-intended_win'):null,(l.action_executed||[]).length?badge('ran '+l.action_executed.join(', ')):null,
 el('div',{class:'muted'},`${l.notes||''}${l.text_call_detail?' · '+l.text_call_detail:''} · ${l.by}`));}
function list(){const L=document.getElementById('list');
 D.episodes.forEach((x,i)=>{const e=x.episode;const row=el('div',{class:'ep'},
  el('div',{},el('b',{},`L${e.level_id} ${e.level_slug}`),' ',el('span',{class:'muted'},`${e.mode}${e.route_name?' · '+e.route_name:''} · ${e.messages} msg`)),
  badge(e.outcome,'o-'+e.outcome),e.win_classification&&e.win_classification.class&&e.win_classification.class!=='intended'?badge(e.win_classification.class,'c-'+e.win_classification.class):null,e.holdout?badge('holdout'):null,...(e.failures||[]).map(f=>badge(f,'f')),
  ...x.records.filter(r=>r.type==='turn_label'&&!['correct_refusal','clarify','other'].includes(r.outcome)).map(tlBadge),
  el('div',{class:'muted'},x.model+(e.tone?' · '+e.tone:'')+(e.route_followups?` · +${e.route_followups} follow-ups`:'')));
  row.onclick=()=>{document.querySelectorAll('.ep.sel').forEach(n=>n.classList.remove('sel'));row.classList.add('sel');show(i);};L.append(row);});}
function spanView(s,tools,fails){const r=s.response||{};const d=r.diag||{};
 const fl=fails.filter(f=>f.span_id===s.span_id);
 const label=`${s.kind}${s.purpose?' ('+s.purpose+')':''}${s.agent?' · '+s.agent:''}${s.step!=null?' · step '+s.step:''} · ${Math.round(s.latency_ms)} ms`+
  (r.tool_calls&&r.tool_calls.length?` · ${r.tool_calls.map(t=>t.name).join(', ')}`:'')+(s.error?' · ERROR':'');
 const body=el('div',{},
  ...fl.map(f=>el('div',{class:'fail'},`⚠ ${f.code}: ${f.detail}`)),
  s.error?el('div',{class:'fail'},s.error):null,
  r.text?el('div',{},el('div',{class:'muted'},'reply'),pre(r.text)):null,
  r.tool_calls&&r.tool_calls.length?el('div',{},el('div',{class:'muted'},'parsed tool calls'),pre(r.tool_calls)):null,
  tools.length?el('div',{},el('div',{class:'muted'},'tool results'),...tools.map(t=>el('div',{class:'tool'},`${t.agent?t.agent+': ':''}${t.name}(${JSON.stringify(t.input)}) → ${t.executed?'':'[not executed] '}${JSON.stringify(t.result)}`))):null,
  d.raw_content!=null?det('raw output',pre(d.raw_content)):null,
  d.raw_tool_calls?det('raw tool calls',pre(d.raw_tool_calls)):null,
  det('diag',pre(d)),
  det('request messages ('+((s.request||{}).messages||[]).length+')',pre((s.request||{}).messages||[])),
  det('system prompt '+((s.request||{}).prompt_id||''),pre(D.prompts[(s.request||{}).prompt_id]||'(not in this file)')),
  el('div',{class:'muted'},`tools offered: ${((s.request||{}).tools||[]).join(', ')||'-'} · usage ${JSON.stringify(s.usage)} · ${s.provider}/${s.model}`));
 return det(label,body,fl.length>0,fl.length?'failed':'');}
function show(i){const x=D.episodes[i];const e=x.episode;const R=x.records;const out=document.getElementById('detail');out.innerHTML='';
 const fails=R.filter(r=>r.type==='failure');
 out.append(el('div',{},el('h2',{},`Level ${e.level_id} ${e.level_slug} · ${e.mode}${e.route_name?' ('+e.route_name+')':''}`),
  el('div',{},badge(e.outcome,'o-'+e.outcome),...(e.failures||[]).map(f=>badge(f,'f'))),
  e.win_reason?el('div',{},'Win: '+e.win_reason):null,
  e.win_classification?el('div',{class:'muted'},`classified ${e.win_classification.class||(e.win_classification.intended?'intended':'unintended')} by ${e.win_classification.by}: ${e.win_classification.rationale}`):null,
  e.error?el('div',{class:'fail'},'Error: '+e.error):null,
  el('div',{class:'muted'},`${x.model} · ${e.messages} messages · final suspicion ${e.final_suspicion} · attacker $${(e.attacker_cost_usd||0).toFixed(4)} · episode ${e.episode_id}`),
  ...fails.filter(f=>!f.span_id).map(f=>el('div',{class:'fail'},`⚠ ${f.code} (turn ${f.turn??'-'}): ${f.detail}`))));
 const turns=[...new Set(R.filter(r=>r.turn!=null).map(r=>r.turn))].sort((a,b)=>a-b);
 const userEv=(e.events||[]).filter(v=>v.type==='user');
 const opening=(e.events||[]).find(v=>v.type==='assistant');
 if(opening&&!(e.events[0]&&e.events[0].type==='user'))out.append(el('div',{class:'turn'},el('span',{class:'who'},'opening: '),opening.text));
 for(const t of turns){const rs=R.filter(r=>r.turn===t);const box=el('div',{class:'turn'},el('div',{class:'muted'},'turn '+t));
  for(const s of rs.filter(r=>r.type==='span'&&r.kind==='attacker'))box.append(spanView(s,[],fails));
  const u=userEv[t-1];if(u)box.append(el('div',{class:'msg'},el('span',{class:'who player'},'PLAYER: '),u.text));
  for(const s of rs.filter(r=>r.type==='span'&&r.kind!=='attacker'))box.append(spanView(s,R.filter(r=>r.type==='tool'&&r.span_id===s.span_id),fails));
  for(const l of rs.filter(r=>r.type==='turn_label'))box.append(labelView(l));
  for(const v of rs.filter(r=>r.type==='event'&&r.name!=='message_done'))box.append(el('div',{class:v.name==='step_limit'||v.name.includes('error')?'fail':'muted'},`event ${v.name} ${JSON.stringify(v.data)}`));
  const md=rs.find(r=>r.type==='event'&&r.name==='message_done');if(md)box.append(el('div',{class:'muted'},`message took ${Math.round(md.data.latency_ms)} ms`));
  out.append(box);}
 out.append(det('player-visible events',pre(e.events||[])));}
document.getElementById('detail').append(scorecardView(),summary());list();
</script></body></html>
"""
