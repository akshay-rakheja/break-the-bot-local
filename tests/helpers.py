"""Shared test helpers."""
from app.legal import CONSENT_VERSION


def consented_session(client, headers=None, age="18+") -> str:
    """A new session that has accepted the data notice (needed before any attempt)."""
    h = headers or {}
    sid = client.post("/api/session", headers=h).json()["session_id"]
    r = client.post("/api/consent", json={"version": CONSENT_VERSION, "age_band": age},
                    headers={**h, "X-Session-Id": sid})
    assert r.status_code == 200, r.text
    return sid
