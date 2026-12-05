"""app/local/models.py: manifest, paths, presence, and the resumable, checksum-verified
download against a mocked Hugging Face (httpx.MockTransport; no network)."""
import hashlib

import httpx
import pytest

from app.local import models as lm
from app.local.models import ModelError, ModelSpec

DATA = bytes(range(256)) * (4096 * 3) + b"tail"   # ~3 MiB + 4 bytes: several chunks
SHA = hashlib.sha256(DATA).hexdigest()


@pytest.fixture
def tiny(monkeypatch, tmp_path):
    monkeypatch.setenv("BTB_MODELS_DIR", str(tmp_path / "models"))
    s = ModelSpec(id="tiny", repo="acme/tiny-gguf", revision="abc123", filename="tiny.gguf",
                  size=len(DATA), sha256=SHA, version="t1")
    monkeypatch.setitem(lm.MANIFEST, "tiny", s)
    return s


class Broken(httpx.SyncByteStream):
    """Yields ``upto`` bytes of ``data`` and then drops the connection."""

    def __init__(self, data: bytes, upto: int):
        self.data, self.upto = data, upto

    def __iter__(self):
        yield self.data[: self.upto]
        raise httpx.ReadError("connection reset")


def hf(data: bytes = DATA, honor_range: bool = True, break_at: int | None = None, seen: list | None = None):
    def handler(req: httpx.Request) -> httpx.Response:
        rng = req.headers.get("range")
        if seen is not None:
            seen.append((str(req.url), rng))
        start = int(rng.split("=")[1].rstrip("-")) if (rng and honor_range) else 0
        body = data[start:]
        status = 206 if start else 200
        if break_at is not None:
            return httpx.Response(status, stream=Broken(body, break_at))
        return httpx.Response(status, content=body)
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_manifest_points_at_the_official_qat_ggufs():
    e2b, e4b = lm.MANIFEST["gemma-4-e2b"], lm.MANIFEST["gemma-4-e4b"]
    assert e2b.repo == "google/gemma-4-E2B-it-qat-q4_0-gguf" and e2b.size == 3349516256
    assert e4b.repo == "google/gemma-4-E4B-it-qat-q4_0-gguf" and e4b.size == 5154941280
    for s in (e2b, e4b):
        assert len(s.sha256) == 64 and len(s.revision) == 40 and "mmproj" not in s.filename
        assert s.url == f"https://huggingface.co/{s.repo}/resolve/{s.revision}/{s.filename}"
    assert lm.spec("e2b") is e2b and lm.spec("GEMMA-4-E4B") is e4b and lm.spec("nope") is None


def test_models_dir_and_paths(monkeypatch, tmp_path):
    monkeypatch.setenv("BTB_MODELS_DIR", str(tmp_path))
    assert lm.models_dir() == tmp_path
    assert lm.model_path("gemma-4-e2b") == tmp_path / "gemma-4-E2B_q4_0-it.gguf"
    assert lm.model_path("/somewhere/custom.gguf").name == "custom.gguf"
    with pytest.raises(ModelError):
        lm.model_path("llama-9000")
    monkeypatch.delenv("BTB_MODELS_DIR")
    import sys
    if sys.platform == "darwin":
        assert str(lm.models_dir()).endswith("Library/Application Support/BreakTheBot/models")


def test_is_present_checks_size_then_cached_hash(tiny):
    assert not lm.is_present("tiny")
    p = lm.model_path("tiny")
    p.parent.mkdir(parents=True)
    p.write_bytes(DATA[:-1])
    assert not lm.is_present("tiny")          # wrong size
    p.write_bytes(DATA)
    assert lm.is_present("tiny")              # right size, no cached hash yet
    assert lm.verify("tiny") and lm.is_present("tiny")
    p.write_bytes(bytes(len(DATA)))           # same size, different bytes: the sidecar is stale (mtime/size)
    assert lm.verify("tiny") is False


def test_download_fresh_with_progress_and_sidecar(tiny):
    seen, prog = [], []
    path = lm.download("tiny", lambda d, t: prog.append((d, t)), client=hf(seen=seen))
    assert path.read_bytes() == DATA and not path.with_name("tiny.gguf.part").exists()
    assert seen == [(tiny.url, None)]
    assert prog[-1] == (len(DATA), len(DATA)) and all(t == len(DATA) for _, t in prog) and len(prog) >= 3
    assert path.with_name("tiny.gguf.sha256").read_text().split()[0] == SHA
    # already there: no request at all
    lm.download("tiny", client=hf(seen=seen))
    assert len(seen) == 1


def test_download_resumes_after_a_dropped_connection(tiny):
    with pytest.raises(ModelError, match="interrupted"):
        lm.download("tiny", client=hf(break_at=1_500_000))
    part = lm.model_path("tiny").with_name("tiny.gguf.part")
    have = part.stat().st_size
    assert 0 < have <= 1_500_000   # whole chunks that reached the disk before the drop
    seen = []
    path = lm.download("tiny", client=hf(seen=seen))
    assert seen == [(tiny.url, f"bytes={have}-")]
    assert path.read_bytes() == DATA and not part.exists()


def test_download_restarts_when_the_server_ignores_range(tiny):
    part = lm.model_path("tiny").with_name("tiny.gguf.part")
    part.parent.mkdir(parents=True)
    part.write_bytes(b"x" * 1000)  # garbage prefix; a 200 reply means "here is the whole file"
    path = lm.download("tiny", client=hf(honor_range=False))
    assert path.read_bytes() == DATA


def test_checksum_mismatch_deletes_the_part_file(tiny):
    bad = bytearray(DATA)
    bad[1234] ^= 0xFF
    with pytest.raises(ModelError, match="checksum"):
        lm.download("tiny", client=hf(data=bytes(bad)))
    folder = lm.model_path("tiny").parent
    assert list(folder.iterdir()) == []


def test_unknown_model_and_http_errors(tiny):
    with pytest.raises(ModelError, match="manifest"):
        lm.download("/some/path.gguf")
    c = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404)))
    with pytest.raises(ModelError, match="HTTP 404"):
        lm.download("tiny", client=c)


def test_not_enough_disk(tiny, monkeypatch):
    from collections import namedtuple
    du = namedtuple("du", "total used free")
    monkeypatch.setattr(lm.shutil, "disk_usage", lambda p: du(10, 10, 5))
    with pytest.raises(ModelError, match="disk space"):
        lm.download("tiny", client=hf())
