"""Argus Chats logs the turn pair on EVERY exit path (ruling 2026-12-15).

The transcript used to be written at the very end of the chat pipeline, so a
turn answered early — a deterministic claim, a triage hold, the Kadmos gate —
left no record. "What's my name?" and "remember that…" were both missing from
that evening's transcript. The write now wraps the whole pipeline.

One test per early path, each driven through the real /chat route.
"""
import base64
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "agent"))
sys.path.insert(0, str(REPO / "modules"))


def _server():
    """The server module the suite already loaded, never a second copy.
    Importing bare `server` after another file loaded `agent.server` executes
    server.py twice; the second copy re-registers process-wide hooks (e.g.
    apelles.text_edit_state) against globals other tests do not patch."""
    import importlib
    for name in ("agent.server", "server"):
        if name in sys.modules:
            return sys.modules[name]
    return importlib.import_module("server")


@pytest.fixture
def chat(spine, monkeypatch):
    server = _server()
    from fastapi.testclient import TestClient
    logged = []
    monkeypatch.setattr(server.chat_log, "log_turn",
                        lambda sid, src, role, text: logged.append((sid, role, text)))
    monkeypatch.setattr(server, "mem_spine", spine)
    auth = base64.b64encode(f"{server.AUTH_USER}:{server.AUTH_PASS}".encode()).decode()
    client = TestClient(server.app)

    def send(text, sid="panel-transcript-test"):
        logged.clear()
        r = client.post("/chat", json={"message": text, "session_id": sid},
                        headers={"Authorization": f"Basic {auth}"})
        assert r.status_code == 200, r.text
        return r.json()["response"], list(logged)
    return server, send


def _pair(logged, user_text):
    roles = [(role, text) for _sid, role, text in logged]
    assert ("user", user_text) in roles, f"user turn missing from transcript: {roles}"
    assert any(role == "phoebe" and text for role, text in roles), \
        f"reply missing from transcript: {roles}"


def test_deterministic_claim_is_logged(chat):
    server, send = chat
    reply, logged = send("What's my name?")
    _pair(logged, "What's my name?")


def test_triage_hold_is_logged(chat, monkeypatch):
    server, send = chat
    import triage

    async def _hold(*a, **k):
        return triage.TriageResult(False, ["report"], "Which report do you mean?")
    monkeypatch.setattr(server, "triage_gate", _hold)
    monkeypatch.setattr(server, "gate_enabled", lambda: True)
    reply, logged = send("what did the two of them decide about it")
    assert "Which report" in reply
    _pair(logged, "what did the two of them decide about it")


def test_kadmos_gate_is_logged(chat, monkeypatch):
    server, send = chat

    async def _gate(user_msg, session_id=""):
        return "Shall I read the document you attached?"
    monkeypatch.setattr(server, "_kadmos_gate", _gate)
    monkeypatch.setattr(server, "gate_enabled", lambda: False)
    reply, logged = send("ok go ahead")
    assert "Shall I read" in reply
    _pair(logged, "ok go ahead")


def test_logged_exactly_once(chat):
    server, send = chat
    _reply, logged = send("What's my name?")
    assert sum(1 for _s, role, _t in logged if role == "user") == 1
