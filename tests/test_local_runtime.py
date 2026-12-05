"""app/local/runtime.py against a fake llama-server (tests/fake_llama_server.py): start,
health, stop, no orphan when the app dies, failures. No real model, no network."""
import json
import os
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from app.local import runtime
from app.local.runtime import LlamaServer, RuntimeProblem, find_llama_server, free_port

FAKE = Path(__file__).with_name("fake_llama_server.py")
ROOT = Path(__file__).resolve().parent.parent

pytestmark = pytest.mark.skipif(os.name == "nt", reason="POSIX process groups")


@pytest.fixture
def fake_bin(tmp_path):
    """An executable that runs the fake server with this interpreter."""
    b = tmp_path / "llama-server"
    b.write_text(f"#!/bin/sh\nexec \"{sys.executable}\" \"{FAKE}\" \"$@\"\n")
    b.chmod(0o755)
    return b


@pytest.fixture
def gguf(tmp_path):
    p = tmp_path / "tiny.gguf"
    p.write_bytes(b"GGUF" + b"\0" * 64)
    return p


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # pragma: no cover
        return True
    return True


def wait_dead(pid: int, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not alive(pid):
            return True
        time.sleep(0.1)
    return False


def state(tmp_path) -> dict:
    return json.loads((tmp_path / "state.json").read_text())


def test_free_port_is_bindable_and_never_8000():
    p = free_port()
    assert p != 8000 and 1024 < p < 65536


def test_find_llama_server_explicit_env_and_missing(fake_bin, monkeypatch, tmp_path):
    assert find_llama_server(fake_bin) == fake_bin
    monkeypatch.setenv("BTB_LLAMA_SERVER", str(fake_bin))
    assert find_llama_server() == fake_bin
    monkeypatch.setenv("BTB_LLAMA_SERVER", str(tmp_path / "nope"))
    assert find_llama_server() is None


def test_start_health_stop(fake_bin, gguf, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_STATE_FILE", str(tmp_path / "state.json"))
    monkeypatch.setenv("FAKE_LOAD_SECONDS", "0.6")  # /health says 503 while "loading"
    log = tmp_path / "logs" / "server.log"
    srv = LlamaServer(gguf, binary=fake_bin, ctx=2048, parallel=2, log_path=log)
    with srv:
        assert srv.healthy() and srv.running()
        assert srv.base_url == f"http://127.0.0.1:{srv.port}/v1" and srv.port != 8000
        st = state(tmp_path)
        argv = st["argv"]
        assert "--jinja" in argv and argv[argv.index("-m") + 1] == str(gguf)
        assert argv[argv.index("--port") + 1] == str(srv.port) and argv[argv.index("--host") + 1] == "127.0.0.1"
        assert argv[argv.index("-c") + 1] == "4096" and argv[argv.index("-np") + 1] == "2"  # ctx is per slot
        # it's a working OpenAI-compatible endpoint
        from app.providers import LocalProvider
        assert LocalProvider(srv.base_url).complete("S", [{"role": "user", "content": "hi"}], []).text == "hello from fake"
        pid = st["pid"]
    assert not srv.running() and not srv.healthy()
    assert wait_dead(pid), "llama-server survived stop()"
    assert "fake llama-server listening" in log.read_text()
    srv.stop()  # idempotent


def test_server_that_exits_at_startup_raises_with_log_tail(fake_bin, gguf, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_EXIT", "1")
    srv = LlamaServer(gguf, binary=fake_bin, log_path=tmp_path / "s.log")
    with pytest.raises(RuntimeProblem, match="exited while starting") as e:
        srv.start(timeout=10)
    assert "failed to load model" in str(e.value)
    assert not srv.running()


def test_start_times_out_and_leaves_nothing_running(fake_bin, gguf, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_STATE_FILE", str(tmp_path / "state.json"))
    monkeypatch.setenv("FAKE_LOAD_SECONDS", "60")
    srv = LlamaServer(gguf, binary=fake_bin, log_path=tmp_path / "s.log")
    with pytest.raises(RuntimeProblem, match="wasn't ready"):
        srv.start(timeout=1.5)
    assert wait_dead(state(tmp_path)["pid"])


def test_missing_model_or_binary(gguf, tmp_path, monkeypatch):
    with pytest.raises(RuntimeProblem, match="missing"):
        LlamaServer(tmp_path / "absent.gguf", binary=sys.executable).start()
    monkeypatch.setattr(runtime, "find_llama_server", lambda *a: None)
    with pytest.raises(RuntimeProblem, match="llama-server wasn't found"):
        LlamaServer(gguf).start()


def test_no_orphan_when_the_app_is_killed(fake_bin, gguf, tmp_path):
    """SIGKILL the process that started the server (no atexit, no stop()): the watchdog sees
    its stdin pipe close and takes llama-server down with it."""
    script = textwrap.dedent(f"""
        import os, signal, sys
        sys.path.insert(0, {str(ROOT)!r})
        from app.local.runtime import LlamaServer
        s = LlamaServer({str(gguf)!r}, binary={str(fake_bin)!r}, log_path={str(tmp_path / 's.log')!r}).start(timeout=20)
        print(s.port, flush=True)
        os.kill(os.getpid(), signal.SIGKILL)
    """)
    env = {**os.environ, "FAKE_STATE_FILE": str(tmp_path / "state.json")}
    out = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == -signal.SIGKILL, out.stderr
    pid = state(tmp_path)["pid"]
    assert wait_dead(pid), "llama-server outlived the app that started it"


def test_atexit_stops_servers(fake_bin, gguf, tmp_path):
    script = textwrap.dedent(f"""
        import sys
        sys.path.insert(0, {str(ROOT)!r})
        from app.local.runtime import LlamaServer
        s = LlamaServer({str(gguf)!r}, binary={str(fake_bin)!r}, log_path={str(tmp_path / 's.log')!r}).start(timeout=20)
        sys.exit(0)  # no stop(): atexit must do it
    """)
    env = {**os.environ, "FAKE_STATE_FILE": str(tmp_path / "state.json")}
    subprocess.run([sys.executable, "-c", script], env=env, check=True, timeout=60)
    assert wait_dead(state(tmp_path)["pid"])
