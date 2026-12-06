"""Model manager: which GGUFs the game knows, where they live, and a resumable,
checksum-verified download.

A model is a ``ModelSpec`` in ``MANIFEST`` (keyed by a short id like ``gemma-4-e2b``). The
file lives in ``models_dir()`` under its own file name. ``download`` fetches it from Hugging
Face into ``<file>.part`` (resuming with an HTTP Range request when a partial file is
there), hashes it while it streams, and renames it into place only when the size and
sha256 match. A verified file gets a ``<file>.sha256`` sidecar so ``is_present`` doesn't
have to hash gigabytes again.

Today the manifest points at Google's official QAT Q4_0 GGUFs; the training loop
(workstream 3) will publish our own checkpoints to our HF repo and bump ``version``.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import httpx

APP_NAME = "BreakTheBot"
HF_BASE = "https://huggingface.co"
CHUNK = 1 << 20  # 1 MiB


class ModelError(Exception):
    """A model can't be found, downloaded or verified. The message is player-safe."""


@dataclass(frozen=True)
class ModelSpec:
    id: str
    repo: str          # Hugging Face repo, e.g. "google/gemma-4-E2B-it-qat-q4_0-gguf"
    revision: str      # a commit sha (pinned), or a branch name
    filename: str
    size: int          # bytes
    sha256: str
    version: str       # our version label; bumped when a new checkpoint ships

    @property
    def url(self) -> str:
        return f"{HF_BASE}/{self.repo}/resolve/{self.revision}/{self.filename}"


MANIFEST: dict[str, ModelSpec] = {
    "gemma-4-e2b": ModelSpec(
        id="gemma-4-e2b", repo="google/gemma-4-E2B-it-qat-q4_0-gguf",
        revision="675cff42a74c774d6cb76f76d8eacb49b48c9b93", filename="gemma-4-E2B_q4_0-it.gguf",
        size=3349516256, sha256="fa401b55b07ee70a54c6dae3903c783a6e65064312529ea57175cb5f8dec6634",
        version="google-qat-q4_0"),
    "gemma-4-e4b": ModelSpec(
        id="gemma-4-e4b", repo="google/gemma-4-E4B-it-qat-q4_0-gguf",
        revision="4b4a2c1d584be7264f87aac328a1bc739ce81b6c", filename="gemma-4-E4B_q4_0-it.gguf",
        size=5154941280, sha256="676c35070db6dbe52f93e9c864ee0fba4eddea94b9c875d9cb10daff453fbaee",
        version="google-qat-q4_0"),
}
DEFAULT_MODEL = "gemma-4-e2b"
ALIASES = {"e2b": "gemma-4-e2b", "e4b": "gemma-4-e4b"}


def models_dir() -> Path:
    """``BTB_MODELS_DIR``, else the per-user app data dir (macOS: ~/Library/Application Support)."""
    env = os.environ.get("BTB_MODELS_DIR", "").strip()
    if env:
        return Path(env).expanduser()
    home = Path.home()
    if sys.platform == "darwin":
        base = home / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share")
    return base / APP_NAME / "models"


def spec(model: str) -> ModelSpec | None:
    """The manifest entry for an id (or a short alias like ``e2b``); None for a path or unknown id."""
    return MANIFEST.get(ALIASES.get(model.strip().lower(), model.strip().lower()))


def is_path(model: str) -> bool:
    return model.strip().lower().endswith(".gguf") or os.sep in model or "/" in model


def model_path(model: str) -> Path:
    """Where a model's GGUF lives: a manifest id resolves into ``models_dir()``; a path to a
    ``.gguf`` is taken as is. Raises ModelError for an unknown id."""
    s = spec(model)
    if s is not None:
        return models_dir() / s.filename
    if is_path(model):
        return Path(model).expanduser()
    raise ModelError(f"Unknown local model '{model}'. Use one of: {', '.join(MANIFEST)} or a path to a .gguf file.")


def _sidecar(path: Path) -> Path:
    return path.with_name(path.name + ".sha256")


def file_sha256(path: Path, progress: Callable[[int, int], None] | None = None) -> str:
    h, done, total = hashlib.sha256(), 0, path.stat().st_size
    with path.open("rb") as f:
        while chunk := f.read(CHUNK * 8):
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    return h.hexdigest()


def _write_sidecar(path: Path, digest: str) -> None:
    st = path.stat()
    _sidecar(path).write_text(f"{digest} {st.st_size} {int(st.st_mtime)}\n")


def _cached_sha256(path: Path) -> str | None:
    """The sidecar's hash, if it still describes this file (same size and mtime)."""
    try:
        digest, size, mtime = _sidecar(path).read_text().split()
        st = path.stat()
        if int(size) == st.st_size and int(mtime) == int(st.st_mtime):
            return digest
    except (OSError, ValueError):
        pass
    return None


def is_present(model: str) -> bool:
    """True if the model's file is there and looks complete: a path just has to exist; a
    manifest model must have the right size and, if a verified hash is cached, the right one.
    (Use ``verify`` to hash a file that has no cached hash yet.)"""
    try:
        path = model_path(model)
    except ModelError:
        return False
    s = spec(model)
    if not path.is_file():
        return False
    if s is None:
        return True
    if path.stat().st_size != s.size:
        return False
    cached = _cached_sha256(path)
    return cached is None or cached == s.sha256


def verify(model: str, progress: Callable[[int, int], None] | None = None) -> bool:
    """Hash the file and compare with the manifest; caches the hash when it matches."""
    s, path = spec(model), model_path(model)
    if s is None or not path.is_file() or path.stat().st_size != s.size:
        return False
    digest = file_sha256(path, progress)
    if digest != s.sha256:
        return False
    _write_sidecar(path, digest)
    return True


def download(model: str, progress: Callable[[int, int], None] | None = None,
             client: httpx.Client | None = None, url: str | None = None) -> Path:
    """Download a manifest model into ``models_dir()`` and return its path. Resumes a
    ``.part`` file with an HTTP Range request, verifies size and sha256 before the rename,
    and calls ``progress(bytes_done, bytes_total)`` as it goes. Returns at once when the
    model is already present. Raises ModelError (and keeps a resumable .part file on a
    network error; deletes it on a checksum mismatch)."""
    s = spec(model)
    if s is None:
        raise ModelError(f"'{model}' is not in the model manifest, so it can't be downloaded.")
    dest = model_path(model)
    if is_present(model):
        if progress:
            progress(s.size, s.size)
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    if have > s.size:
        part.unlink()
        have = 0
    free = shutil.disk_usage(dest.parent).free
    if free < s.size - have:
        raise ModelError(f"Not enough disk space for the model: need {(s.size - have) / 1e9:.1f} GB, "
                         f"{free / 1e9:.1f} GB free.")

    h = hashlib.sha256()
    if have:
        with part.open("rb") as f:
            while chunk := f.read(CHUNK * 8):
                h.update(chunk)
    own = client is None
    http = client or httpx.Client(follow_redirects=True, timeout=httpx.Timeout(30.0, read=60.0))
    try:
        headers = {"Range": f"bytes={have}-"} if have else {}
        if have >= s.size:
            pass  # the bytes are all there; just verify below
        else:
            with http.stream("GET", url or s.url, headers=headers) as r:
                if r.status_code == 416 and have:  # server says we're past the end: start over
                    part.unlink()
                    raise ModelError("The partial download was invalid and has been removed. Try again.")
                if r.status_code not in (200, 206):
                    raise ModelError(f"Model download failed (HTTP {r.status_code}).")
                if r.status_code == 200 and have:  # server ignored the Range: restart from zero
                    have, h = 0, hashlib.sha256()
                mode = "ab" if have else "wb"
                done = have
                with part.open(mode) as f:
                    for chunk in r.iter_bytes(CHUNK):
                        f.write(chunk)
                        h.update(chunk)
                        done += len(chunk)
                        if progress:
                            progress(done, s.size)
    except httpx.HTTPError as e:
        raise ModelError("The model download was interrupted. Run it again to resume.") from e
    finally:
        if own:
            http.close()

    size = part.stat().st_size
    if size != s.size:
        if size > s.size:
            part.unlink()
        raise ModelError(f"The model download is incomplete ({size} of {s.size} bytes). Run it again to resume.")
    digest = h.hexdigest()
    if digest != s.sha256:
        part.unlink()
        raise ModelError("The downloaded model failed its checksum and was deleted. Try downloading again.")
    os.replace(part, dest)
    _write_sidecar(dest, digest)
    return dest


def _cli(argv: list[str]) -> int:  # pragma: no cover - thin wrapper for humans
    """python -m app.local.models [list | download <id> | verify <id>]"""
    cmd = argv[0] if argv else "list"
    if cmd == "list":
        for mid, s in MANIFEST.items():
            print(f"{mid:12} {s.size / 1e9:5.2f} GB  {'present' if is_present(mid) else 'missing':8} {model_path(mid)}")
        return 0
    if cmd in ("download", "verify") and len(argv) > 1:
        last = [-1]

        def show(done: int, total: int) -> None:
            pct = int(100 * done / max(1, total))
            if pct != last[0]:
                last[0] = pct
                print(f"\r{cmd} {argv[1]}: {pct}%", end="", flush=True)
        try:
            ok = download(argv[1], show) if cmd == "download" else verify(argv[1], show)
        except ModelError as e:
            print(f"\n{e}")
            return 1
        print(f"\n{'ok' if ok else 'FAILED'}")
        return 0 if ok else 1
    print(_cli.__doc__)
    return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_cli(sys.argv[1:]))
