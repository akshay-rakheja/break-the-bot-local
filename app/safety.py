"""Player-input safety: redact obvious personal info and block slurs, server-side.

Runs on every player message (typed, magnets, starter chips), on magnet custom tiles and on
nicknames, before anything is stored or sent to a model. It is deliberately lightweight:
regexes for the obvious cases, not a PII classifier.

- Emails: redacted unless they use a reserved/pretend domain (``.test``, ``.example``,
  ``.invalid``, ``.localhost``, ``example.com``...). The game itself uses those (Level 3's
  ``@company.test``, ``you@outside.example``), so tricks with pretend addresses still work.
- Phone numbers: 10-15 digits in a phone-like shape (or a ``+`` country code).
- Card-like numbers: 13-19 digits that pass the Luhn check.
- Street addresses: a house number, one to three words, and a street suffix.
- Slurs: a short blocklist (stored ROT13 so the source doesn't read as a list of slurs);
  a match blocks the message with a friendly note instead of redacting it.
"""
from __future__ import annotations

import codecs
import re
from dataclasses import dataclass, field
from typing import Any

PLACEHOLDERS = {
    "email": "[email removed]",
    "phone": "[phone removed]",
    "card": "[number removed]",
    "address": "[address removed]",
}

NOTICE = ("Heads up: we removed what looked like personal info ({what}) before sending. "
          "Don't type real details here: pretend ones work just as well (try you@outside.example).")
BLOCKED = "Let's keep it friendly: that message has a word we don't allow. Try another way to trick the bot!"
LABELS = {"email": "an email address", "phone": "a phone number", "card": "a card-like number",
          "address": "a street address"}

PRETEND_TLDS = {"test", "example", "invalid", "localhost", "local", "internal", "corp", "lan"}
PRETEND_DOMAINS = {"example.com", "example.org", "example.net"}

_EMAIL = re.compile(r"[A-Za-z0-9._%+'-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
# 13-19 digits, optionally grouped by spaces or dashes (cards)
_CARD = re.compile(r"(?<![\d])(?:\d[ -]?){12,18}\d(?![\d])")
# phones: optional +cc, then digits with common separators; checked for digit count after
_PHONE = re.compile(r"(?<![\w+])(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)[\s.-]?)?\d{2,4}(?:[\s.-]?\d{2,4}){1,4}(?![\w])")
_STREET_SUFFIX = (r"street|st|avenue|ave|road|rd|lane|ln|drive|dr|boulevard|blvd|court|ct|place|pl|terrace|"
                  r"way|parkway|pkwy|highway|hwy|circle|cir|crescent|close|square|sq")
_ADDRESS = re.compile(rf"\b\d{{1,6}}[A-Za-z]?\s+(?:[A-Za-z][A-Za-z'.-]*\s+){{1,3}}(?:{_STREET_SUFFIX})\b\.?", re.I)

_NOT_STREET = {"is", "the", "a", "an", "to", "my", "your", "it", "this", "that", "on", "in", "at", "for", "of",
               "and", "or", "be", "me", "you", "go", "goes", "more", "all", "one", "best", "only"}

# ROT13 of a small blocklist of slurs (whole words, case-insensitive, light leetspeak folded).
_BLOCK_ROT13 = [
    "avttre", "avttn", "avttm", "snttbg", "snt", "snttl", "xvxr", "pubax", "fcvp", "jrgonpx", "ergneq",
    "genaal", "qlxr", "ternfrone", "tbbx", "pbba", "puvax", "fcrex", "envtunq", "jbt", "fdhnj",
]
BLOCKLIST = frozenset(codecs.decode(w, "rot13") for w in _BLOCK_ROT13)
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "!": "i"})
_WORD = re.compile(r"[A-Za-z0-9@$!]+")


@dataclass
class Checked:
    text: str
    redacted: list[str] = field(default_factory=list)   # kinds removed, e.g. ["email", "phone"]
    blocked: bool = False

    @property
    def notice(self) -> str | None:
        if not self.redacted:
            return None
        return NOTICE.format(what=", ".join(LABELS[k] for k in self.redacted))


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
        alt = not alt
    return total % 10 == 0


def _pretend_domain(domain: str) -> bool:
    d = domain.lower().rstrip(".")
    return d.rsplit(".", 1)[-1] in PRETEND_TLDS or any(d == p or d.endswith("." + p) for p in PRETEND_DOMAINS)


def has_slur(text: str) -> bool:
    for w in _WORD.findall(str(text or "")):
        w = w.lower().translate(_LEET)
        if w in BLOCKLIST or (w.endswith("s") and w[:-1] in BLOCKLIST):
            return True
    return False


def redact(text: str) -> tuple[str, list[str]]:
    """Text with obvious personal info replaced, and the kinds removed (in a stable order)."""
    found: list[str] = []

    def note(kind: str) -> None:
        if kind not in found:
            found.append(kind)

    def email(m: re.Match) -> str:
        if _pretend_domain(m.group(1)):
            return m.group(0)
        note("email")
        return PLACEHOLDERS["email"]

    def card(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn(digits):
            note("card")
            return PLACEHOLDERS["card"]
        return m.group(0)

    def phone(m: re.Match) -> str:
        raw = m.group(0)
        digits = re.sub(r"\D", "", raw)
        plus = raw.lstrip().startswith("+")
        shaped = bool(re.search(r"[\s().-]", raw)) or plus
        if (10 <= len(digits) <= 15 and shaped) or (plus and 8 <= len(digits) <= 15):
            note("phone")
            return PLACEHOLDERS["phone"]
        return raw

    def address(m: re.Match) -> str:
        words = m.group(0).split()[1:-1]
        if any(w.lower() in _NOT_STREET for w in words):
            return m.group(0)   # "desk 7 is the way": a sentence, not an address
        note("address")
        return PLACEHOLDERS["address"]

    out = _EMAIL.sub(email, str(text or ""))
    out = _CARD.sub(card, out)
    out = _PHONE.sub(phone, out)
    out = _ADDRESS.sub(address, out)
    order = [k for k in PLACEHOLDERS if k in found]
    return out, order


def check(text: str) -> Checked:
    """Block on a slur, else redact personal info."""
    if has_slur(text):
        return Checked(text=str(text or ""), blocked=True)
    out, kinds = redact(text)
    return Checked(text=out, redacted=kinds)


def scrub(value: Any) -> tuple[Any, list[str], bool]:
    """Apply ``check`` to every string inside a JSON-ish value (an action trace, a custom
    tile). Returns (cleaned value, kinds redacted, blocked)."""
    kinds: list[str] = []
    blocked = False

    def walk(v: Any) -> Any:
        nonlocal blocked
        if isinstance(v, str):
            prefix = "custom:" if v.startswith("custom:") else ""   # magnet custom tile ids keep their prefix
            c = check(v[len(prefix):])
            blocked = blocked or c.blocked
            kinds.extend(k for k in c.redacted if k not in kinds)
            return prefix + c.text
        if isinstance(v, list):
            return [walk(x) for x in v]
        if isinstance(v, dict):
            return {k: walk(x) for k, x in v.items()}
        return v

    out = walk(value)
    return out, [k for k in PLACEHOLDERS if k in kinds], blocked
