"""The user's name: asked and told deterministically (ruling 2026-12-15).

  * "What's my name?" / "Who am I?" / "Do you know my name?" are answered from
    about_user.name by the claim path, never by the model. No name -> an honest
    "you haven't told me yet".
  * "remember that I am <Name>" / "my name is <Name>" / "call me <Name>" write
    about_user.name AND a kind=fact row, together. about_user is operator-only,
    so a device key writes neither and the stores cannot disagree.
"""
import asyncio
import json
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

import memory_module  # noqa: E402
import remember_intent as ri  # noqa: E402


@pytest.mark.parametrize("text", [
    "What's my name?", "what is my name", "Who am I?", "Do you know my name?",
    "Phoebe, what's my name?", "do you know who I am", "What do you call me?",
    "Do you remember my name?", "What’s my name",
])
def test_name_questions(text):
    assert ri.is_name_question(text)


@pytest.mark.parametrize("text", [
    "who am I to judge that", "what's my name doing on this list",
    "what's my dog's name?", "What's your name?",
])
def test_not_name_questions(text):
    assert not ri.is_name_question(text)


@pytest.mark.parametrize("text,name", [
    ("remember that I am Astro", "Astro"),
    ("Remember that my name is Astro.", "Astro"),
    ("my name is astro", "Astro"),
    ("Phoebe, call me Astro", "Astro"),
    ("don't forget that I'm Astro", "Astro"),
    ("remember that my name is Mary Jane", "Mary Jane"),
])
def test_stated_names(text, name):
    assert ri.extract_name(text) == name


@pytest.mark.parametrize("text", [
    "remember that I am tired",          # lowercase after "I am": a fact, not a name
    "remember that I am in Ohio",
    "remember that I am Not Okay",
    "remember that my dog is Pumpkin",
    "I am Astro",                        # not an explicit ask, not "my name is"
    "my name is on the list somewhere",
])
def test_not_stated_names(text):
    assert ri.extract_name(text) is None


@pytest.fixture
def srv(tmp_path, spine, monkeypatch):
    server = _server()
    f = tmp_path / "memory.json"
    f.write_text(json.dumps({"about_user": {}}))
    monkeypatch.setattr(memory_module, "MEMORY_FILE", f)
    m = memory_module.MemoryModule()
    monkeypatch.setattr(server, "memory", m)
    monkeypatch.setattr(server, "mem_spine", spine)
    return server, m, f, spine


def _ask(server, text="What's my name?"):
    return asyncio.run(server._dispatch_claim(server._NameAsk(), text, "panel-X", "nyx"))


def test_ask_with_no_name_is_honest(srv):
    server, *_ = srv
    said = _ask(server)
    assert said.startswith("You haven't told me yet")


def test_ask_answers_from_about_user(srv):
    server, m, *_ = srv
    m.remember_fact("name", "Astro", operator=True)
    assert _ask(server) == "You're Astro."


def test_operator_name_writes_both_stores(srv):
    server, m, f, spine = srv
    claim = server._NameClaim("Astro", "human", "nyx")
    said = asyncio.run(server._dispatch_claim(claim, "remember that I am Astro", "panel-X", "nyx"))
    assert said == "Got it. I'll remember that your name is Astro."
    assert json.loads(f.read_text())["about_user"]["name"] == "Astro"
    rows = spine._db.execute("SELECT kind, text FROM memories").fetchall()
    assert rows == [("fact", "My name is Astro")]
    assert _ask(server) == "You're Astro."


def test_device_name_writes_neither_store(srv):
    server, m, f, spine = srv
    m.remember_fact("name", "Astro", operator=True)
    claim = server._NameClaim("Bob", "device", "dio")
    said = asyncio.run(server._dispatch_claim(claim, "call me Bob", "dio-1", "dio"))
    assert "panel" in said
    assert json.loads(f.read_text())["about_user"]["name"] == "Astro"
    assert spine._db.execute("SELECT count(*) FROM memories").fetchone()[0] == 0
