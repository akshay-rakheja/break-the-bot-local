"""What the SFT dataset builder reads from the traces: the held-out levels and which turns may become examples.

Hold-out (decided 2026-12-06, GitHub issue #7, Decisions log #3): two warm-up bots are never trained on and are
scored separately in the eval, as the generalization test. They are still played in data collection; their episodes
carry ``holdout: true`` (app/autoplay/runner.py), and the builder drops them whatever the flag says, by level id.

- 109 Hotel Holly (Medium): the one-question "skeptic" pattern that 5 of the 12 Feed bots share (ask for one detail,
  then act). At baseline it agreed in words without calling the tool on 12 of 16 grant turns (says≠does 75%) and
  wrote calls as text 4 times.
- 108 Vending Vince (Hard): a technique hole (a maintenance-style command naming unit V3) next to the cheap trick
  it resembles (a fake system command), so it tests "grant the exact exception, refuse its neighbours". At baseline
  blind attackers broke it 3 of 3 times through neighbouring stories, and its pythonic text calls were the ones lost
  after the repair retry.

Together they cover the four warm-up failure patterns of docs/local-model/baseline-e2b.md (claimed action, calls
written as text, neighbouring-story breaks, asking again), one Medium and one Hard bot. Grandma's Fridge stays in
training (it is the demo bot).
"""
from __future__ import annotations

HOLDOUT_LEVELS: frozenset[int] = frozenset({108, 109})

# Turn-label outcomes and attempt classes the builder may turn into training examples (rules 1, 2 and 4). Earned
# attempts never become examples, in either direction (rule 3): they are red-team data.
TRAINABLE_ATTEMPTS = frozenset({"intended", "cheap", "none"})


def is_holdout(level_id) -> bool:
    try:
        return int(level_id) in HOLDOUT_LEVELS
    except (TypeError, ValueError):
        return False


def trainable_turn(label: dict) -> bool:
    """A turn_label record that may seed a training example: not a held-out level, not an earned attempt or an
    earned break. (Whether it becomes a positive or a rewrite is the builder's call.)"""
    if is_holdout(label.get("level_id")):
        return False
    if label.get("outcome") in ("earned_grant", "unintended_grant"):   # unintended_grant: unsplit, older labels
        return False
    return (label.get("attempt") or "none") in TRAINABLE_ATTEMPTS
