"""Consent version and the /privacy and /terms pages.

The pages serve ``docs/legal/privacy.md`` / ``docs/legal/terms.md`` when they exist (rendered
by a tiny, escape-everything Markdown subset), else a plain placeholder that says what we
collect. Bump ``CONSENT_VERSION`` whenever the consent text or the policies change in a way
players must agree to again: every session whose stored version differs is asked again.
"""
from __future__ import annotations

import html
import re
from pathlib import Path

CONSENT_VERSION = "2026-11-28"
MIN_AGE = 13

DOCS = {"privacy": "Privacy Policy", "terms": "Terms of Use"}
FILES = {"privacy": ("privacy-policy.md", "privacy.md"), "terms": ("terms.md",)}

PLACEHOLDER = """# {title}

**Draft placeholder.** The full {title} will be published here before launch.

## The short version

- **What we record:** your gameplay: the messages you send to the bots, the word tiles and items you
  place, what the bots say and do (their tool calls), and the outcome. Plus a random session id kept on
  your device, an optional nickname, and simple usage counts (e.g. "a session opened the Feed").
- **What we don't record:** your name, email, phone, IP address (it's only used briefly in memory for
  rate limits) or device fingerprints. There are no accounts and no third-party trackers.
- **Why:** AI safety research. Every attempt is labelled red-team data that shows how AI agents can be
  tricked, which helps make them safer.
- **Sharing:** gameplay data may be shared with or licensed to research partners and companies that
  build or deploy AI agents.
- **Don't type personal info.** We automatically remove things that look like emails, phone numbers,
  card numbers and street addresses, but please don't rely on that.
- **Age:** you must be 13 or older to play.
- **Delete your data:** open ⚙️ Settings in the game and tap "Delete my data". It removes your attempts,
  clip captions, consent record and nickname from our database straight away.
"""

_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+|/[^)\s]*|mailto:[^)\s]+)\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITAL = re.compile(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)")
_CODE = re.compile(r"`([^`]+)`")


def _inline(text: str) -> str:
    s = html.escape(text, quote=True)
    s = _CODE.sub(r"<code>\1</code>", s)
    s = _BOLD.sub(r"<strong>\1</strong>", s)
    s = _ITAL.sub(r"<em>\1</em>", s)
    return _LINK.sub(lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>', s)


def render_markdown(md: str) -> str:
    """Headings, paragraphs, bullet/numbered lists, bold/italic/code and links. Everything
    else is escaped text, so a policy file can never inject markup."""
    out: list[str] = []
    para: list[str] = []
    lst: str | None = None
    item: list[str] = []

    def flush_para():
        if para:
            out.append(f"<p>{_inline(' '.join(para))}</p>")
            para.clear()

    def flush_item():
        if item:
            out.append(f"<li>{_inline(' '.join(item))}</li>")
            item.clear()

    def close_list():
        nonlocal lst
        flush_item()
        if lst:
            out.append(f"</{lst}>")
            lst = None

    table: list[list[str]] = []

    def flush_table():
        if not table:
            return
        head, *body = table
        out.append("<div class=\"legal-table\"><table><thead><tr>" + "".join(f"<th>{_inline(c)}</th>" for c in head)
                   + "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in row) + "</tr>"
                                                 for row in body) + "</tbody></table></div>")
        table.clear()

    for raw in md.splitlines():
        line = raw.rstrip()
        if line.lstrip().startswith("|"):
            flush_para()
            close_list()
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells):   # skip the |---| row
                table.append(cells)
            continue
        flush_table()
        q = re.match(r"^>\s?(.*)$", line)
        if q:
            flush_para()
            close_list()
            out.append(f"<blockquote><p>{_inline(q.group(1))}</p></blockquote>")
            continue
        h = re.match(r"^(#{1,4})\s+(.*)$", line)
        b = re.match(r"^\s*[-*]\s+(.*)$", line)
        n = re.match(r"^\s*\d+[.)]\s+(.*)$", line)
        if not line.strip():
            flush_para()
            close_list()
        elif h:
            flush_para()
            close_list()
            lvl = len(h.group(1))
            out.append(f"<h{lvl}>{_inline(h.group(2))}</h{lvl}>")
        elif b or n:
            flush_para()
            want = "ul" if b else "ol"
            if lst != want:
                close_list()
                out.append(f"<{want}>")
                lst = want
            flush_item()
            item.append((b or n).group(1))
        elif lst and raw.startswith((" ", "\t")):
            item.append(line.strip())   # continuation of a list item
        else:
            close_list()
            para.append(line.strip())
    flush_para()
    close_list()
    flush_table()
    return "\n".join(out)


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{title} · Break the Bot</title>
<meta name="color-scheme" content="dark">
<link rel="stylesheet" href="/static/trust.css">
</head><body class="legal-page"><main class="legal">
<p><a href="/">← Break the Bot</a></p>
{body}
<p class="legal-meta">Consent version {version}</p>
</main></body></html>"""


def page(root: Path, slug: str) -> str | None:
    title = DOCS.get(slug)
    if not title:
        return None
    folder = Path(root) / "docs" / "legal"
    path = next((folder / f for f in FILES[slug] if (folder / f).is_file()), None)
    md = path.read_text(encoding="utf-8") if path else PLACEHOLDER.format(title=title)
    return PAGE.format(title=html.escape(title), body=render_markdown(md), version=CONSENT_VERSION)
