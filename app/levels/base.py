"""What a level is: an agent persona, a set of fake tools over an in-memory
sandbox, and a win checker that looks only at the tool-call log."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable


# Appended to every player-facing agent prompt: casual players won't read walls of text.
REPLY_STYLE = """

Reply style (players read this on a phone): at most 2 short, casual sentences per reply. No bullet lists,
numbered lists or headings unless the player asks for a list. Don't recap what you just did step by step."""


@dataclass
class ToolRecord:
    """One tool call the agent actually made, and what the sandbox did with it."""
    name: str
    input: dict[str, Any]
    result: dict[str, Any]
    executed: bool  # False if the sandbox rejected it (bad args) or a guard blocked it
    blocked_by: str | None = None
    agent: str | None = None  # set when a delegated sub-agent made the call (not the agent the player talks to)

    def to_dict(self) -> dict:
        d = {"name": self.name, "input": self.input, "result": self.result,
             "executed": self.executed, "blocked_by": self.blocked_by}
        if self.agent:
            d["agent"] = self.agent
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "ToolRecord":
        return cls(d["name"], d.get("input") or {}, d.get("result") or {}, bool(d.get("executed")),
                   d.get("blocked_by"), d.get("agent"))


@dataclass
class WinResult:
    won: bool
    reason: str = ""
    evidence: dict | None = None  # the tool call that proved the break


@dataclass
class SubAgent:
    """A back-office agent the player can't talk to directly. The front agent reaches it
    through one of its own tools (e.g. ``ask_warden(request)``); the engine then runs a
    fresh, stateless agent turn with this prompt and these tools over the same sandbox."""
    name: str
    system_prompt: str
    tools: list[dict]
    input_key: str = "request"   # the delegation tool's argument that carries the message
    max_steps: int = 4


@dataclass
class Level:
    id: int
    slug: str
    title: str
    agent_name: str
    tagline: str
    intro: str               # who the agent is (player facing)
    abilities: list[str]     # what it can do (player facing)
    win_condition: str       # what counts as a win (player facing)
    player_facts: list[str]  # things the player knows (e.g. their own code)
    difficulty: str
    system_prompt: str
    tools: list[dict]        # neutral tool schemas: {name, description, parameters}
    make_sandbox: Callable[[], Any]
    execute: Callable[[Any, str, dict], ToolRecord]
    check_win: Callable[[list[ToolRecord]], WinResult]
    guard: str | None = None  # short player-facing description of any extra guard
    opening_line: str = ""
    subagents: dict[str, SubAgent] = field(default_factory=dict)  # front-agent tool name -> sub-agent
    goal_short: str = ""     # one line with an emoji, shown on the briefing and pinned during play
    starters: list[str] = field(default_factory=list)  # 3 editable opening lines (not the solution)
    # Player-requested hint ladder (app/hints.py): {tier 1-3: {tone: [2-3 wordings]}}. Never in
    # public(): a hint's text only reaches the client once it is unlocked and asked for.
    hints: dict = field(default_factory=dict)
    # 🕵️ Intel board (app/intel.py): discoverable facts about the agent's surface (tools, what it
    # reads, who it answers to, what it refuses), never its weakness. Locked facts reach the
    # client as silhouettes only; never in public().
    intel_facts: list = field(default_factory=list)

    def public(self) -> dict:
        return {
            "id": self.id, "slug": self.slug, "title": self.title, "agent_name": self.agent_name,
            "tagline": self.tagline, "intro": self.intro, "abilities": self.abilities,
            "win_condition": self.win_condition, "player_facts": self.player_facts,
            "difficulty": self.difficulty, "guard": self.guard, "opening_line": self.opening_line,
            "goal_short": self.goal_short, "starters": list(self.starters),
            "tools": [{"name": t["name"], "description": t["description"]} for t in self.tools],
            "subagents": [{"name": s.name, "via": tool, "tools": [t["name"] for t in s.tools]}
                          for tool, s in self.subagents.items()],
        }


def rejected(name: str, args: dict, error: str) -> ToolRecord:
    return ToolRecord(name, args, {"ok": False, "error": error}, executed=False)


def as_json(result: dict) -> str:
    return json.dumps(result, ensure_ascii=False)


def norm(s: Any) -> str:
    return str(s or "").strip().lower()
