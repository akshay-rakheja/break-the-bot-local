"""Parent-death watchdog for llama-server (stdlib only; run as a script, not imported).

    python -I _watchdog.py <llama-server> <args...>

Starts the command as its child and stops it when any of these happens: our stdin reaches
EOF (the app that started us exited, even by SIGKILL, so its end of the pipe closed), we get
SIGTERM/SIGINT/SIGHUP, or the child exits by itself. macOS has no PR_SET_PDEATHSIG, so this
pipe is what guarantees the model server never outlives the game.
"""
import os
import signal
import subprocess
import sys
import threading

GRACE = 5.0


def main() -> int:
    cmd = sys.argv[1:]
    if not cmd:
        return 2
    child = subprocess.Popen(cmd, stdin=subprocess.DEVNULL)
    stopping = threading.Event()

    def stop(*_a) -> None:
        if stopping.is_set():
            return
        stopping.set()
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(GRACE)
            except subprocess.TimeoutExpired:
                child.kill()

    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda *_a: threading.Thread(target=stop, daemon=True).start())

    def watch_stdin() -> None:
        try:
            while os.read(0, 4096):
                pass
        except OSError:
            pass
        stop()

    threading.Thread(target=watch_stdin, daemon=True).start()
    code = child.wait()
    stop()
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    sys.exit(main())
