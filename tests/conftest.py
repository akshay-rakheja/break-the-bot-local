"""Test defaults.

Every level is unlocked in tests (``BTB_UNLOCK_ALL=1``) so a test can start any level
without first beating the ones before it on the ladder. Tests about locking turn it off
with ``monkeypatch.delenv("BTB_UNLOCK_ALL")`` before they build the app.
"""
import os

os.environ.setdefault("BTB_UNLOCK_ALL", "1")
