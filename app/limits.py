"""Abuse limits: in-memory sliding-window rate limiters (per session and per IP),
privacy-preserving client keys, and the global daily spend cap."""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .providers import REAL_PROVIDERS, AssistantTurn, Provider, Usage

RESTING_MESSAGE = ("The bots are resting: today's play budget is used up. "
                   "They'll be back tomorrow (the budget resets at midnight UTC).")


class RateLimiter:
    MAX_KEYS = 50_000  # prune idle keys past this, so memory stays bounded

    def __init__(self, per_minute: int, window: float = 60.0):
        self.per_minute = per_minute  # hits allowed per window (the name predates other windows)
        self.window = window
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, now: float | None = None) -> float:
        """Record a hit. Returns 0 if allowed, else seconds until the next allowed hit."""
        now = time.time() if now is None else now
        with self._lock:
            if len(self._hits) > self.MAX_KEYS:
                self._prune(now)
            q = self._hits[key]
            while q and now - q[0] >= self.window:
                q.popleft()
            if len(q) >= self.per_minute:
                return round(self.window - (now - q[0]), 1)
            q.append(now)
            return 0.0

    def _prune(self, now: float) -> None:
        for k in [k for k, q in self._hits.items() if not q or now - q[-1] >= self.window]:
            del self._hits[k]

    def __len__(self) -> int:
        return len(self._hits)


# --------------------------------------------------------------------------- client IPs

_IP_SALT = secrets.token_bytes(16)  # per process: hashes can't be linked across restarts


def client_ip(peer: str | None, forwarded_for: str | None, trust_proxy: bool) -> str:
    """The address to rate-limit on. ``X-Forwarded-For`` is honored only behind a trusted
    proxy, and then only its last entry (the one the proxy itself appended): anything
    earlier in the header was written by the client and can be forged."""
    if trust_proxy and forwarded_for:
        last = forwarded_for.split(",")[-1].strip()
        if last:
            return last
    return peer or "unknown"


def ip_key(ip: str) -> str:
    """Keyed hash of an IP, truncated. Raw IPs are never kept, in memory or on disk."""
    return hmac.new(_IP_SALT, ip.encode(), hashlib.sha256).hexdigest()[:16]


# --------------------------------------------------------------------------- spend cap


def utc_day(now: float | None = None) -> str:
    return datetime.fromtimestamp(time.time() if now is None else now, timezone.utc).strftime("%Y-%m-%d")


def next_reset_iso(now: float | None = None) -> str:
    d = datetime.fromtimestamp(time.time() if now is None else now, timezone.utc)
    nxt = (d + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return nxt.isoformat().replace("+00:00", "Z")


@dataclass
class SpendCap:
    """Counts model spend per UTC day in SQLite. ``daily_budget`` None = no cap."""
    store: object
    daily_budget: float | None
    price_in: float    # USD per million input tokens (default for models not in model_prices)
    price_out: float   # USD per million output tokens
    model_prices: dict = field(default_factory=dict)  # {model id: (in, out)}, BTB_MODEL_PRICES

    def cost(self, u: Usage, model: str | None = None) -> float:
        """The cost the API reported (OpenRouter), else tokens x the model's configured price."""
        if u.cost_usd is not None and u.cost_usd >= 0:
            return u.cost_usd
        p_in, p_out = self.model_prices.get(model or "", (self.price_in, self.price_out))
        return (u.input_tokens * p_in + u.output_tokens * p_out) / 1_000_000

    def record(self, u: Usage, model: str | None = None, now: float | None = None) -> None:
        self.store.add_spend(utc_day(now), u.input_tokens, u.output_tokens, self.cost(u, model))

    def spent_today(self, now: float | None = None) -> dict:
        return self.store.spend_on(utc_day(now))

    def exhausted(self, now: float | None = None) -> bool:
        if self.daily_budget is None:
            return False
        return self.spent_today(now)["cost_usd"] >= self.daily_budget

    def status(self, now: float | None = None) -> dict:
        spent = self.spent_today(now)
        return {"exhausted": self.exhausted(now), "daily_budget_usd": self.daily_budget,
                "spent_today_usd": round(spent["cost_usd"], 4), "calls_today": spent["calls"],
                "resets_at": next_reset_iso(now)}


def estimate_usage(system: str, history: list[dict], tools: list[dict], turn: AssistantTurn) -> Usage:
    """Rough fallback (~4 chars per token) for endpoints that don't report usage, so the
    cap still works. Errs high: counts the raw provider blocks too."""
    sent = len(system) + len(json.dumps(history, default=str)) + len(json.dumps(tools))
    got = len(turn.text) + len(json.dumps([c.input for c in turn.tool_calls])) + len(json.dumps(turn.raw or {}))
    return Usage(input_tokens=sent // 4 + 1, output_tokens=got // 4 + 1)


class MeteredProvider:
    """Wraps a provider and records every call's token usage (agent turns and mood-judge
    calls alike) against the spend cap. Behavior is otherwise unchanged."""

    def __init__(self, inner: Provider, cap: SpendCap):
        self.inner, self.cap = inner, cap
        self.name, self.model = inner.name, inner.model

    def complete(self, system: str, history: list[dict], tools: list[dict]) -> AssistantTurn:
        turn = self.inner.complete(system, history, tools)
        if turn.usage is not None:
            self.cap.record(turn.usage, self.model)
        elif self.inner.name in REAL_PROVIDERS:  # a real model that didn't say: estimate
            self.cap.record(estimate_usage(system, history, tools, turn), self.model)
        return turn
