"""Explicit facts: SUPERSEDE by subject, and operator-only FORGET (ruling 2026-12-15).

D2 showed two explicit facts on one subject, "my dog's name is Pumpkin" and
"...is Biscuit", both written and both recalled together (0.740 / 0.736) under
an instruction to quote the exact name. Now:

  * the subject key is the normalised text before " is " / " are ";
  * a new explicit fact with the same subject REPLACES the old row (hard delete,
    Oct 7), and the confirmation names what it replaced;
  * "my name is X" also updates about_user.name, and a rename removes the
    pre-rule "I am <old name>" row so she is never recalled under two names;
  * "forget that <subject>" is an operator-only hard delete of that subject, in
    both stores for the name.
"""
import asyncio
import json
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "agent"))
sys.path.insert(0, str(REPO / "modules"))

import memory_module  # noqa: E402
import remember_intent as ri  # noqa: E402


def _server():
    import importlib
    for name in ("agent.server", "server"):
        if name in sys.modules:
            return sys.modules[name]
    return importlib.import_module("server")


# ── the subject key ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("fact,key", [
    ("my dog's name is Pumpkin", "my dog's name"),
    ("My dog’s name is Biscuit.", "my dog's name"),
    ("my name is Astro", "my name"),
    ("my sisters are Ann and Bea", "my sisters"),
    ("the router password is on the fridge", "the router password"),
    ("I take my coffee black", None),
    ("I am Astro", None),
])
def test_subject_key(fact, key):
    assert ri.subject_key(fact) == key


@pytest.mark.parametrize("text,subj", [
    ("forget that my dog's name", "my dog's name"),
    ("Phoebe, forget my dog's name", "my dog's name"),
    ("forget that my dog's name is Pumpkin", "my dog's name"),
    ("please forget my name", "my name"),
])
def test_forget_detected(text, subj):
    assert ri.extract_forget(text) == subj


@pytest.mark.parametrize("text", [
    "forget it", "forget about it", "forget that", "don't forget that my dog is old",
    "never forget my dog's name", "I'll forget my keys again",
])
def test_not_a_forget(text):
    assert ri.extract_forget(text) is None


# ── the server paths ─────────────────────────────────────────────────────────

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


def _facts(spine):
    return [r[0] for r in spine._db.execute(
        "SELECT text FROM memories WHERE kind='fact' ORDER BY rowid")]


def _wait_vec(spine, n):
    for _ in range(300):
        if spine._db.execute("SELECT count(*) FROM vec_memories").fetchone()[0] >= n:
            return True
        time.sleep(0.05)
    return False


def test_pumpkin_then_biscuit_replaces(srv):
    """The D2 simulation, now with supersede."""
    server, m, f, spine = srv
    assert server._remember_explicit_fact("my dog's name is Pumpkin", "panel-A", "nyx") == \
        "Got it. I'll remember that your dog's name is Pumpkin."
    said = server._remember_explicit_fact("my dog's name is Biscuit", "panel-B", "nyx")
    assert said == "Updated — your dog's name is Biscuit (was Pumpkin)."
    assert _facts(spine) == ["my dog's name is Biscuit"]
    assert _wait_vec(spine, 1)
    hits = spine.recall("What's my dog's name?", 3)
    assert [h["text"] for h in hits] == ["my dog's name is Biscuit"], "Pumpkin is still recallable"


def test_restating_the_same_fact_writes_nothing(srv):
    server, m, f, spine = srv
    server._remember_explicit_fact("my dog's name is Pumpkin", "panel-A", "nyx")
    said = server._remember_explicit_fact("My dog's name is Pumpkin.", "panel-A", "nyx")
    assert said.startswith("I already have that")
    assert _facts(spine) == ["my dog's name is Pumpkin"]


def test_facts_without_a_subject_are_never_superseded(srv):
    server, m, f, spine = srv
    server._remember_explicit_fact("I take my coffee black", "panel-A", "nyx")
    server._remember_explicit_fact("I like long walks", "panel-A", "nyx")
    assert len(_facts(spine)) == 2


def test_sandbox_write_deletes_nothing(srv):
    server, m, f, spine = srv
    server._remember_explicit_fact("my dog's name is Pumpkin", "panel-A", "nyx")
    said = server._remember_explicit_fact("my dog's name is Biscuit", "__smoke__x", "nyx")
    assert said == "Sandbox: not remembered."
    assert _facts(spine) == ["my dog's name is Pumpkin"], "a smoke turn deleted a real fact"


def test_rename_updates_both_stores_and_drops_old_phrasing(srv):
    server, m, f, spine = srv
    m.remember_fact("name", "Astro", operator=True)
    spine.remember("I am Astro", "nyx", "panel-A", kind="fact")        # the pre-rule row
    spine.remember("My name is Astro", "nyx", "panel-A", kind="fact")
    said = server._set_user_name("Bob", "human", "panel-A", "nyx")
    assert said == "Updated — your name is Bob (was Astro)."
    assert json.loads(f.read_text())["about_user"]["name"] == "Bob"
    assert _facts(spine) == ["My name is Bob"]


def _forget(server, text, auth="human"):
    claim = server._ForgetClaim(ri.extract_forget(text), auth, "nyx")
    return asyncio.run(server._dispatch_claim(claim, text, "panel-A", "nyx"))


def test_operator_forget_hard_deletes(srv):
    server, m, f, spine = srv
    server._remember_explicit_fact("my dog's name is Pumpkin", "panel-A", "nyx")
    assert _forget(server, "forget that my dog's name") == "Forgotten: your dog's name."
    assert _facts(spine) == []


def test_device_forget_is_refused(srv):
    server, m, f, spine = srv
    server._remember_explicit_fact("my dog's name is Pumpkin", "panel-A", "nyx")
    said = _forget(server, "forget that my dog's name", auth="device")
    assert "panel" in said
    assert _facts(spine) == ["my dog's name is Pumpkin"]


def test_forget_my_name_clears_both_stores(srv):
    server, m, f, spine = srv
    server._set_user_name("Astro", "human", "panel-A", "nyx")
    assert _forget(server, "forget my name") == "Forgotten: your name."
    assert "name" not in json.loads(f.read_text())["about_user"]
    assert _facts(spine) == []


def test_forget_nothing_saved(srv):
    server, m, f, spine = srv
    assert _forget(server, "forget my dog's name") == \
        "I don't have anything saved about your dog's name."
