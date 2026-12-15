"""Who she is talking with: one plain sentence directly after the soul.

Ruling 2026-12-15. "About my creator:\n  - name: Astro" sat at the very end
of a 13k-char prompt. It is now a sentence placed right after the soul,
before the nudges and the self-knowledge block, and the name is no longer
repeated as a key/value line.

Measured the same day (8 samples each, live ph3b3-chat, the turn's 15 live
tool schemas plus one prior turn): before 0/8, after 0/8. With tools and no
prior turn the new placement gave 6/8; with a prior turn, 0/8 either way. So
the model path is NOT what answers "What's my name?". The deterministic claim
does (tests/test_user_name.py). This placement is for every other turn that
needs to know who she is talking with.
"""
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


@pytest.fixture
def mem(tmp_path, monkeypatch):
    def make(about):
        f = tmp_path / "memory.json"
        f.write_text(json.dumps({"about_user": about, "first_boot": "2026-06-01T00:00:00"}))
        monkeypatch.setattr(memory_module, "MEMORY_FILE", f)
        return memory_module.MemoryModule()
    return make


def test_identity_is_a_plain_sentence(mem):
    m = mem({"name": "Astro"})
    assert m.as_identity().strip() == "The person you are talking with is Astro, your creator."


def test_no_name_no_sentence(mem):
    assert mem({}).as_identity() == ""


def test_name_is_not_repeated_as_key_value(mem):
    out = mem({"name": "Astro"}).as_context()
    assert "name: Astro" not in out and "About my creator" not in out


def test_other_operator_keys_still_render(mem):
    out = mem({"name": "Astro", "city": "Columbus"}).as_context()
    assert "city: Columbus" in out


def test_sentence_sits_directly_after_the_soul(mem, monkeypatch):
    server = _server()
    monkeypatch.setattr(server, "memory", mem({"name": "Astro"}))
    p = server.system_prompt()
    soul = server.load_soul()
    assert p.startswith(soul)
    assert p[len(soul):].lstrip().startswith("The person you are talking with is Astro")
    assert p.index("The person you are talking with") < p.index(server._SEARCH_NUDGE.strip()[:40])
