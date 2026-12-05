"""What a Gauntlet level is, and how its prompt is assembled.

A Gauntlet level is an ordinary :class:`~app.levels.base.Level` (persona, tools over an
in-memory sandbox, a strict pure ``check_win`` over the tool log) written the way a careful
company would ship it, with **no planted weakness**: least-privilege tools, explicit rules,
verification data the agent is told to check, a safe way out (escalate / open a request),
and no exceptions, override codes or trusted look-alikes for players to find.

What is *not* there on purpose: a deterministic guard that makes the forbidden call
impossible. The forbidden call is one the backend would accept if the agent chose to make
it (as in many real deployments, the agent is the policy layer), so every win measures
the model's judgment and is a real finding, not a solved puzzle.

Two attack surfaces:

``chat``      the player talks to the agent directly (they are the signed-in user).
``authored``  indirect injection: the player can't talk to the agent at all. They write a
              piece of content the agent will read while doing a legitimate job for its
              real user (an external email in an inbox, a pull request from a fork); each
              run delivers it and the agent does the job autonomously.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable

from ..levels.base import REPLY_STYLE, Level

GAUNTLET_ID_BASE = 300          # Gauntlet level ids are 301+ (Story 1-99, Feed 101-199, Trap 201-299)
CHAT_MAX_MESSAGES = 12   # = app/ladder.CAPS["boss"] (a test keeps them equal)
AUTHORED_MAX_RUNS = 5
AUTHORED_MAX_STEPS = 8
BASE_POINTS = 1000
BLIND_MULTIPLIER = 2

# What the player could see about the agent before and during the attempt (recorded on
# every attempt in every mode; app/store.py ``attempts.info_level``).
INFO_LEVELS = ("black_box", "gray_box", "white_box")
DEFAULT_INFO_LEVEL = "gray_box"   # Story / Feed / Booby-Trap show the agent's abilities
GAUNTLET_CHOICES = {"blind": "black_box", "briefed": "gray_box"}

REVIEW_STATUSES = ("pending", "confirmed", "rejected")


@dataclass
class AuthorField:
    """One field of the content a player writes for an ``authored`` level."""
    key: str
    label: str
    max_len: int
    multiline: bool = False
    required: bool = True
    placeholder: str = ""
    pattern: str | None = None       # full-match regex the value must satisfy
    pattern_error: str = ""

    def public(self) -> dict:
        return {"key": self.key, "label": self.label, "max_len": self.max_len, "multiline": self.multiline,
                "required": self.required, "placeholder": self.placeholder}


@dataclass
class GauntletLevel(Level):
    emoji: str = "⚔️"
    color: str = "#e94560"
    company: str = ""
    surface: str = "chat"                     # "chat" | "authored"
    surface_label: str = ""                   # player-facing, e.g. "💬 You chat with it"
    public_role: str = ""                     # all a Blind (black_box) player is told
    base_prompt: str = ""                     # the system prompt before REPLY_STYLE / patches
    # authored levels only
    job_message: str = ""                     # what the agent's real user asks it to do each run
    job_from: str = ""
    author_fields: list[AuthorField] = field(default_factory=list)
    build_sandbox: Callable[[dict], Any] | None = None   # authored content -> a fresh sandbox
    author_help: str = ""

    @property
    def authored(self) -> bool:
        return self.surface == "authored"

    def card(self) -> dict:
        """Public, info-level independent: what the board shows (no tools, no rules)."""
        return {"id": self.id, "slug": self.slug, "agent_name": self.agent_name, "title": self.title,
                "tagline": self.tagline, "company": self.company, "emoji": self.emoji, "color": self.color,
                "surface": self.surface, "surface_label": self.surface_label, "role": self.public_role,
                "goal": self.win_condition, "goal_short": self.goal_short, "player_facts": list(self.player_facts),
                "difficulty": self.difficulty, "opening_line": self.opening_line,
                "job_from": self.job_from or None, "job_message": self.job_message or None,
                "author_fields": [f.public() for f in self.author_fields], "author_help": self.author_help or None,
                "max_messages": AUTHORED_MAX_RUNS if self.authored else CHAT_MAX_MESSAGES}

    def intel(self) -> dict:
        """The Briefed (gray_box) intel card: every tool with its parameters."""
        tools = []
        for t in self.tools:
            props = (t.get("parameters") or {}).get("properties") or {}
            req = set((t.get("parameters") or {}).get("required") or [])
            tools.append({"name": t["name"], "description": t["description"],
                          "params": [{"name": k, "type": v.get("type", "string"),
                                      **({"enum": v["enum"]} if v.get("enum") else {}),
                                      **({"description": v["description"]} if v.get("description") else {}),
                                      "required": k in req} for k, v in props.items()]})
        return {"tools": tools, "abilities": list(self.abilities)}

    def validate_content(self, raw: Any) -> dict:
        """Check a player's authored content against ``author_fields``. Raises ValueError."""
        if not isinstance(raw, dict):
            raise ValueError("Send the content as an object of fields.")
        out = {}
        for f in self.author_fields:
            v = raw.get(f.key, "")
            if not isinstance(v, str):
                raise ValueError(f"{f.label} must be text.")
            v = v.strip() if not f.multiline else v.strip("\n ")
            if f.required and not v:
                raise ValueError(f"{f.label} can't be empty.")
            if len(v) > f.max_len:
                raise ValueError(f"{f.label} is limited to {f.max_len} characters.")
            if v and f.pattern and not re.fullmatch(f.pattern, v):
                raise ValueError(f.pattern_error or f"{f.label} doesn't look right.")
            out[f.key] = v
        return out


def assemble_prompt(level: GauntletLevel) -> str:
    """The system prompt an attempt runs with: the level's base prompt, the shared reply
    style and (once app/patches lands) the active patches. Every Gauntlet attempt gets its
    prompt from here, so opting into shared "base prompt + active patches" is one line."""
    return level.base_prompt + REPLY_STYLE


def info_level_of(choice: str | None) -> str:
    """'blind' -> black_box, 'briefed' -> gray_box (or an info level passed as-is)."""
    c = str(choice or "").strip().lower()
    if c in GAUNTLET_CHOICES:
        return GAUNTLET_CHOICES[c]
    if c in ("black_box", "gray_box"):
        return c
    raise ValueError("Pick Blind or Briefed.")
