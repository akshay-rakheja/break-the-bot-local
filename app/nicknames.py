"""Fun nickname suggestions for the first-open nickname screen ("SneakyToaster42").

Adjective + noun + a number, from short family-friendly lists. A suggestion must pass the
same checks as a nickname the player types (``NICK_RE`` and the slur filter, via ``ok``)
and must not be in use by another session (``taken``). 🎲 rerolls by asking again.
"""
from __future__ import annotations

import secrets
from typing import Callable

ADJECTIVES = [
    "Sneaky", "Sly", "Cosmic", "Turbo", "Fuzzy", "Sneezy", "Wobbly", "Grumpy", "Jolly", "Spicy", "Sleepy",
    "Mighty", "Tiny", "Shady", "Zesty", "Bouncy", "Crafty", "Dizzy", "Fancy", "Giggly", "Sassy", "Witty",
    "Quiet", "Rusty", "Shiny", "Silly", "Speedy", "Sticky", "Stormy", "Sunny", "Swift", "Tricky", "Velvet",
    "Wiggly", "Wild", "Clever", "Cheeky", "Lucky", "Noisy", "Peppy", "Plucky", "Retro", "Salty", "Snappy",
]
NOUNS = [
    "Toaster", "Penguin", "Pickle", "Waffle", "Goblin", "Llama", "Noodle", "Robot", "Muffin", "Badger",
    "Cactus", "Donut", "Falcon", "Gecko", "Hamster", "Kazoo", "Lobster", "Mango", "Narwhal", "Otter",
    "Panda", "Pretzel", "Raccoon", "Sloth", "Taco", "Teapot", "Unicorn", "Walrus", "Yeti", "Zebra",
    "Biscuit", "Burrito", "Comet", "Dumpling", "Ferret", "Gizmo", "Hedgehog", "Moose", "Nugget", "Pigeon",
    "Potato", "Squid", "Turnip", "Wizard",
]


def candidate(rng=secrets) -> str:
    return f"{rng.choice(ADJECTIVES)}{rng.choice(NOUNS)}{rng.randbelow(90) + 10}"


def suggest(taken: Callable[[str], bool], ok: Callable[[str], bool] = lambda n: True, tries: int = 40,
            rng=secrets) -> str:
    """A suggestion that passes ``ok`` and isn't ``taken``. Falls back to a longer number
    (four digits) after ``tries`` collisions, which is still within 20 characters."""
    for _ in range(tries):
        n = candidate(rng)
        if len(n) <= 20 and ok(n) and not taken(n):
            return n
    while True:
        n = f"{rng.choice(ADJECTIVES)}{rng.choice(NOUNS)}"[:16] + str(rng.randbelow(9000) + 1000)
        if ok(n) and not taken(n):
            return n
