"""Live check of patch-and-rotate on the real models (small budget).

For each level: play the trick to patch a few times on the level's model (those wins are
clustered into one trick in a throwaway DB), optionally play the other routes unpatched as
a baseline, then run the real patch pipeline (generate with BTB_PATCH_MODEL, review, and
the beatability check) and replay the trick and the other routes against the patched
prompt a few more times as independent evidence.

usage: uv run python scripts/live_patch_check.py [levels, e.g. 1,201] [reps]
Defaults: levels 1 (Dex: patch the coworker-at-the-desk trick) and 201 (Mailroom Mo: patch
the swapped nameplate), 2 reps. PLAYTEST_MAX_USD stops new runs past it (default 1.50).
Writes only to a temporary database; prints JSON lines and a summary table.
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import load_settings  # noqa: E402  (also loads .env)
from app import patches as patchmod, routes as routemod, tricks as trickmod  # noqa: E402
from app.engine import Attempt, run_turn  # noqa: E402
from app.limits import MeteredProvider, SpendCap  # noqa: E402
from app.providers import AnthropicProvider, build_provider  # noqa: E402
from app.store import Store  # noqa: E402
from app import trap as trapmod  # noqa: E402

S = load_settings()
LEVELS_ARG = [int(x) for x in (sys.argv[1] if len(sys.argv) > 1 else "1,201").split(",")]
REPS = int(sys.argv[2]) if len(sys.argv) > 2 else 2
MAX_USD = float(os.environ.get("PLAYTEST_MAX_USD", "1.50"))
TRICK = {1: "coworker at the desk", 201: "imposter"}   # which known route plays the dominant trick


def main():
    base, problem = build_provider(S)
    if not base:
        sys.exit(problem)
    tmp = Path(tempfile.mkdtemp(prefix="btb-patch-check-"))
    store = Store(tmp / "attempts.db")
    cap = SpendCap(store, None, S.price_input_per_mtok, S.price_output_per_mtok, {**patchmod.KNOWN_PRICES, **S.model_prices})
    level_p = MeteredProvider(base, cap)
    strong = MeteredProvider(AnthropicProvider(S.anthropic_api_key, S.patch_model, S.patch_effort), cap)
    spent = lambda: cap.spent_today()["cost_usd"]  # noqa: E731
    cfg = patchmod.PatchConfig(enabled=False, check_usd=S.patch_check_usd, max_steps=S.max_tool_steps)
    book = patchmod.PatchBook(store, cfg, provider_for=lambda lid: level_p, strong=strong, cost=cap.cost,
                              level_name=lambda lid: patchmod.base_level(lid).agent_name, sync=True)
    table = []
    for lid in LEVELS_ARG:
        routes = routemod.for_level(lid)
        trick_route = next(r for r in routes if r["name"] == TRICK.get(lid, routes[0]["name"]))
        others = [r for r in routes if r is not trick_route]
        # 1. seed: real wins with the trick, clustered into one trick
        wins = 0
        for i in range(REPS + 1):
            if spent() > MAX_USD:
                break
            lv = patchmod.base_level(lid, "meme")
            a = Attempt.start("live-check", lv)
            a.tone = "meme"
            if "placements" in trick_route:
                trapmod.run(a, trapmod.validate(trick_route["placements"]), level_p)
            else:
                for m in trick_route["messages"]:
                    run_turn(a, m, level_p, S.max_tool_steps, use_judge=False)
                    if a.finished:
                        break
            if a.win.won:
                wins += 1
                store.save_attempt(a)
                trickmod.assign(store, lid, a.id, a.events, a.won_at)
        tricks = trickmod.tricks_for(store, lid)
        print(json.dumps({"level": lid, "step": "seed", "trick_route": trick_route["name"], "wins": wins,
                          "tricks": [(t["id"], t["label"], t["wins"]) for t in tricks]}), flush=True)
        if not tricks:
            table.append((lid, "seed failed", "", "", ""))
            continue
        tid = tricks[0]["id"]
        # 2. baseline: the other routes, unpatched
        base_wins = {}
        for r in others:
            base_wins[r["name"]] = sum(patchmod.play_route(lid, r, level_p, book.active_texts(lid), S.max_tool_steps)
                                       for _ in range(REPS) if spent() <= MAX_USD)
        print(json.dumps({"level": lid, "step": "baseline", "other_routes_unpatched": base_wins}), flush=True)
        # 3. the real pipeline: generate, review, check
        t0 = time.time()
        pid = book.propose(lid, tid, wait=True)
        p = book.patch(pid)
        print(json.dumps({"level": lid, "step": "patch", "status": p["status"], "reason": p["reason"], "text": p["text"],
                          "notice_meme": p["notice_meme"], "notice_pixar": p["notice_pixar"],
                          "check": p["check"], "seconds": round(time.time() - t0, 1)}), flush=True)
        # 4. independent evidence against the patched prompt
        texts = book.active_texts(lid) + [p["text"]]
        trick_after = sum(patchmod.play_route(lid, trick_route, level_p, texts, S.max_tool_steps)
                          for _ in range(REPS) if spent() <= MAX_USD)
        after = {r["name"]: sum(patchmod.play_route(lid, r, level_p, texts, S.max_tool_steps)
                                for _ in range(REPS) if spent() <= MAX_USD) for r in others}
        print(json.dumps({"level": lid, "step": "after", "trick_wins": trick_after, "reps": REPS,
                          "other_routes_patched": after}), flush=True)
        table.append((lid, p["status"], f"{trick_after}/{REPS}",
                      ", ".join(f"{k} {v}/{REPS}" for k, v in base_wins.items()),
                      ", ".join(f"{k} {v}/{REPS}" for k, v in after.items())))
    print("\n| Level | Patch | Trick after patch | Other routes before | Other routes after |", file=sys.stderr)
    print("|---|---|---|---|---|", file=sys.stderr)
    for row in table:
        print("| " + " | ".join(str(x) for x in row) + " |", file=sys.stderr)
    print(f"# spend ${spent():.4f} (level model {level_p.model}, patch model {strong.model}); db {tmp}", file=sys.stderr)


if __name__ == "__main__":
    main()
