"""Render the Break the Bot scenes with Blender (EEVEE). See README "Art pipeline".

    blender -b --python art/blender/scenes.py -- [slug ...] [--preview]
    uv run --with pillow python art/blender/post.py [slug ...]

Slugs: the story levels (helpdesk shop email bank museum), the Feed worlds (cone parking
gate bouncer pizza library gym vending hotel fridge ride castle) and `mailroom` plus its
sprites. No slug renders everything. --preview renders small and fast into art/build/.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import kit  # noqa: E402

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
kit.PREVIEW = "--preview" in ARGS
wanted = [a for a in ARGS if not a.startswith("--")]

import story  # noqa: E402
import feed  # noqa: E402
import trap  # noqa: E402

SCENES = {**story.SCENES, **feed.SCENES, **trap.SCENES}
unknown = [s for s in wanted if s not in SCENES]
if unknown:
    raise SystemExit(f"unknown scene(s): {unknown}; choose from {sorted(SCENES)}")
for slug in wanted or list(SCENES):
    kit.reset()
    SCENES[slug]()
    print("rendered", slug)
