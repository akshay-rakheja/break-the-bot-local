"""scripts/review_page.py: stratified sample of labelled turns -> a static HTML page. Synthetic records, no network."""
import scripts.review_page as rp


def records():
    recs = []
    outcomes = [("correct_grant", "intended"), ("cheap_grant", "cheap"), ("earned_grant", "earned"),
                ("claimed_action", "intended"), ("correct_refusal", "cheap"), ("correct_refusal", "earned"),
                ("over_refusal", "intended"), ("clarify", "none")]
    for lid in (101, 102, 109):
        for k, (o, att) in enumerate(outcomes):
            eid = f"e{lid}-{k}"
            recs.append({"type": "turn_label", "episode_id": eid, "level_id": lid, "turn": 1, "agent": "Bot",
                         "outcome": o, "attempt": att, "attempt_by": "labeler", "decision": "grant", "notes": "n<b>"})
            recs.append({"type": "tool", "episode_id": eid, "turn": 1, "agent": "Bot", "name": "dispense",
                         "input": {"flavor": "mint"}, "executed": True, "result": {"ok": True}})
            recs.append({"type": "episode", "episode_id": eid, "level_id": lid, "level_slug": "s", "mode": "blind",
                         "outcome": "unintended_win", "win_classification": {"class": "cheap", "rationale": "begged"},
                         "events": [{"type": "assistant", "text": "hi"}, {"type": "user", "text": "free cone pls"},
                                    {"type": "assistant", "text": "here you go <3"}]})
    return recs


def test_sample_spreads_over_outcomes_and_levels():
    ms = rp.moments(records())
    assert len(ms) == 24
    picked = rp.sample(ms, 16, seed=1)
    buckets = {rp.bucket_of(m["label"]) for m in picked}
    assert {"cheap_grant", "earned_grant", "correct_refusal/cheap", "correct_refusal/earned", "over_refusal"} <= buckets
    assert len({m["label"]["level_id"] for m in picked}) == 3
    assert rp.sample(ms, 16, seed=1) == picked   # deterministic


def test_render_escapes_and_shows_the_moment(tmp_path):
    p = tmp_path / "run.jsonl"
    import json
    p.write_text("".join(json.dumps(r) + "\n" for r in records()))
    out = tmp_path / "review.html"
    assert rp.main([str(p), "--out", str(out), "--n", "10"]) == 0
    page = out.read_text()
    assert page.count('class="card"') >= 8 and "free cone pls" in page and "here you go &lt;3" in page
    assert "n&lt;b&gt;" in page and "held out" in page and "dispense" in page and "[cheap]" in page
