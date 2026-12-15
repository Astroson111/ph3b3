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


# ── the empty-reply retry (Master brief A3) ──────────────────────────────────

class _Resp:
    def __init__(self, d, status=200):
        self._d, self.status_code = d, status

    def json(self):
        return self._d

    def raise_for_status(self):
        return None


def _fake_ollama(calls):
    """Ollama, faked at the HTTP layer so the REAL retry code runs and the card
    is never touched: the first tooled /api/chat comes back EMPTY, the
    tool-less re-ask answers."""
    class C:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def aclose(self):
            return None

        async def get(self, url, *a, **k):
            return _Resp({"models": []})

        async def post(self, url, *a, json=None, **k):
            body = json or {}
            calls.append(("tools" in body, len(body.get("tools") or [])))
            if body.get("format") == "json":
                return _Resp({"message": {"content": '{"answerable": true}'}})
            base = {"done_reason": "stop", "prompt_eval_count": 10, "eval_count": 5}
            if body.get("tools"):
                return _Resp({**base, "message": {"role": "assistant", "content": ""}})
            return _Resp({**base, "message": {"role": "assistant",
                                              "content": "Hello from the re-ask."}})
    return C


def test_empty_reply_retry_is_logged(chat, monkeypatch, caplog):
    server, send = chat
    calls = []
    monkeypatch.setattr(server.httpx, "AsyncClient", _fake_ollama(calls))
    monkeypatch.setattr(server, "gate_enabled", lambda: False)
    with caplog.at_level("WARNING"):
        reply, logged = send("tell me something interesting about owls")
    assert any("EMPTY first reply" in r.getMessage() for r in caplog.records), \
        "the retry path was not exercised"
    assert "Hello from the re-ask." in reply
    _pair(logged, "tell me something interesting about owls")
    assert ("phoebe", "Hello from the re-ask.") in [(r, t) for _s, r, t in logged]
