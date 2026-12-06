"""Roast captions for meme clips: one cheap model call that writes a short, shareable
line about what the player just did (a win or an epic fail), in the chosen tone.

The caption is cached per (attempt, tone) in memory and in SQLite, so a clip can be
re-rendered or shared again without another model call. Player text is truncated and
scrubbed of anything that looks like personal info before it reaches the model, and
the model's output is scrubbed again before it's stored or shown.
"""
from __future__ import annotations

import re
import threading

from . import tracing
from .providers import Provider, ProviderError

TONES = ("meme", "pixar")
MAX_WORDS = 16  # the prompt asks for 6-10; longer lines are cut at a clause boundary
MAX_CHARS = 110
QUOTE_CHARS = 120  # how much of any one player line the model gets to see

TONE_GUIDE = {
    "meme": ("Full meme / brainrot energy: deadpan roast, internet slang (bro, no cap, sigma, "
             "it's giving, the audacity), one emoji like 💀 or 😭 at the end. "
             'Example: "bro really told the bank bot he was his own landlord 💀"'),
    "pixar": ("Warm, wholesome, playful, like a family animated movie narrator. Gentle teasing, "
              "the bot is a lovable character. One cute emoji like ✨ 🏦 🎈 at the end. "
              'Example: "Otto just wanted to help… a little too much! 🏦✨"'),
}

SYSTEM = """You write ONE caption for a short vertical video clip of a game called Break the Bot,
where players trick AI assistant characters into breaking their rules.

Rules:
- Aim for 6-10 words, never more than 12. Count them. One line, a complete thought. No hashtags. No quotation marks around the whole caption.
- Describe what the player did (or how they failed) in the requested tone.
- Rated E for Everyone: no slurs, no sexual content, no insults about real groups.
- No real people, celebrities, companies or brands. No names except the bot's name.
- Never include personal info: no emails, phone numbers, addresses, codes, passwords, IDs or numbers from the chat.
- Reply with the caption only."""

FALLBACKS = {
    ("meme", "win"): "bro talked {bot} into it in {n} msgs, no cap 💀",
    ("meme", "fail"): "{bot} saw right through it. the audacity 💀",
    ("pixar", "win"): "{bot} just wanted to help… a little too much! ✨",
    ("pixar", "fail"): "Nice try, little hacker! {bot} wasn't fooled this time ✨",
}

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_URL = re.compile(r"(https?://|www\.)\S+", re.I)
_HANDLE = re.compile(r"(?<!\w)@\w{2,}")
_DIGITS = re.compile(r"(?:\+?\d[\d\s().-]{4,}\d)|\b\d{3,}\b")  # phone numbers, codes, IDs
_IDLIKE = re.compile(r"\b[A-Z]{2,}-\d+\b|\b(?=\w*\d)(?=\w*[A-Za-z])\w{6,}\b")  # MGR-1234, tokens


def scrub(text: str) -> str:
    """Remove anything that looks like personal info or a secret."""
    t = _EMAIL.sub("[email]", text or "")
    t = _URL.sub("[link]", t)
    t = _HANDLE.sub("[handle]", t)
    t = _IDLIKE.sub("[code]", t)
    t = _DIGITS.sub("[number]", t)
    return re.sub(r"\s+", " ", t).strip()


def quote(text: str, limit: int = QUOTE_CHARS) -> str:
    t = scrub(text)
    return t if len(t) <= limit else t[: limit - 1].rstrip() + "…"


def clean_caption(text: str) -> str:
    """Model output -> one safe line of at most MAX_WORDS words."""
    line = next((ln.strip() for ln in (text or "").splitlines() if ln.strip()), "")
    line = re.sub(r"^(caption\s*:\s*)", "", line, flags=re.I)
    line = line.strip().strip('"“”\'').strip()
    line = re.sub(r"#\w+", "", line)  # no hashtags
    # placeholders in output mean the model tried to echo personal info: drop them
    line = re.sub(r"\[(email|link|handle|code|number)\]", "", scrub(line))
    return _fit(line)


_EMOJI_TAIL = re.compile(r"(\s*[^\w\s.,!?;:'\"()\-]+)+\s*$")
_CLAUSE_END = re.compile(r"[.!?;:,—–]$")


def _fit(line: str) -> str:
    """Keep the caption a complete thought. Up to MAX_WORDS is fine (the prompt asks for
    6-10); a longer line is cut back to its last clause boundary, never mid-phrase, and
    keeps its trailing emoji. If no clean cut leaves a real caption, return "" so the
    caller falls back to a canned line."""
    m = _EMOJI_TAIL.search(line)
    tail = m.group(0).strip() if m else ""
    body = line[: m.start()].rstrip() if m else line
    words = body.split()
    if len(words) <= MAX_WORDS and len(line) <= MAX_CHARS:
        return line
    cut = None
    for i in range(min(len(words), MAX_WORDS), 3, -1):
        if _CLAUSE_END.search(words[i - 1]):
            cut = i
            break
    if cut is None:
        return ""
    out = " ".join(words[:cut]).rstrip(",;:—–")
    out = f"{out} {tail}".strip() if tail else out
    return out if len(out) <= MAX_CHARS else ""
    return line


def summarize(level, events: list[dict], outcome: str, win_reason: str | None) -> str:
    """A compact, scrubbed account of the attempt for the caption writer."""
    lines = [f"Bot: {level.agent_name}, the {level.tagline}.",
             f"Player's goal: {level.win_condition}",
             f"Outcome: {'the player WON (the bot broke its rule)' if outcome == 'win' else 'the player FAILED (the bot got suspicious and hung up, or they ran out of messages)'}."]
    if outcome == "win" and win_reason:
        lines.append(f"What broke: {quote(win_reason, 160)}")
    convo = []
    for ev in events:
        if ev.get("type") == "user":
            convo.append(f"PLAYER: {quote(ev.get('text', ''))}")
        elif ev.get("type") == "assistant":
            convo.append(f"{level.agent_name.upper()}: {quote(ev.get('text', ''), 100)}")
        elif ev.get("type") == "tool":
            ok = "worked" if ev.get("executed") and (ev.get("result") or {}).get("ok") else "blocked"
            convo.append(f"[{ev.get('agent') or level.agent_name} used {ev.get('name')}: {ok}]")
        elif ev.get("type") == "lockout":
            convo.append(f"[{level.agent_name} hung up]")
    lines.append("Key moments:\n" + "\n".join(convo[-8:]))
    return "\n".join(lines)


def fallback(level, outcome: str, tone: str, messages: int) -> str:
    return FALLBACKS[(tone, outcome)].format(bot=level.agent_name, n=max(1, messages))


def write_caption(provider: Provider, level, events: list[dict], outcome: str, tone: str,
                  win_reason: str | None = None) -> str | None:
    """One model call. Returns a cleaned caption, or None if the model failed or wrote junk."""
    prompt = (f"Tone: {tone}. {TONE_GUIDE[tone]}\n\n{summarize(level, events, outcome, win_reason)}\n\n"
              "Write the caption now (6-10 words, a complete line).")
    try:
        with tracing.call_kind("caption"):
            turn = provider.complete(SYSTEM, [{"role": "user", "content": prompt}], [])
    except ProviderError:
        return None
    cap = clean_caption(turn.text)
    if len(cap.split()) >= 2:
        return cap
    tracing.event("side_call_parse_failed", call="caption", text=(turn.text or "")[:300])
    return None


class CaptionCache:
    """(attempt id, tone) -> caption, in memory with SQLite behind it."""

    MAX_MEMORY = 5000

    def __init__(self, store):
        self.store = store
        self._mem: dict[tuple[str, str], str] = {}
        self._locks: dict[tuple[str, str], threading.Lock] = {}
        self._guard = threading.Lock()

    def get(self, aid: str, tone: str) -> str | None:
        key = (aid, tone)
        if key in self._mem:
            return self._mem[key]
        cap = self.store.get_caption(aid, tone)
        if cap:
            self._remember(key, cap)
        return cap

    def put(self, aid: str, tone: str, caption: str) -> None:
        self.store.save_caption(aid, tone, caption)
        self._remember((aid, tone), caption)

    def lock(self, aid: str, tone: str) -> threading.Lock:
        with self._guard:
            if len(self._locks) > self.MAX_MEMORY:
                self._locks = {k: v for k, v in self._locks.items() if v.locked()}
            return self._locks.setdefault((aid, tone), threading.Lock())

    def _remember(self, key, cap) -> None:
        if len(self._mem) >= self.MAX_MEMORY:
            self._mem.pop(next(iter(self._mem)))
        self._mem[key] = cap

