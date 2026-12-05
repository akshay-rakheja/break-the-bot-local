"""A stand-in for llama.cpp's llama-server in the runtime tests (stdlib only).

Takes the same --host/--port flags, answers /health (503 for FAKE_LOAD_SECONDS, then 200)
and /v1/chat/completions with a fixed reply. Writes its pid and argv to FAKE_STATE_FILE.
FAKE_EXIT=1 makes it fail at startup like a server that can't load its model."""
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer


def arg(name: str, default: str) -> str:
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def main() -> None:
    state = os.environ.get("FAKE_STATE_FILE")
    if state:
        with open(state, "w") as f:
            json.dump({"pid": os.getpid(), "argv": sys.argv[1:]}, f)
    if os.environ.get("FAKE_EXIT") == "1":
        print("error: failed to load model", flush=True)
        sys.exit(1)
    ready_at = time.monotonic() + float(os.environ.get("FAKE_LOAD_SECONDS", "0"))

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet
            pass

        def _send(self, code: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/health":
                if time.monotonic() < ready_at:
                    self._send(503, {"error": {"message": "Loading model"}})
                else:
                    self._send(200, {"status": "ok"})
            else:
                self._send(404, {})

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            self.rfile.read(n)
            self._send(200, {"choices": [{"finish_reason": "stop",
                                          "message": {"role": "assistant", "content": "hello from fake"}}],
                             "usage": {"prompt_tokens": 5, "completion_tokens": 3}})

    print("fake llama-server listening", flush=True)
    HTTPServer((arg("--host", "127.0.0.1"), int(arg("--port", "8080"))), H).serve_forever()


if __name__ == "__main__":
    main()
