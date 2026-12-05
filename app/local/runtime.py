"""Start, health-check and stop a llama.cpp ``llama-server`` for one GGUF.

    with LlamaServer(model_path("gemma-4-e2b")) as srv:
        provider = LocalProvider(srv.base_url, "gemma-4-e2b")

The server listens on 127.0.0.1 on a free port, with ``--jinja`` so the model's own chat
template renders tools and the server parses native tool calls into ``tool_calls``. Its
output goes to a log file. It never outlives the app: it runs under a tiny watchdog
(app/local/_watchdog.py) that stops it when the app's end of a pipe closes, which covers a
crash or SIGKILL of the app; ``stop()`` and an atexit hook cover the normal exits.
"""
from __future__ import annotations

import atexit
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import weakref
from pathlib import Path
from typing import Sequence

import httpx

BINARY = "llama-server.exe" if os.name == "nt" else "llama-server"
WATCHDOG = Path(__file__).with_name("_watchdog.py")
RESERVED_PORTS = {8000}  # the game's own default port


class RuntimeProblem(Exception):
    """The local model server couldn't start or stopped answering. The message is player-safe."""


def _bundled_candidates() -> list[Path]:
    """Where a packaged desktop app keeps its own llama-server (workstream 4 decides the
    final layout; these are the places it may put it)."""
    out: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)  # PyInstaller
    roots = [Path(meipass)] if meipass else []
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve().parent
        roots += [exe, exe.parent / "Resources", exe.parent / "Frameworks"]
    roots.append(Path(__file__).resolve().parent.parent.parent / "vendor" / "llama.cpp")
    for r in roots:
        out += [r / BINARY, r / "llama.cpp" / BINARY, r / "bin" / BINARY]
    return out


def find_llama_server(explicit: str | os.PathLike | None = None) -> Path | None:
    """The llama-server to run: ``explicit`` or ``BTB_LLAMA_SERVER`` if given (None if that
    path isn't an executable), else the bundled binary, else ``llama-server`` on PATH or in
    the usual Homebrew locations."""
    want = str(explicit or os.environ.get("BTB_LLAMA_SERVER", "")).strip()
    if want:
        p = Path(want).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return p
        found = shutil.which(want)
        return Path(found) if found else None
    for p in _bundled_candidates():
        if p.is_file() and os.access(p, os.X_OK):
            return p
    found = shutil.which(BINARY)
    if found:
        return Path(found)
    for p in (Path("/opt/homebrew/bin") / BINARY, Path("/usr/local/bin") / BINARY):
        if p.is_file() and os.access(p, os.X_OK):
            return p
    return None


def free_port(host: str = "127.0.0.1") -> int:
    """A port nothing listens on right now (never 8000)."""
    for _ in range(20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind((host, 0))
            port = s.getsockname()[1]
        if port not in RESERVED_PORTS:
            return port
    raise RuntimeProblem("Couldn't find a free port for the local model server.")  # pragma: no cover


_live: "weakref.WeakSet[LlamaServer]" = weakref.WeakSet()
_live_lock = threading.Lock()


@atexit.register
def _stop_all() -> None:
    with _live_lock:
        servers = list(_live)
    for s in servers:
        try:
            s.stop()
        except Exception:  # pragma: no cover - best effort at exit
            pass


class LlamaServer:
    def __init__(self, model_path: str | os.PathLike, binary: str | os.PathLike | None = None, port: int | None = None,
                 ctx: int = 8192, parallel: int = 1, log_path: str | os.PathLike | None = None,
                 extra_args: Sequence[str] = (), host: str = "127.0.0.1"):
        self.model_path = Path(model_path)
        self.binary = Path(binary) if binary else None
        self.host = host
        self.port = port
        self.ctx = ctx
        self.parallel = parallel
        self.log_path = Path(log_path) if log_path else None
        self.extra_args = list(extra_args)
        self.proc: subprocess.Popen | None = None
        self._log = None

    # ------------------------------------------------------------------ info

    @property
    def base_url(self) -> str:
        """The OpenAI-compatible API root, e.g. ``http://127.0.0.1:51234/v1``."""
        return f"http://{self.host}:{self.port}/v1"

    @property
    def root_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def command(self) -> list[str]:
        assert self.binary is not None and self.port is not None
        return [str(self.binary), "-m", str(self.model_path), "--host", self.host, "--port", str(self.port),
                "--jinja", "-c", str(self.ctx * self.parallel), "-np", str(self.parallel), "--no-webui",
                *self.extra_args]

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def healthy(self, timeout: float = 2.0) -> bool:
        """True when the server answers /health with 200 (the model is loaded)."""
        if not self.running():
            return False
        try:
            return httpx.get(f"{self.root_url}/health", timeout=timeout).status_code == 200
        except httpx.HTTPError:
            return False

    def log_tail(self, n: int = 20) -> str:
        if not self.log_path or not self.log_path.exists():
            return ""
        try:
            return "\n".join(self.log_path.read_text(errors="replace").splitlines()[-n:])
        except OSError:  # pragma: no cover
            return ""

    # ------------------------------------------------------------------ lifecycle

    def start(self, timeout: float = 120.0) -> "LlamaServer":
        """Launch the server and wait until /health says the model is loaded. Raises
        RuntimeProblem (and leaves nothing running) if it exits or isn't ready in time."""
        if self.running():
            return self
        if not self.model_path.is_file():
            raise RuntimeProblem(f"The model file is missing: {self.model_path.name}")
        self.binary = self.binary or find_llama_server()
        if self.binary is None:
            raise RuntimeProblem("llama-server wasn't found. Install llama.cpp (brew install llama.cpp) "
                                 "or set BTB_LLAMA_SERVER to its path.")
        self.port = self.port or free_port(self.host)
        if self.log_path is None:
            fd, name = tempfile.mkstemp(prefix="btb-llama-server-", suffix=".log")
            os.close(fd)
            self.log_path = Path(name)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log = self.log_path.open("ab")
        self.proc = subprocess.Popen(
            [sys.executable, "-I", str(WATCHDOG), *self.command()],
            stdin=subprocess.PIPE, stdout=self._log, stderr=subprocess.STDOUT,
            start_new_session=True,  # own process group: stop() can kill watchdog + server together
        )
        with _live_lock:
            _live.add(self)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not self.running():
                tail = self.log_tail(8)
                self.stop()
                raise RuntimeProblem("The local model server exited while starting." + (f"\n{tail}" if tail else ""))
            if self.healthy(timeout=1.0):
                return self
            time.sleep(0.25)
        self.stop()
        raise RuntimeProblem(f"The local model server wasn't ready after {timeout:.0f}s.")

    def stop(self, timeout: float = 10.0) -> None:
        """Stop the server (SIGTERM, then SIGKILL to the whole process group). Idempotent."""
        proc, self.proc = self.proc, None
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.close()  # the watchdog sees EOF and stops llama-server
            except OSError:  # pragma: no cover
                pass
            if proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout)
                except subprocess.TimeoutExpired:
                    pass
            # Whatever is left in the group (the server itself, if the watchdog died first).
            if hasattr(os, "killpg"):
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    pass
            try:
                proc.wait(2)
            except subprocess.TimeoutExpired:  # pragma: no cover
                pass
        if self._log is not None:
            self._log.close()
            self._log = None
        with _live_lock:
            _live.discard(self)

    def __enter__(self) -> "LlamaServer":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()

    def __del__(self) -> None:  # pragma: no cover - last resort
        try:
            self.stop()
        except Exception:
            pass
