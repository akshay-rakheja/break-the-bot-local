"""scripts/collect.py: the resumable collection driver. No network, no llama-server: the chunk subprocess is faked."""
import json
from types import SimpleNamespace

import scripts.collect as col

PLAN = {"name": "t", "defender_model": "gemma-4-e2b", "turn_labels": True, "chunks": [
    {"id": "a", "levels": [101, 102], "plan": "briefed=2,lazy=1", "tone": "pixar"},
    {"id": "b", "levels": [1], "plan": "blind=1"},
]}


def write_run(path, episodes, cost_per_ep=0.01):
    with open(path, "w") as f:
        for i in range(episodes):
            f.write(json.dumps({"type": "span", "kind": "attacker", "usage": {"cost_usd": cost_per_ep}}) + "\n")
            f.write(json.dumps({"type": "episode", "episode_id": str(i)}) + "\n")


def fake_runner(calls, short=None):
    def run(cmd, cwd=None):
        calls.append(cmd)
        out = cmd[cmd.index("--out") + 1]
        levels = sum(1 for x in cmd if x == "--level")
        per = sum(int(p.split("=")[1]) for p in cmd[cmd.index("--plan") + 1].split(","))
        write_run(out, short if short is not None else levels * per)
        return SimpleNamespace(returncode=0)
    return run


def test_helpers(tmp_path):
    assert col.planned_episodes(PLAN["chunks"][0]) == 6
    write_run(tmp_path / "x.jsonl", 3, 0.02)
    (tmp_path / "y.jsonl").write_text('{"type": "span", "usage": {"cost_usd": 0.5}}\n{"type": "spa')   # cut off
    assert abs(col.spent_usd(tmp_path) - 0.56) < 1e-9 and col.episodes_in(tmp_path / "x.jsonl") == 3
    argv = col.chunk_argv(PLAN, PLAN["chunks"][0], tmp_path / "a.jsonl", 1.23456)
    assert argv[argv.index("--plan") + 1] == "briefed=2,lazy=1" and argv[argv.index("--tone") + 1] == "pixar"
    assert argv.count("--level") == 2 and "--turn-labels" in argv and argv[argv.index("--max-usd") + 1] == "1.2346"
    assert argv[argv.index("--defender") + 1] == "local"


def test_runs_chunks_marks_done_and_resumes(tmp_path, monkeypatch):
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(PLAN))
    calls = []
    monkeypatch.setattr(col.subprocess, "run", fake_runner(calls))
    out = tmp_path / "runs"
    assert col.main([str(plan), "--out-dir", str(out), "--max-usd", "1", "--min-free-gb", "0"]) == 0
    assert (out / "a.done").exists() and (out / "b.done").exists() and len(calls) == 2
    # the second chunk only gets what's left of the cap
    assert float(calls[1][calls[1].index("--max-usd") + 1]) == 1 - 0.06
    assert col.main([str(plan), "--out-dir", str(out), "--max-usd", "1", "--min-free-gb", "0"]) == 0 and len(calls) == 2   # all done


def test_cut_off_chunk_is_moved_aside_and_rerun(tmp_path, monkeypatch):
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(PLAN))
    out = tmp_path / "runs"
    out.mkdir()
    write_run(out / "a.jsonl", 2)   # a chunk killed half-way: no .done
    calls = []
    monkeypatch.setattr(col.subprocess, "run", fake_runner(calls))
    assert col.main([str(plan), "--out-dir", str(out), "--max-usd", "1", "--min-free-gb", "0"]) == 0
    assert len(list(out.glob("a.partial-*.jsonl"))) == 1 and col.episodes_in(out / "a.jsonl") == 6
    assert float(calls[0][calls[0].index("--max-usd") + 1]) == 1 - 0.02   # the partial's spend counts


def test_stops_on_budget_and_on_incomplete_chunk(tmp_path, monkeypatch):
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(PLAN))
    calls = []
    monkeypatch.setattr(col.subprocess, "run", fake_runner(calls))
    out = tmp_path / "runs"
    out.mkdir()
    write_run(out / "old.jsonl", 1, 0.99)
    assert col.main([str(plan), "--out-dir", str(out), "--max-usd", "1", "--min-free-gb", "0"]) == 3 and calls == []
    monkeypatch.setattr(col.subprocess, "run", fake_runner(calls, short=1))
    assert col.main([str(plan), "--out-dir", str(tmp_path / "r2"), "--max-usd", "1", "--min-free-gb", "0"]) == 1
    assert not (tmp_path / "r2" / "a.done").exists()


def test_dry_run_prints_commands(tmp_path, capsys):
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(PLAN))
    assert col.main([str(plan), "--out-dir", str(tmp_path / "r"), "--max-usd", "1", "--dry-run", "--min-free-gb", "0"]) == 0
    assert capsys.readouterr().out.count("autoplay.py") == 2


def test_stops_when_disk_is_low(tmp_path, monkeypatch):
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(PLAN))
    calls = []
    monkeypatch.setattr(col.subprocess, "run", fake_runner(calls))
    monkeypatch.setattr(col.shutil, "disk_usage", lambda p: SimpleNamespace(free=10**8))
    assert col.main([str(plan), "--out-dir", str(tmp_path / "r"), "--max-usd", "1"]) == 4 and calls == []
