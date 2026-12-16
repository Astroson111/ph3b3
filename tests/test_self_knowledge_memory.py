"""How her memory works, in her self-knowledge block (brief 2026-12-16).

Measured the same day, on the panel: asked whether she would remember, she said
she would keep memories "until I am reloaded or the system is shut down". False:
a restart erases nothing. The mechanics are now a derived paragraph, read from
the code that enforces them, and the mechanics questions are answered from it
deterministically rather than asked of the model.
"""
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "agent"))
sys.path.insert(0, str(REPO / "modules"))


def _server():
    import importlib
    for name in ("agent.server", "server"):
        if name in sys.modules:
            return sys.modules[name]
    return importlib.import_module("server")


@pytest.fixture
def server():
    return _server()


def _section(server):
    return next(s for s in server._self_knowledge_sections() if s[0] == "memory")


# ── the five facts, in both voices ───────────────────────────────────────────
def test_the_block_states_the_five_facts(server):
    _k, topics, text, answer = _section(server)
    assert topics, "memory is a SUBJECT: it needs a topic and an answer"
    for voice in (text, answer):
        low = voice.lower()
        assert '"remember that…"' in low and "for good" in low
        assert "30 days" in low and "fade" in low
        assert "call" in low and "replaces the old" in low
        assert "forget" in low and "operator" in low
        assert "restart" in low and ("erase nothing" in low or "doesn't erase" in low)


def test_it_reaches_her_prompt(server):
    assert 'Memory: "remember that…"' in server._self_knowledge()


# ── derived, so it stays true when the rules change ──────────────────────────
def test_the_ttl_is_read_from_the_spine(server, monkeypatch):
    import memory_spine
    monkeypatch.setattr(memory_spine, "TTL_DAYS_BY_KIND", {"conversation": 14})
    _k, _t, text, answer = _section(server)
    assert "14 days" in text and "14 days" in answer and "30 days" not in text


def test_a_fact_ttl_would_be_said_not_hidden(server, monkeypatch):
    import memory_spine
    monkeypatch.setattr(memory_spine, "TTL_DAYS_BY_KIND", {"conversation": 30, "fact": 90})
    _k, _t, text, answer = _section(server)
    assert "for good" not in text and "90 days" in text and "90 days" in answer


def test_the_forget_rule_is_the_one_the_check_enforces(server, monkeypatch):
    """One constant, two readers: the paragraph and _forget_subject."""
    assert server.FORGET_AUTH_KIND == "human"
    out = server._forget_subject("my cat", "device", "dio")
    assert "panel" in out.lower(), "a device was allowed to forget"
    monkeypatch.setattr(server, "FORGET_AUTH_KIND", "device")
    assert "operator" not in _section(server)[2].lower()


# ── asked, answered from the block ───────────────────────────────────────────
@pytest.mark.parametrize("q", [
    "Will you remember this after a restart?",
    "How does your memory work?",
    "Do restarts erase your memory?",
    "How long do you remember things?",
    "will you still remember me tomorrow?",
])
def test_mechanics_questions_are_claimed(server, q):
    import intent_registry
    c = intent_registry.resolve(q)
    assert c and (c.module, c.handler) == ("self_knowledge", "memory"), q


@pytest.mark.parametrize("q", [
    "What do you remember about me?",        # content: the model, with recall
    "Remember that my cat is called Mo",     # a fact request
    "Forget that my cat is called Mo",       # a forget request
    "Do you remember the battle of Gettysburg?",
])
def test_content_and_requests_are_not_claimed(server, q):
    import intent_registry
    c = intent_registry.resolve(q)
    assert not (c and c.handler == "memory"), q


def test_the_answer_is_the_sections_own_words(server):
    assert server.memory_answer() == _section(server)[3]


# ── no collision: nothing else she reads describes memory differently ───────
_FALSE_MECHANICS = re.compile(
    r"until\s+(?:i\s+am|you\s+are)\s+(?:reloaded|restarted)"
    r"|(?:restart|reboot|reload)\w*\s+(?:will\s+)?(?:erase|wipe|clear|reset)s?\s+(?:my|your)\s+memor"
    r"|forget\s+(?:everything|it\s+all)\s+(?:when|after|on)\s+(?:a\s+)?(?:restart|reboot)"
    r"|remember\s+(?:everything|forever)"
    r"|no\s+memory\s+between", re.I)


def test_nothing_else_in_her_prompt_contradicts_the_block(server):
    text = server.system_prompt()
    assert not _FALSE_MECHANICS.search(text), _FALSE_MECHANICS.search(text).group(0)


def test_no_tool_description_contradicts_the_block(server):
    import json
    blob = json.dumps(server.TOOLS)
    assert not _FALSE_MECHANICS.search(blob)


def test_the_collision_grep_catches_what_she_actually_said():
    """Guard the guard: the grep must flag the false mechanic from 2026-12-16
    (paraphrased), or the two tests above pass on nothing."""
    assert _FALSE_MECHANICS.search("I keep memories until I am reloaded or shut down.")
    assert _FALSE_MECHANICS.search("A restart will erase my memory.")
    assert not _FALSE_MECHANICS.search("A restart doesn't erase any of it.")
