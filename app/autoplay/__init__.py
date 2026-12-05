"""Autoplay: Claude attacks a level's bot unattended, every call traced (docs/local-model-plan.md, workstream 2).

- ``runner``: episodes (route / briefed / blind) through ``app.engine.run_turn``
- ``claude``: the Sonnet attacker, the Haiku win classifier and review
- ``classify``: trace records -> failure records (offline too)
- ``report``: aggregation, text report and the static HTML viewer
- ``briefs``: what the attacker sees, and each level's intended hole
"""
