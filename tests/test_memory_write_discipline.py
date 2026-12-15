"""Mnemosyne write discipline (ruling 2026-12-15).

  a. remember()'s sandbox guard actually runs. It sat inside the docstring and
     was inert; 769 smoke rows reached the live store.
  b. Durable facts are explicit-only:
       - the MODEL's remember tool can write conversation/observation; a fact
         or state request is downgraded and logged;
       - an explicit user "remember that…" is detected deterministically and
         written as kind=fact with a confirmation naming what was saved;
       - REST: a device key cannot write a fact; the operator can.
  c. TTL, purge and forget() are untouched. Not tested here; test_memory_spine
     still owns that contract.
"""
import base64
import logging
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

import memory_spine  # noqa: E402
import remember_intent  # noqa: E402
import sandbox  # noqa: E402


def _rows(spine):
    return spine._db.execute("SELECT count(*) FROM memories").fetchone()[0]


# ── a. the guard is live ─────────────────────────────────────────────────────

def test_smoke_session_writes_nothing(spine):
    assert spine.remember("smoke row", "nyx", "__smoke__probe") == ""
    assert _rows(spine) == 0, "the sandbox guard is inert again"


def test_sandbox_context_writes_nothing(spine):
    tok = sandbox.enter("__smoke__ctx")
    try:
        assert spine.remember("context row", "nyx", "an-ordinary-session") == ""
    finally:
        sandbox.leave(tok)
    assert _rows(spine) == 0, "the sandbox guard is inert again"


def test_guard_is_code_not_docstring():
    doc = memory_spine.MemorySpine.remember.__doc__ or ""
    assert "sandbox" not in doc.lower(), "the guard is back inside the docstring"


def test_ordinary_session_still_writes(spine):
    assert spine.remember("a real row", "nyx", "panel-abc")
    assert _rows(spine) == 1


# ── b1. explicit "remember that…" ────────────────────────────────────────────

@pytest.mark.parametrize("turn,fact", [
    ("remember that my dog is Pumpkin", "my dog is Pumpkin"),
    ("Remember that my dog is Pumpkin.", "my dog is Pumpkin"),
    ("Phoebe, please remember my sister lives in Ohio", "my sister lives in Ohio"),
    ("don't forget that I'm allergic to peanuts", "I'm allergic to peanuts"),
    ("Don’t forget: the router password is on the fridge", "the router password is on the fridge"),
    ("can you remember that I take my coffee black?", "I take my coffee black"),
    ("keep in mind that we moved in March", "we moved in March"),
])
def test_explicit_fact_detected(turn, fact):
    assert remember_intent.extract(turn) == fact


@pytest.mark.parametrize("turn", [
    "do you remember my dog's name?",
    "remember when we went to the lake",
    "remember to call mum at five",
    "remember me?",
    "remember what I said about the car",
    "remember that?",
    "I remember that my dog was called Pumpkin",       # telling, not asking
    "remember that I said it?",                         # a question
    "remember this",                                    # nothing to store
    "remember Pumpkin",                                 # one word: ambiguous
    "what was the song we heard",
])
def test_not_an_explicit_fact(turn):
    assert remember_intent.extract(turn) is None


@pytest.mark.parametrize("fact,said", [
    ("my dog is Pumpkin", "Got it. I'll remember that your dog is Pumpkin."),
    ("I'm allergic to peanuts", "Got it. I'll remember that you're allergic to peanuts."),
    ("I take my coffee black", "Got it. I'll remember that you take your coffee black."),
])
def test_confirmation_names_what_was_saved(fact, said):
    assert remember_intent.confirmation(fact) == said


# ── b2/b3. the server: tool downgrade, explicit write, REST ──────────────────

@pytest.fixture
def srv(spine, monkeypatch):
    server = _server()
    monkeypatch.setattr(server, "mem_spine", spine)
    return server


def _kinds(spine):
    return [r[0] for r in spine._db.execute("SELECT kind FROM memories")]


@pytest.mark.parametrize("asked,stored", [
    ("fact", "conversation"), ("state", "conversation"), ("FACT", "conversation"),
    ("conversation", "conversation"), ("observation", "observation"),
])
def test_model_tool_kind_is_downgraded(srv, asked, stored, caplog):
    with caplog.at_level(logging.WARNING, logger=srv.log.name):
        assert srv._model_memory_kind(asked) == stored
    if stored != asked.lower():
        assert any("MODEL_KIND_DOWNGRADED" in r.message for r in caplog.records)


def test_explicit_turn_writes_a_fact_and_confirms(srv, spine):
    claim = srv._FactClaim(remember_intent.extract("remember that my dog is Pumpkin"))
    import asyncio
    said = asyncio.run(srv._dispatch_claim(claim, "remember that my dog is Pumpkin",
                                           "panel-test", "nyx"))
    assert said == "Got it. I'll remember that your dog is Pumpkin."
    row = spine._db.execute("SELECT kind, role, text, expires_at FROM memories").fetchone()
    assert row == ("fact", "user", "my dog is Pumpkin", None)


def _client(srv, monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setattr(srv.device_auth, "verify", lambda dev, pw: pw == "iris-key")
    return TestClient(srv.app)


def _basic(user, pw):
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()}


def test_rest_device_key_cannot_write_fact(srv, spine, monkeypatch):
    c = _client(srv, monkeypatch)
    h = {**_basic("iris", "iris-key"), "X-Ph3b3-Device": "iris"}
    r = c.post("/mnemosyne/remember", json={"text": "planted", "kind": "fact"}, headers=h)
    assert r.status_code == 403
    assert _rows(spine) == 0
    # …but a device can still write ordinary memories.
    r = c.post("/mnemosyne/remember", json={"text": "seen on iris", "kind": "observation"},
               headers=h)
    assert r.status_code == 200
    assert _kinds(spine) == ["observation"]


def test_rest_operator_can_write_fact(srv, spine, monkeypatch):
    c = _client(srv, monkeypatch)
    r = c.post("/mnemosyne/remember", json={"text": "operator fact", "kind": "fact"},
               headers=_basic(srv.AUTH_USER, srv.AUTH_PASS))
    assert r.status_code == 200, r.text
    assert _kinds(spine) == ["fact"]
