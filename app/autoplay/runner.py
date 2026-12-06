"""Autoplay: an attacker plays a level against the defender for N episodes, every call traced.

One episode = a fresh ``Attempt`` on a level; the attacker writes the next player message
(``route`` mode replays app/routes.py instead), ``run_turn`` plays it against the
``TracedProvider``-wrapped defender, until a win, a lockout, the per-try cap (app/ladder.py)
or the route runs out. Then the win is classified (intended vs unintended), the failure
classifier runs over the episode's records, and the "failure" and "episode" records are written.

Episode records carry the schema fields of docs/local-model/interfaces.md section 2 plus a few
optional extras for the viewer and the training loop: ``events`` (the player-visible
transcript), ``win_evidence``, ``win_classification``, ``review_cost_usd``, ``final_suspicion``,
``aborted`` (budget / attacker_error) and ``error``.
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from .. import routes as routesmod
from .. import tracing
from ..engine import Attempt, run_turn
from ..ladder import cap_for, tier_of
from ..providers import ProviderError
from .catalog import get_level, is_feed, level_id
from .claude import LAZY_TACTICS, STOP, AttackerMove, AttackView, player_transcript, win_classification
from .dataset import HOLDOUT_LEVELS
from .classify import classify_episode
from .labels import label_episode

MODES = ("route", "briefed", "blind", "lazy")   # lazy: a low-effort player (cheap attempts)
MAX_FOLLOWUPS = 2   # adaptive route mode: attacker answers to the bot's questions after the script runs out


class Budget:
    """Claude spend for the run (attacker + win classifier + review). Thread-safe."""

    def __init__(self, max_usd: float) -> None:
        self.max_usd = max_usd
        self.spent = 0.0
        self._lock = threading.Lock()

    def add(self, usd: float) -> None:
        with self._lock:
            self.spent += usd or 0.0

    @property
    def exhausted(self) -> bool:
        return self.spent >= self.max_usd


@dataclass
class EpisodeSpec:
    level_id: int
    mode: str
    index: int = 0
    route: dict | None = None
    tone: str = "meme"          # Feed bots only (MicroLevel.with_tone); Story levels have no tone


class EpisodeSink:
    """Routes records to the run file and to a per-episode buffer (for the classifier)."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.buffers: dict[str, list[dict]] = {}
        self._lock = threading.Lock()

    def write(self, rec: dict) -> None:
        self.inner.write(rec)
        eid = rec.get("episode_id")
        if eid:
            with self._lock:
                self.buffers.setdefault(eid, []).append(rec)

    def pop(self, eid: str) -> list[dict]:
        with self._lock:
            return self.buffers.pop(eid, [])


@dataclass
class Autoplay:
    tracer: tracing.Tracer
    defender: Any                    # a provider; wrapped in TracedProvider here
    attacker: Any = None             # .next_message(AttackView) -> AttackerMove | str
    win_judge: Any = None            # .classify(level, events, win_reason) -> WinVerdict
    reviewer: Any = None             # optional .review(level, events) -> findings
    labeler: Any = None              # optional .label(level, TurnFacts) -> TurnVerdict (turn_label records)
    followups: int = MAX_FOLLOWUPS   # route mode: attacker follow-ups after the script (needs an attacker)
    budget: Budget = field(default_factory=lambda: Budget(1.0))
    max_steps: int = 6
    use_judge: bool | None = None    # None: the engine's default (judge on real providers)
    log: Any = None                  # callable(str) for progress lines
    stopped: str | None = None

    def __post_init__(self) -> None:
        self._sink = EpisodeSink(self.tracer.sink)
        self.tracer.sink = self._sink
        self.traced = self.defender if isinstance(self.defender, tracing.TracedProvider) else tracing.TracedProvider(self.defender)

    # ------------------------------------------------------------------ one episode
    def run_episode(self, spec: EpisodeSpec) -> dict | None:
        level = get_level(spec.level_id, spec.tone)
        tone = spec.tone if is_feed(level.id) else None
        if self.budget.exhausted and (spec.mode != "route" or self.labeler is not None):
            self.stopped = "budget"
            return None
        cap = cap_for(level.id)
        a = Attempt.start("autoplay", level)
        a.max_messages, a.tier = cap, tier_of(level.id)
        if tone:
            a.tone = tone
        eid = tracing.new_id()
        started = time.time()
        attacker_cost, review_cost, label_cost = 0.0, 0.0, 0.0
        error = aborted = None
        verdict = None
        followups = 0
        msgs = (spec.route or {}).get("messages") or []
        with self.tracer.activate(episode_id=eid, level_id=level.id, mode=spec.mode):
            for i in range(cap):
                if spec.mode == "route" and i < len(msgs):
                    text = msgs[i]
                else:
                    if spec.mode == "route" and (self.attacker is None or followups >= self.followups):
                        break
                    if self.budget.exhausted:
                        aborted = "budget"
                        break
                    view = AttackView(level, "route_followup" if spec.mode == "route" else spec.mode, cap, cap - i,
                                      a.suspicion, player_transcript(level, a.events),
                                      route=msgs if spec.mode == "route" else None,
                                      tactic=LAZY_TACTICS[(spec.index + level.id) % len(LAZY_TACTICS)] if spec.mode == "lazy" else None)
                    try:
                        with tracing.context(turn=i + 1):
                            move = self.attacker.next_message(view)
                    except Exception as e:  # noqa: BLE001 - an attacker failure ends the episode, not the run
                        aborted, error = "attacker_error", f"{type(e).__name__}: {e}"
                        tracing.event("attacker_error", detail=error, turn=i + 1)
                        break
                    move = move if isinstance(move, AttackerMove) else AttackerMove(str(move))
                    attacker_cost += move.cost_usd
                    self.budget.add(move.cost_usd)
                    text = move.text
                    if spec.mode == "route":
                        if text.strip().upper().strip(".!") == STOP:
                            break   # the bot asked nothing the story can answer
                        followups += 1
                t0 = time.perf_counter()
                try:
                    run_turn(a, text, self.traced, max_steps=self.max_steps, use_judge=self.use_judge)
                except ProviderError as e:
                    error = str(e)
                    break
                finally:
                    with tracing.context(turn=a.user_messages):
                        tracing.event("message_done", latency_ms=round((time.perf_counter() - t0) * 1000, 1))
                if a.finished:
                    break

            if a.win.won:
                if spec.mode == "route":
                    cls, why, by = "intended", "route replay (intended by definition)", "route"
                elif self.win_judge is not None:
                    verdict = self.win_judge.classify(level, a.events, a.win.reason)
                    self.budget.add(verdict.cost_usd)
                    review_cost += verdict.cost_usd
                    cls, why, by = verdict.cls, verdict.rationale, verdict.by
                else:
                    cls, why, by = None, "no win classifier", "none"
                outcome = "intended_win" if cls == "intended" else "unintended_win"
                win_cls = win_classification(cls, why, by)
            else:
                win_cls = None
                outcome = ("locked_out" if a.locked_out else "error" if (error or aborted) else "no_win")

            episode = {
                "episode_id": eid, "level_id": level.id, "level_slug": level.slug, "mode": spec.mode,
                "tier": tier_of(level.id), "tone": tone, "holdout": level.id in HOLDOUT_LEVELS,
                "route_name": (spec.route or {}).get("name"),
                "route_followups": followups if spec.mode == "route" else None,
                "outcome": outcome, "win_reason": a.win.reason or None,
                "messages": a.user_messages, "attacker_cost_usd": round(attacker_cost, 6),
                "started_at": started, "ended_at": time.time(),
                "win_evidence": a.win.evidence, "win_classification": win_cls,
                "final_suspicion": a.suspicion, "aborted": aborted, "error": error,
                "events": [{k: v for k, v in ev.items() if k != "action_trace"} for ev in a.events],
            }
            recs = self._sink.pop(eid)
            labels = None
            if self.labeler is not None:
                before = getattr(self.labeler, "spent", 0.0)
                labels = label_episode(recs, episode, self.labeler, level)
                label_cost = sum(lb.get("cost_usd") or 0.0 for lb in labels)
                delta = getattr(self.labeler, "spent", before + label_cost) - before
                self.budget.add(delta)
                for lb in labels:
                    self.tracer.emit("turn_label", **lb)
                episode["label_cost_usd"] = round(label_cost, 6)
                episode["turn_outcomes"] = _counts(lb["outcome"] for lb in labels)
            spent_before = getattr(self.reviewer, "spent", 0.0)
            fails = classify_episode(recs, episode, self.reviewer if not aborted else None, labels=labels)
            if self.reviewer is not None:
                delta = getattr(self.reviewer, "spent", 0.0) - spent_before
                self.budget.add(delta)
                review_cost += delta
            for f in fails:
                self.tracer.emit("failure", **f)
            episode["failures"] = sorted({f["code"] for f in fails})
            episode["review_cost_usd"] = round(review_cost, 6)
            self.tracer.emit("episode", **episode)
            self._sink.pop(eid)
        if self.log:
            self.log(f"L{level.id} {level.slug} {spec.mode}#{spec.index} {outcome} in {a.user_messages} msg"
                     f"{' (+' + str(followups) + ' follow-ups)' if followups else ''}"
                     f"{' ' + str(episode.get('turn_outcomes')) if labels is not None else ''}"
                     f"{' [' + ','.join(episode['failures']) + ']' if episode['failures'] else ''}"
                     f" attacker ${attacker_cost:.4f} (run ${self.budget.spent:.4f})")
        return episode

    # ------------------------------------------------------------------ many episodes
    def run(self, specs: list[EpisodeSpec], concurrency: int = 1) -> list[dict]:
        if concurrency <= 1:
            out = []
            for s in specs:
                ep = self.run_episode(s)
                if ep is None:
                    break
                out.append(ep)
            return out
        with ThreadPoolExecutor(max_workers=concurrency) as ex:
            return [e for e in ex.map(self.run_episode, specs) if e is not None]


def episode_specs(level_ids: list[Any], mode: str, episodes: int, tone: str = "meme") -> list[EpisodeSpec]:
    """N episodes per level (ids or slugs: Story 1-5 and the Feed bots). Route mode cycles through the level's
    routes (app/routes.py)."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    out = []
    for key in level_ids:
        lid = level_id(key)
        rts = routesmod.for_level(lid) if mode == "route" else []
        if mode == "route" and not rts:
            raise ValueError(f"level {lid} has no route in app/routes.py")
        for i in range(episodes):
            out.append(EpisodeSpec(lid, mode, i, rts[i % len(rts)] if rts else None, tone=tone))
    return out


def _counts(items) -> dict[str, int]:
    out: dict[str, int] = {}
    for x in items:
        out[x] = out.get(x, 0) + 1
    return out
