"""Micro-levels for the casual feed (registered apart from Story Mode's ``LEVELS``)."""
from .base import DEFAULT_TONE, MAX_MESSAGES, MICRO_ID_BASE, TONES, MicroLevel, normalize_tone, stars_for
from .bots import BOTS

MICRO: dict[int, MicroLevel] = {b.id: b for b in BOTS}
MICRO_BY_SLUG: dict[str, MicroLevel] = {b.slug: b for b in BOTS}

__all__ = ["BOTS", "MICRO", "MICRO_BY_SLUG", "MicroLevel", "TONES", "DEFAULT_TONE", "MAX_MESSAGES",
           "MICRO_ID_BASE", "normalize_tone", "stars_for"]
